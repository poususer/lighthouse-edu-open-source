import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.smart_report import repository
from app.modules.smart_report.schemas import (
    ReportGenerateRequest,
    SmartReport,
    SmartReportPage,
)

REPORT_TYPES = {
    "customer_ops": {"label": "全域客户经营分析报告", "days": 7},
    "daily_summary": {"label": "员工日报汇总报告（日）", "days": 1},
    "weekly_summary": {"label": "员工日报汇总报告（周）", "days": 7},
    "psych_weekly": {"label": "学生心理健康周报", "days": 7},
    "complaint_weekly": {"label": "投诉处理周报", "days": 7},
}
INTENT_STATUSES = ("new", "contacting", "qualified")
CST = timezone(timedelta(hours=8))


def _top(counter: Counter, limit: int = 5) -> list[dict]:
    return [{"name": str(k or "未填写"), "count": v} for k, v in counter.most_common(limit)]


def _short(text: str | None, limit: int = 120) -> str:
    text = (text or "").strip().replace("\n", " ")
    return text[:limit]


def _pct(current: int, previous: int) -> float | None:
    if not previous:
        return None
    return round((current - previous) * 100 / previous, 1)


def _in_window(value: datetime | None, start: date, end: date) -> bool:
    if value is None:
        return False
    return start <= value.date() <= end


def _length(start: date, end: date) -> int:
    return (end - start).days + 1


def _previous_period(start: date, end: date) -> tuple[date, date]:
    span = _length(start, end)
    prev_end = start - timedelta(days=1)
    return prev_end - timedelta(days=span - 1), prev_end


