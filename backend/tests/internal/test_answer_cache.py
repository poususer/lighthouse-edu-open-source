from datetime import datetime, timedelta

from sqlalchemy import select, update

from app.modules.ai_answer_cache import service
from app.modules.ai_answer_cache.models import ai_answer_cache, metadata
from tests.factories import make_user

BASE = "/api/v1/internal/ai/answer-cache"
ADMIN_BASE = "/api/v1/admin/ai-answer-cache"


def _schema(db_engine):
    metadata.create_all(db_engine)


def _headers(service_headers, user):
    return {**service_headers, "X-Acting-User-Id": str(user.id)}


def _store(client, headers, *, question, answer="申请条件以学校官网最新要求为准。"):
    return client.post(
        f"{BASE}/store",
        headers=headers,
        json={
            "question": question,
            "channel": "student",
            "knowledge_domain": "student-public",
            "answer": answer,
            "evidence": [
                {
                    "title": "留学申请指南",
                    "content": "申请条件以学校官网最新要求为准。",
                    "score": 0.88,
                }
            ],
            "source_metadata": {"dataset": "student-public"},
        },
    )


def test_same_public_question_is_reused_across_students(
    client, db, db_engine, student, service_headers,
):
    _schema(db_engine)
    second_student = make_user(db, role="student")
    first = _store(
        client,
        _headers(service_headers, student),
        question="课程价格是多少？",
    )
    assert first.status_code == 200
    assert first.json()["stored"] is True

    hit = client.post(
        f"{BASE}/lookup",
        headers=_headers(service_headers, second_student),
        json={
            "question": "请问课程学费多少钱？",
            "channel": "student",
            "knowledge_domain": "student-public",
        },
    )
    assert hit.status_code == 200
    body = hit.json()
    assert body["status"] == "hit"
    assert body["answer"] == "申请条件以学校官网最新要求为准。"
    assert body["citations"][0]["title"] == "留学申请指南"
    assert body["hit_count"] == 1

    row = db.execute(select(ai_answer_cache)).mappings().one()
    assert row["channel"] == "student"
    assert row["access_scope"] == "student"
    assert row["normalized_question"] == "课程费用"


def test_cache_does_not_cross_channel_or_permission_scope(
    client, db_engine, student, employee, admin, service_headers,
):
    _schema(db_engine)
    assert _store(
        client,
        _headers(service_headers, student),
        question="留学申请条件是什么？",
    ).json()["stored"] is True

    employee_miss = client.post(
        f"{BASE}/lookup",
        headers=_headers(service_headers, employee),
        json={
            "question": "留学申请条件是什么？",
            "channel": "employee",
            "knowledge_domain": "staff-public",
        },
    )
    admin_miss = client.post(
        f"{BASE}/lookup",
        headers=_headers(service_headers, admin),
        json={
            "question": "留学申请条件是什么？",
            "channel": "employee",
            "knowledge_domain": "staff-public",
        },
    )
    assert employee_miss.json()["status"] == "miss"
    assert admin_miss.json()["status"] == "miss"


def test_private_action_psychological_and_unsupported_answers_bypass_cache(
    client, db_engine, student, service_headers,
):
    _schema(db_engine)
    headers = _headers(service_headers, student)
    cases = {
        "查询我的成绩": "personal_or_risky",
        "帮我请假三天": "action_or_business",
        "我最近很焦虑，想找人聊聊": "psychological",
    }
    for question, reason in cases.items():
        response = client.post(
            f"{BASE}/lookup",
            headers=headers,
            json={
                "question": question,
                "channel": "student",
                "knowledge_domain": "student-public",
            },
        )
        assert response.status_code == 200
        assert response.json()["status"] == "bypass"
        assert response.json()["reason"] == reason

    no_evidence = client.post(
        f"{BASE}/store",
        headers=headers,
        json={
            "question": "留学申请条件是什么？",
            "channel": "student",
            "knowledge_domain": "student-public",
            "answer": "申请条件以学校官网最新要求为准。",
            "evidence": [],
        },
    )
    no_information = _store(
        client,
        headers,
        question="冰岛有哪些合作院校？",
        answer="目前没有查询到相关信息。",
    )
    assert no_evidence.json() == {
        "stored": False,
        "reason": "no_knowledge_evidence",
    }
    assert no_information.json() == {
        "stored": False,
        "reason": "no_answer_evidence",
    }


def test_expired_answer_is_a_miss(
    client, db, db_engine, student, service_headers,
):
    _schema(db_engine)
    headers = _headers(service_headers, student)
    stored = _store(
        client,
        headers,
        question="留学申请条件是什么？",
    ).json()
    db.execute(
        update(ai_answer_cache)
        .where(ai_answer_cache.c.cache_key == stored["cache_key"])
        .values(expire_time=datetime.now() - timedelta(seconds=1))
    )
    db.commit()
    response = client.post(
        f"{BASE}/lookup",
        headers=headers,
        json={
            "question": "留学申请条件是什么？",
            "channel": "student",
            "knowledge_domain": "student-public",
        },
    )
    assert response.json()["status"] == "miss"


def test_admin_can_read_metrics_and_invalidate_a_scope(
    client, db_engine, student, admin_token, service_headers,
):
    _schema(db_engine)
    headers = _headers(service_headers, student)
    assert _store(
        client,
        headers,
        question="留学申请条件是什么？",
    ).json()["stored"] is True
    assert client.post(
        f"{BASE}/lookup",
        headers=headers,
        json={
            "question": "留学申请条件是什么？",
            "channel": "student",
            "knowledge_domain": "student-public",
        },
    ).json()["status"] == "hit"

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    stats = client.get(
        f"{ADMIN_BASE}/stats",
        headers=admin_headers,
        params={"channel": "student", "access_scope": "student"},
    )
    assert stats.status_code == 200
    body = stats.json()
    assert body["total_lookup_count"] == 1
    assert body["total_hit_count"] == 1
    assert body["hit_rate"] == 1.0
    assert body["entries"][0]["active_entries"] == 1

    removed = client.delete(
        ADMIN_BASE,
        headers=admin_headers,
        params={
            "channel": "student",
            "access_scope": "student",
            "knowledge_domain": "student-public",
        },
    )
    assert removed.status_code == 200
    assert removed.json()["deleted_count"] == 1

    miss = client.post(
        f"{BASE}/lookup",
        headers=headers,
        json={
            "question": "留学申请条件是什么？",
            "channel": "student",
            "knowledge_domain": "student-public",
        },
    )
    assert miss.json()["status"] == "miss"


def test_normalization_is_stable_for_case_punctuation_and_common_synonyms():
    assert service.normalize_question("  GPA，申请条件是什么？！ ") == "gpa申请条件是什么"
    assert service.normalize_question("课程学费多少钱") == service.normalize_question(
        "课程价格是多少"
    )
