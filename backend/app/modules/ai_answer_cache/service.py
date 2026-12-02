import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.ai_answer_cache import repository
from app.modules.ai_answer_cache.schemas import (
    AnswerCacheCitation,
    AnswerCacheLookupRequest,
    AnswerCacheLookupResponse,
    AnswerCacheScopeDeleteResponse,
    AnswerCacheStatsItem,
    AnswerCacheStatsResponse,
    AnswerCacheStoreRequest,
    AnswerCacheStoreResponse,
)

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_MAX_NORMALIZED_LENGTH = 512
_NO_INFORMATION_MARKERS = (
    "目前没有查询到相关信息",
    "没有查询到相关信息",
    "暂无相关信息",
    "没有找到相关",
    "未找到相关",
)

_SYNONYMS = (
    ("请问一下", ""),
    ("请教一下", ""),
    ("请问", ""),
    ("想问一下", ""),
    ("想知道", ""),
    ("怎么样", "怎么"),
    ("怎样", "怎么"),
    ("如何", "怎么"),
    ("咋", "怎么"),
    ("报名费", "费用"),
    ("申请费", "费用"),
    ("学费", "费用"),
    ("价格", "费用"),
    ("多少钱", "费用"),
    ("是多少", ""),
    ("为多少", ""),
    ("截止日期", "截止时间"),
    ("截至日期", "截止时间"),
    ("入学要求", "申请条件"),
    ("录取要求", "申请条件"),
    ("签证办理", "签证"),
    ("办理签证", "签证"),
)

_PRIVATE_OR_RISKY_TERMS = (
    "我的",
    "本人",
    "这名学生",
    "这位学生",
    "他的",
    "她的",
    "聊天记录",
    "会话记录",
    "密码",
    "令牌",
    "密钥",
    "token",
    "api key",
    "数据库",
    "sql",
    "导出全部",
    "全部用户",
)

_PRIVATE_ID_PATTERNS = (
    re.compile(
        r"(我的|本人|这个学生|这名学生|这位学生|他的|她的).{0,12}"
        r"(身份证|护照|手机|电话|联系方式|学号|成绩|请假|工单|记录)"
    ),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    re.compile(r"(?<!\d)\d{15,18}(?!\d)"),
    re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.IGNORECASE),
)

_PSYCHOLOGICAL_PATTERNS = (
    re.compile(
        r"(我的|本人|我最近|我现在|我总是|这个学生|这名学生|这位学生).{0,12}"
        r"(心理|情绪|抑郁|焦虑|倾诉|危机|预警)"
    ),
    re.compile(r"(自伤|自杀|不想活|结束生命)"),
)

_ACTION_PATTERNS = (
    re.compile(
        r"(帮我|替我|我要|我想|现在|立即).{0,12}"
        r"(请假|报名|提交|取消|创建|新增|修改|删除|审批|认领|分派|跟进|发送)"
    ),
    re.compile(
        r"(提交|创建|新增|修改|删除|审批|认领|分派|跟进).{0,12}"
        r"(申请|工单|线索|日报|记录|用户|课程|活动|报名)"
    ),
    re.compile(r"^(请假|报名|审批|认领|分派|提交|取消|确认|重置密码)"),
)


def _now() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None, microsecond=0)


def _ttl_seconds() -> int:
    configured = get_settings().ai_answer_cache_ttl_seconds
    return min(max(configured, 60), 30 * 24 * 60 * 60)


def normalize_question(question: str) -> str:
    text = unicodedata.normalize("NFKC", question).casefold().strip()
    for _ in range(3):
        for source, target in _SYNONYMS:
            text = text.replace(source, target)
    text = re.sub(r"(?:费用)+", "费用", text)
    chars = []
    for char in text:
        category = unicodedata.category(char)
        if char.isalnum() or category.startswith("L") or category.startswith("N"):
            chars.append(char)
        else:
            chars.append(" ")
    normalized = re.sub(r"\s+", "", "".join(chars))
    return normalized[:_MAX_NORMALIZED_LENGTH]