def resolve_period(report_type: str, start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(CST).date()
    if start is None and end is None:
        if report_type == "daily_summary":
            # 当天日报通常未收齐，日报汇总默认统计昨天。
            return today - timedelta(days=1), today - timedelta(days=1)
        days = REPORT_TYPES[report_type]["days"]
        return today - timedelta(days=days - 1), today
    if start is None or end is None:
        raise AppError("INVALID_REQUEST", 400, "开始和结束日期需要同时提供")
    if start > end:
        raise AppError("INVALID_REQUEST", 400, "开始日期不能晚于结束日期")
    if _length(start, end) > 92:
        raise AppError("INVALID_REQUEST", 400, "统计周期不能超过 92 天")
    return start, end


# --------------------------------------------------------------------------- builders


def _customer_ops_counts(db: Session, start: date, end: date) -> dict:
    new_leads = repository.leads_created(db, start, end)
    signed = [r for r in repository.leads_by_status(db, "signed")
              if _in_window(r["last_contact_time"] or r["update_time"], start, end)]
    lost = [r for r in repository.leads_by_status(db, "lost")
            if _in_window(r["last_contact_time"] or r["update_time"], start, end)]
    return {"new": len(new_leads), "signed": len(signed), "lost": len(lost)}


def build_customer_ops(db: Session, start: date, end: date) -> dict:
    new_leads = repository.leads_created(db, start, end)
    intent_leads = [r for status in INTENT_STATUSES for r in repository.leads_by_status(db, status)]
    signed = [r for r in repository.leads_by_status(db, "signed")
              if _in_window(r["last_contact_time"] or r["update_time"], start, end)]
    lost = [r for r in repository.leads_by_status(db, "lost")
            if _in_window(r["last_contact_time"] or r["update_time"], start, end)]

    signed_ids = [r["id"] for r in signed]
    profiles = repository.profiles_by_ids(
        db, [r["customer_profile_id"] for r in signed if r["customer_profile_id"]]
    )
    follow_ups = repository.follow_ups_between(db, start, end, signed_ids)

    stale_before = end - timedelta(days=7)
    stale_qualified = [
        r for r in intent_leads
        if r["status"] == "qualified"
        and (r["last_contact_time"] is None or r["last_contact_time"].date() <= stale_before)
    ]
    prev_start, prev_end = _previous_period(start, end)
    prev = _customer_ops_counts(db, prev_start, prev_end)

    per_lead_follow = Counter()
    for row in follow_ups:
        per_lead_follow[row["lead_id"]] += 1

    return {
        "basis": "新增按创建时间统计；成交、流失按最近联系时间落在周期内统计。",
        "intent": {
            "new": len(new_leads),
            "new_prev": prev["new"],
            "new_change_pct": _pct(len(new_leads), prev["new"]),
            "by_country": _top(Counter(r["intended_country"] for r in new_leads)),
            "by_source": _top(Counter(r["source_channel"] for r in new_leads)),
            "by_education": _top(Counter(r["education_level"] for r in new_leads)),
            "open_total": len(intent_leads),
            "stale_qualified": len(stale_qualified),
            "stale_sample": [
                {"name": r["customer_name"], "country": r["intended_country"]}
                for r in stale_qualified[:5]
            ],
        },
        "signed": {
            "count": len(signed),
            "prev": prev["signed"],
            "change_pct": _pct(len(signed), prev["signed"]),
            "by_source": _top(Counter(r["source_channel"] for r in signed)),
            "top_countries": _top(Counter(r["intended_country"] for r in signed)),
            "top_majors": _top(Counter(r["intended_major"] for r in signed)),
            "avg_follow_ups": round(
                sum(per_lead_follow.values()) / len(signed), 1
            ) if signed else 0,
            "matched_products": _top(Counter(p["matched_product"] for p in profiles)),
        },
        "lost": {
            "count": len(lost),
            "prev": prev["lost"],
            "change_pct": _pct(len(lost), prev["lost"]),
            "reasons": _top(Counter(_short(r["lost_reason"], 40) for r in lost), 6),
            "countries": _top(Counter(r["intended_country"] for r in lost)),
        },
    }


def build_daily_summary(db: Session, start: date, end: date, department: str | None) -> dict:
    employees = repository.active_employees(db, department)
    employee_ids = {row["id"] for row in employees}
    names = {row["id"]: row["real_name"] for row in employees}
    reports = [
        row for row in repository.daily_reports_between(db, start, end)
        if row["employee_id"] in employee_ids
    ]
    submitted = Counter(row["employee_id"] for row in reports)
    highlights: list[str] = []
    risks: list[str] = []
    for row in sorted(reports, key=lambda r: r["report_date"]):
        prefix = names.get(row["employee_id"], f"员工#{row['employee_id']}")
        for item in (row["key_progress"] or [])[:2]:
            if len(highlights) < 10:
                highlights.append(f"{prefix}：{_short(item, 90)}")
        for item in (row["risks"] or [])[:1]:
            if len(risks) < 10:
                risks.append(f"{prefix}：{_short(item, 90)}")
    days = _length(start, end)
    per_employee = [
        {
            "name": row["real_name"],
            "submitted_days": submitted.get(row["id"], 0),
            "expected_days": days,
        }
        for row in employees
    ]
    return {
        "scope": f"部门：{department}" if department else "全公司",
        "period_days": days,
        "employee_count": len(employees),
        "submitted_count": len(submitted),
        "submit_rate": round(len(submitted) * 100 / len(employees), 1) if employees else 0,
        "report_count": len(reports),
        "highlights": highlights,
        "risks": risks,
        "pending_employees": [
            row["real_name"] for row in employees if row["id"] not in submitted
        ],
        "per_employee": per_employee,
    }


def _psych_stats(records: list[dict]) -> dict:
    scores = [r["emotion_score"] for r in records if r["emotion_score"] is not None]
    return {
        "count": len(records),
        "students": len({r["student_id"] for r in records}),
        "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
        "by_tag": _top(Counter(r["emotion_tag"] for r in records), 6),
    }


def build_psych_weekly(db: Session, start: date, end: date) -> dict:
    records = repository.psych_records_between(db, start, end)
    prev_start, prev_end = _previous_period(start, end)
    prev_records = repository.psych_records_between(db, prev_start, prev_end)
    alerts = repository.psych_alerts_between(db, start, end)
    open_alerts = repository.open_psych_alerts(db)

    student_ids = {r["student_id"] for r in records} | {a["student_id"] for a in open_alerts}
    names = repository.students_by_id(db, sorted(student_ids))

    per_student: dict[int, dict] = {}
    for row in records:
        item = per_student.setdefault(
            row["student_id"], {"scores": [], "tags": Counter(), "days": set()},
        )
        if row["emotion_score"] is not None:
            item["scores"].append(row["emotion_score"])
        item["tags"][row["emotion_tag"] or "未标注"] += 1
        item["days"].add(row["record_date"])

    prev_by_student: dict[int, list[int]] = {}
    for row in prev_records:
        if row["emotion_score"] is not None:
            prev_by_student.setdefault(row["student_id"], []).append(row["emotion_score"])

    attention = []
    for sid, item in per_student.items():
        if not item["scores"]:
            continue
        avg = round(sum(item["scores"]) / len(item["scores"]), 1)
        prev_scores = prev_by_student.get(sid) or []
        prev_avg = round(sum(prev_scores) / len(prev_scores), 1) if prev_scores else None
        drop = round(prev_avg - avg, 1) if prev_avg is not None else None
        if avg < 60 or (drop is not None and drop >= 10):
            attention.append({
                "student": names.get(sid, f"学生#{sid}"),
                "avg_score": avg,
                "prev_avg": prev_avg,
                "drop": drop,
                "min_score": min(item["scores"]),
                "main_tag": item["tags"].most_common(1)[0][0],
            })
    attention.sort(key=lambda x: x["avg_score"])

    new_stats = _psych_stats(records)
    prev_stats = _psych_stats(prev_records)
    delta = None
    if new_stats["avg_score"] is not None and prev_stats["avg_score"] is not None:
        delta = round(new_stats["avg_score"] - prev_stats["avg_score"], 1)

    alert_levels = Counter(a["risk_level"] for a in alerts)
    open_levels = Counter(a["risk_level"] for a in open_alerts)
    return {
        "records": new_stats,
        "trend": {"prev_avg_score": prev_stats["avg_score"], "delta": delta},
        "alerts": {
            "new": len(alerts),
            "by_level": {level: alert_levels.get(level, 0) for level in ("high", "medium", "low")},
            "open_total": len(open_alerts),
            "open_by_level": {level: open_levels.get(level, 0) for level in ("high", "medium", "low")},
            "open_list": [
                {
                    "student": names.get(a["student_id"], f"学生#{a['student_id']}"),
                    "level": a["risk_level"],
                    "status": a["status"],
                    "reason": _short(a["trigger_reason"], 80),
                }
                for a in sorted(open_alerts, key=lambda a: {"high": 0, "medium": 1, "low": 2}[a["risk_level"]])[:8]
            ],
        },
        "attention": attention[:8],
    }


def _ticket_stats(tickets: list[dict]) -> dict:
    resolved = [t for t in tickets if t["status"] in ("resolved", "closed")]
    durations = [
        (t["update_time"] - t["create_time"]).total_seconds() / 3600
        for t in resolved if t["update_time"] and t["create_time"]
    ]
    satisfaction = [t["satisfaction"] for t in resolved if t["satisfaction"] is not None]
    return {
        "total": len(tickets),
        "by_type": dict(Counter(t["ticket_type"] for t in tickets)),
        "by_category": _top(Counter(t["category"] for t in tickets), 6),
        "by_priority": dict(Counter(t["priority"] for t in tickets)),
        "resolved": len(resolved),
        "avg_resolve_hours": round(sum(durations) / len(durations), 1) if durations else None,
        "satisfaction_avg": round(sum(satisfaction) / len(satisfaction), 1) if satisfaction else None,
    }


def build_complaint_weekly(db: Session, start: date, end: date) -> dict:
    tickets = repository.tickets_between(db, start, end)
    prev_start, prev_end = _previous_period(start, end)
    prev_tickets = repository.tickets_between(db, prev_start, prev_end)
    open_tickets = repository.open_tickets(db)
    today = datetime.now(CST).date()
    overdue = [
        t for t in open_tickets if (today - t["create_time"].date()).days >= 7
    ]
    names = repository.students_by_id(db, sorted({t["student_id"] for t in open_tickets}))

    stats = _ticket_stats(tickets)
    stats["prev_total"] = len(prev_tickets)
    stats["change_pct"] = _pct(len(tickets), len(prev_tickets))
    return {
        "tickets": stats,
        "status_now": dict(Counter(t["status"] for t in tickets)),
        "open": {
            "total": len(open_tickets),
            "by_status": dict(Counter(t["status"] for t in open_tickets)),
            "overdue7": [
                {
                    "title": _short(t["title"], 40),
                    "student": names.get(t["student_id"], f"学生#{t['student_id']}"),
                    "status": t["status"],
                    "days_open": (today - t["create_time"].date()).days,
                    "priority": t["priority"],
                }
                for t in sorted(overdue, key=lambda t: t["create_time"])[:8]
            ],
            "overdue7_count": len(overdue),
        },
        "samples": [
            {"title": _short(t["title"], 40), "category": t["category"], "type": t["ticket_type"]}
            for t in tickets[:8]
        ],
    }


BUILDERS = {
    "customer_ops": lambda db, start, end, user: build_customer_ops(db, start, end),
    "daily_summary": lambda db, start, end, user: build_daily_summary(
        db, start, end, _department_scope(user)),
    "weekly_summary": lambda db, start, end, user: build_daily_summary(
        db, start, end, _department_scope(user)),
    "psych_weekly": lambda db, start, end, user: build_psych_weekly(db, start, end),
    "complaint_weekly": lambda db, start, end, user: build_complaint_weekly(db, start, end),
}


def _department_scope(user: CurrentUser) -> str | None:
    if user.role_code != "manager":
        return None
    if not user.department:
        raise AppError("FORBIDDEN", 403, "主管需先设置部门才能生成汇总报告")
    return user.department


# --------------------------------------------------------------------------- AI writer


def _load_json(raw: str):
    try:
        # strict=False 容忍模型在字符串里直接换行等情况。
        return json.loads(raw, strict=False)
    except ValueError:
        return None


def _parse_ai(text: str) -> dict:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1].removeprefix("json").strip()
    data = _load_json(cleaned)
    if isinstance(data, str):
        data = _load_json(data)
    if not isinstance(data, dict):
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start >= 0 and end > start:
            data = _load_json(cleaned[start:end + 1])
    if not isinstance(data, dict):
        return {"summary": cleaned[:2000], "key_points": [], "risks": [], "actions": []}
    return {
        "summary": str(data.get("summary") or "").strip(),
        "key_points": [str(x)[:200] for x in data.get("key_points") or []][:8],
        "risks": [str(x)[:200] for x in data.get("risks") or []][:8],
        "actions": [str(x)[:200] for x in data.get("actions") or []][:8],
    }