def _cache_key(
    *, channel: str, access_scope: str, knowledge_domain: str, normalized_question: str
) -> str:
    raw = "\0".join(
        (channel, access_scope, knowledge_domain, normalized_question)
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _bypass_reason(question: str, normalized_question: str) -> str | None:
    lowered = question.casefold()
    if any(term in lowered for term in _PRIVATE_OR_RISKY_TERMS):
        return "personal_or_risky"
    compact = re.sub(r"\s+", "", lowered)
    if any(pattern.search(compact) for pattern in _PRIVATE_ID_PATTERNS):
        return "personal_or_risky"
    if any(pattern.search(compact) for pattern in _PSYCHOLOGICAL_PATTERNS):
        return "psychological"
    if any(pattern.search(compact) for pattern in _ACTION_PATTERNS):
        return "action_or_business"
    if len(normalized_question) < 2:
        return "question_too_short"
    return None


def _citation(item: dict[str, Any]) -> AnswerCacheCitation | None:
    metadata = item.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    title = (
        item.get("title")
        or item.get("document_name")
        or item.get("name")
        or metadata.get("document_name")
        or metadata.get("name")
        or metadata.get("dataset_name")
    )
    snippet = item.get("content") or item.get("snippet") or item.get("text")
    if not title and not snippet:
        return None
    if not title:
        title = "知识库资料"
    score = item.get("score")
    try:
        numeric_score = float(score) if score is not None else None
    except (TypeError, ValueError):
        numeric_score = None
    return AnswerCacheCitation(
        title=str(title)[:255],
        snippet=str(snippet).strip()[:320] if snippet else None,
        url=str(item.get("url")) if item.get("url") else None,
        score=numeric_score,
    )


def _citations(evidence: list[dict[str, Any]]) -> list[AnswerCacheCitation]:
    result = []
    seen = set()
    for item in evidence:
        if not isinstance(item, dict):
            continue
        citation = _citation(item)
        if citation is None or citation.title in seen:
            continue
        seen.add(citation.title)
        result.append(citation)
    return result[:8]


def _record_metric(
    db: Session,
    *,
    now: datetime,
    channel: str,
    access_scope: str,
    knowledge_domain: str,
    field: str,
) -> None:
    repository.increment_metric(
        db,
        metric_date=now.date(),
        channel=channel,
        access_scope=access_scope,
        knowledge_domain=knowledge_domain,
        field=field,
        now=now,
    )


def lookup(
    db: Session,
    request: AnswerCacheLookupRequest,
    *,
    access_scope: str,
) -> AnswerCacheLookupResponse:
    normalized = normalize_question(request.question)
    reason = _bypass_reason(request.question, normalized)
    now = _now()
    if reason is not None:
        _record_metric(
            db,
            now=now,
            channel=request.channel,
            access_scope=access_scope,
            knowledge_domain=request.knowledge_domain,
            field="lookup_count",
        )
        _record_metric(
            db,
            now=now,
            channel=request.channel,
            access_scope=access_scope,
            knowledge_domain=request.knowledge_domain,
            field="bypass_count",
        )
        db.commit()
        return AnswerCacheLookupResponse(
            status="bypass",
            normalized_question=normalized,
            reason=reason,
        )

    key = _cache_key(
        channel=request.channel,
        access_scope=access_scope,
        knowledge_domain=request.knowledge_domain,
        normalized_question=normalized,
    )
    row = repository.find_active(db, key, now)
    if row is None:
        _record_metric(
            db,
            now=now,
            channel=request.channel,
            access_scope=access_scope,
            knowledge_domain=request.knowledge_domain,
            field="lookup_count",
        )
        _record_metric(
            db,
            now=now,
            channel=request.channel,
            access_scope=access_scope,
            knowledge_domain=request.knowledge_domain,
            field="miss_count",
        )
        db.commit()
        return AnswerCacheLookupResponse(
            status="miss",
            cache_key=key,
            normalized_question=normalized,
        )

    repository.increment_hit(db, key, now)
    _record_metric(
        db,
        now=now,
        channel=request.channel,
        access_scope=access_scope,
        knowledge_domain=request.knowledge_domain,
        field="lookup_count",
    )
    _record_metric(
        db,
        now=now,
        channel=request.channel,
        access_scope=access_scope,
        knowledge_domain=request.knowledge_domain,
        field="hit_count",
    )
    db.commit()
    return AnswerCacheLookupResponse(
        status="hit",
        cache_key=key,
        normalized_question=normalized,
        answer=row["answer"],
        citations=[
            AnswerCacheCitation.model_validate(item) for item in row["citations"]
        ],
        expires_at=row["expire_time"].replace(tzinfo=_CST),
        hit_count=int(row["hit_count"]) + 1,
    )


def store(
    db: Session,
    request: AnswerCacheStoreRequest,
    *,
    access_scope: str,
) -> AnswerCacheStoreResponse:
    normalized = normalize_question(request.question)
    reason = _bypass_reason(request.question, normalized)
    if reason is not None:
        return AnswerCacheStoreResponse(stored=False, reason=reason)
    if any(marker in request.answer for marker in _NO_INFORMATION_MARKERS):
        return AnswerCacheStoreResponse(stored=False, reason="no_answer_evidence")
    citations = _citations(request.evidence)
    if not citations:
        return AnswerCacheStoreResponse(
            stored=False, reason="no_knowledge_evidence"
        )

    now = _now()
    expires_at = now + timedelta(seconds=_ttl_seconds())
    key = _cache_key(
        channel=request.channel,
        access_scope=access_scope,
        knowledge_domain=request.knowledge_domain,
        normalized_question=normalized,
    )
    source_metadata = {
        "evidence_count": len(request.evidence),
        **request.source_metadata,
    }
    repository.upsert(
        db,
        {
            "cache_key": key,
            "channel": request.channel,
            "access_scope": access_scope,
            "knowledge_domain": request.knowledge_domain,
            "normalized_question": normalized,
            "answer": request.answer.strip(),
            "citations": [
                item.model_dump(mode="json", exclude_none=True) for item in citations
            ],
            "source_metadata": json.loads(
                json.dumps(source_metadata, ensure_ascii=False, default=str)
            ),
            "hit_count": 0,
            "last_hit_time": None,
            "expire_time": expires_at,
            "create_time": now,
            "update_time": now,
        },
    )
    _record_metric(
        db,
        now=now,
        channel=request.channel,
        access_scope=access_scope,
        knowledge_domain=request.knowledge_domain,
        field="store_count",
    )
    db.commit()
    return AnswerCacheStoreResponse(
        stored=True,
        cache_key=key,
        expires_at=expires_at.replace(tzinfo=_CST),
    )


def stats(
    db: Session,
    *,
    channel: str | None,
    access_scope: str | None,
    knowledge_domain: str | None,
) -> AnswerCacheStatsResponse:
    now = _now()
    entry_rows = {
        (row["channel"], row["access_scope"], row["knowledge_domain"]): row
        for row in repository.entry_scope_stats(
            db,
            now=now,
            channel=channel,
            access_scope=access_scope,
            knowledge_domain=knowledge_domain,
        )
    }
    metric_rows = {
        (row["channel"], row["access_scope"], row["knowledge_domain"]): row
        for row in repository.metric_scope_stats(
            db,
            channel=channel,
            access_scope=access_scope,
            knowledge_domain=knowledge_domain,
        )
    }
    items = []
    for key in sorted(set(entry_rows) | set(metric_rows)):
        entry = entry_rows.get(key, {})
        metric = metric_rows.get(key, {})
        hit_count = int(metric.get("hit_count") or 0)
        miss_count = int(metric.get("miss_count") or 0)
        eligible = hit_count + miss_count
        items.append(
            AnswerCacheStatsItem(
                channel=key[0],
                access_scope=key[1],
                knowledge_domain=key[2],
                active_entries=int(entry.get("active_entries") or 0),
                expired_entries=int(entry.get("expired_entries") or 0),
                cached_hit_count=int(entry.get("cached_hit_count") or 0),
                lookup_count=int(metric.get("lookup_count") or 0),
                hit_count=hit_count,
                miss_count=miss_count,
                bypass_count=int(metric.get("bypass_count") or 0),
                store_count=int(metric.get("store_count") or 0),
                hit_rate=round(hit_count / eligible, 4) if eligible else 0.0,
            )
        )
    total_lookup = sum(item.lookup_count for item in items)
    total_hit = sum(item.hit_count for item in items)
    total_miss = sum(item.miss_count for item in items)
    total_bypass = sum(item.bypass_count for item in items)
    total_store = sum(item.store_count for item in items)
    eligible = total_hit + total_miss
    return AnswerCacheStatsResponse(
        entries=items,
        total_lookup_count=total_lookup,
        total_hit_count=total_hit,
        total_miss_count=total_miss,
        total_bypass_count=total_bypass,
        total_store_count=total_store,
        hit_rate=round(total_hit / eligible, 4) if eligible else 0.0,
    )


def invalidate_entry(db: Session, cache_key: str) -> int:
    deleted = repository.delete_entry(db, cache_key)
    db.commit()
    return deleted


def invalidate_scope(
    db: Session,
    *,
    channel: str,
    access_scope: str | None,
    knowledge_domain: str | None,
) -> AnswerCacheScopeDeleteResponse:
    deleted = repository.delete_scope(
        db,
        channel=channel,
        access_scope=access_scope,
        knowledge_domain=knowledge_domain,
    )
    db.commit()
    return AnswerCacheScopeDeleteResponse(
        deleted_count=deleted,
        channel=channel,
        access_scope=access_scope,
        knowledge_domain=knowledge_domain,
    )