def write_narrative(report_label: str, start: date, end: date, metrics: dict) -> dict:
    settings = get_settings()
    error = AppError("REPORT_AI_UNAVAILABLE", 503, "报告撰写服务不可用，请稍后重试")
    if not settings.dify_base_url or not settings.dify_app_key_report:
        raise error
    url = settings.dify_base_url.rstrip("/")
    if not url.endswith("/v1"):
        url += "/v1"
    inputs = {
        "report_type": report_label,
        "period": f"{start.isoformat()} 至 {end.isoformat()}",
        "metrics": json.dumps(metrics, ensure_ascii=False, default=str),
    }
    try:
        with httpx.Client(
            base_url=url + "/",
            timeout=120,
            headers={"Authorization": "Bearer " + settings.dify_app_key_report},
        ) as client:
            response = client.post(
                "workflows/run",
                json={"user": "smart-report", "response_mode": "blocking", "inputs": inputs},
            )
            data = response.raise_for_status().json()["data"]
        if data["status"] != "succeeded":
            raise ValueError("workflow failed")
        return _parse_ai(data["outputs"]["text"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise error from exc


# --------------------------------------------------------------------------- service


def _out(row: dict, generator: str | None = None) -> SmartReport:
    content = row["report_content"]
    if isinstance(content, str):
        content = json.loads(content)
    return SmartReport(
        id=row["id"],
        report_type=row["report_type"],
        report_title=row["report_title"],
        period_start=row["period_start"],
        period_end=row["period_end"],
        status=row["status"],
        generated_by=row["generated_by"],
        generator_name=generator,
        content=content,
        error_message=row["error_message"],
        create_time=row["create_time"],
    )


def generate(db: Session, user: CurrentUser, body: ReportGenerateRequest) -> SmartReport:
    label = REPORT_TYPES[body.report_type]["label"]
    start, end = resolve_period(body.report_type, body.period_start, body.period_end)
    metrics = BUILDERS[body.report_type](db, start, end, user)
    metrics = json.loads(json.dumps(metrics, ensure_ascii=False, default=str))

    report_id = repository.create_report(db, {
        "report_type": body.report_type,
        "report_title": f"{label} · {start.isoformat()} 至 {end.isoformat()}",
        "period_start": start,
        "period_end": end,
        "generated_by": user.id,
        "status": "generating",
    })
    try:
        ai = write_narrative(label, start, end, metrics)
    except AppError as exc:
        repository.update_report(db, report_id, {
            "status": "failed",
            "error_message": exc.message,
            "report_content": {"metrics": metrics, "ai": None},
        })
        raise
    repository.update_report(db, report_id, {
        "status": "completed",
        "report_content": {"metrics": metrics, "ai": ai},
    })
    return _out(repository.get_report(db, report_id), user.real_name)


def list_reports(
    db: Session, report_type: str | None, page: int, page_size: int,
) -> SmartReportPage:
    total, rows = repository.list_reports(db, report_type, (page - 1) * page_size, page_size)
    names = repository.generators_by_id(db, [r["generated_by"] for r in rows if r["generated_by"]])
    return SmartReportPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_out(row, names.get(row["generated_by"])) for row in rows],
    )


def get_report(db: Session, report_id: int) -> SmartReport:
    row = repository.get_report(db, report_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "报告不存在")
    names = repository.generators_by_id(db, [row["generated_by"]] if row["generated_by"] else [])
    return _out(row, names.get(row["generated_by"]))
