from datetime import datetime, timedelta

from app.modules.ai_quality import repository as quality_repository
from app.modules.ai_quality.models import ai_action_metric
from app.modules.ai_answer_cache.models import ai_answer_cache_metric
from app.modules.chat import repository as chat_repository
from tests.internal.conftest import service_headers

INTERNAL_FEEDBACK = "/api/v1/internal/ai/quality/feedback"
ACTION_RUNTIME = "/api/v1/internal/ai/actions"
ADMIN_FEEDBACK = "/api/v1/admin/ai/quality/feedback"
ADMIN_METRICS = "/api/v1/admin/ai/quality/metrics"
NOW = datetime(2026, 11, 30, 12, 0, 0)


def _seed_chat(db, user_id, *, session_id="quality-chat", channel="student"):
    chat_repository.create_session(
        db,
        session_id=session_id,
        user_id=user_id,
        channel=channel,
        visitor_key=None,
        visitor_name=None,
        now=NOW,
    )
    for role, content, minute in (
        ("user", "我的手机号13800138000，请查签证材料", 0),
        (
            "assistant",
            "请联系 applicant@example.com，旧令牌 sk-1234567890abcdef 已失效",
            1,
        ),
        ("user", "这条回答只有 2 分", 2),
    ):
        chat_repository.insert_message(
            db,
            session_id=session_id,
            role=role,
            content=content,
            intent=None,
            tokens_used=None,
            response_time_ms=None,
            now=NOW + timedelta(minutes=minute),
        )
    db.commit()


def test_low_score_is_queued_and_sensitive_fields_are_redacted(
    client, db, student, service_headers,
):
    _seed_chat(db, student.id)
    response = client.post(
        INTERNAL_FEEDBACK,
        headers={
            **service_headers,
            "X-Acting-User-Id": str(student.id),
        },
        json={
            "session_id": "quality-chat",
            "rating": 2,
            "comment": "请打我电话 13900139000",
        },
    )
    assert response.status_code == 200
    assert response.json()["queued"] is True

    row = quality_repository.list_feedback(
        db,
        status=None,
        channel=None,
        limit=10,
    )[0][0]
    assert row["question"] == "我的手机号[已脱敏手机号]，请查签证材料"
    assert "applicant@example.com" not in row["answer"]
    assert "sk-1234567890abcdef" not in row["answer"]
    assert "13900139000" not in row["comment"]


def test_feedback_cannot_be_submitted_for_another_users_session(
    client, db, student, employee, service_headers,
):
    _seed_chat(db, student.id)
    response = client.post(
        INTERNAL_FEEDBACK,
        headers={
            **service_headers,
            "X-Acting-User-Id": str(employee.id),
        },
        json={"session_id": "quality-chat", "rating": 1},
    )
    assert response.status_code == 403


def test_dialogue_can_rate_the_previous_answer(
    client, db, student, service_headers,
):
    _seed_chat(db, student.id)
    headers = {
        **service_headers,
        "X-Acting-User-Id": str(student.id),
    }
    prepared = client.post(
        f"{ACTION_RUNTIME}/prepare",
        headers=headers,
        json={
            "action": "student.answer.feedback",
            "parameters": {"rating": 2, "comment": "没有给出清单"},
            "chat_session_id": "quality-chat",
        },
    )
    assert prepared.status_code == 200
    assert prepared.json()["status"] == "ready"

    executed = client.post(
        f"{ACTION_RUNTIME}/execute",
        headers=headers,
        json={
            "action_token": prepared.json()["action_token"],
            "confirmed": True,
        },
    )
    assert executed.status_code == 200
    assert "改进队列" in executed.json()["message"]
    row = quality_repository.list_feedback(
        db,
        status="open",
        channel="student",
        limit=10,
    )[0][0]
    assert row["rating"] == 2
    assert row["comment"] == "没有给出清单"


def test_admin_handles_feedback_queue(
    client, db, student, admin_token, service_headers,
):
    _seed_chat(db, student.id)
    created = client.post(
        INTERNAL_FEEDBACK,
        headers={
            **service_headers,
            "X-Acting-User-Id": str(student.id),
        },
        json={"session_id": "quality-chat", "rating": 2},
    )
    assert created.status_code == 200
    feedback_id = created.json()["feedback_id"]

    listed = client.get(
        ADMIN_FEEDBACK,
        headers={"Authorization": f"Bearer {admin_token}"},
        params={"status": "open"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    missing_note = client.patch(
        f"{ADMIN_FEEDBACK}/{feedback_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"status": "resolved"},
    )
    assert missing_note.status_code == 400

    resolved = client.patch(
        f"{ADMIN_FEEDBACK}/{feedback_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "status": "resolved",
            "resolution_note": "已补充签证材料说明",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolution_note"] == "已补充签证材料说明"


def test_quality_metrics_aggregate_actions_cache_and_hotspots(
    client, db, admin, student, admin_token,
):
    for values in (
        ("execute", "success", 100),
        ("execute", "success", 300),
        ("execute", "failed", 200),
        ("execute", "idempotent", 50),
        ("prepare", "ready", 10),
    ):
        event, outcome, duration = values
        db.execute(
            ai_action_metric.insert().values(
                event=event,
                action="student.leave.create",
                actor_user_id=admin.id,
                outcome=outcome,
                duration_ms=duration,
                error_code="INVALID_REQUEST" if outcome == "failed" else None,
                create_time=NOW,
            )
        )
    db.execute(
        ai_answer_cache_metric.insert().values(
            metric_date=NOW.date(),
            channel="student",
            access_scope="student",
            knowledge_domain="student-public",
            lookup_count=8,
            hit_count=5,
            miss_count=3,
            bypass_count=1,
            store_count=2,
            update_time=NOW,
        )
    )
    quality_repository.insert_feedback(
        db,
        {
            "session_id": "quality-chat",
            "actor_user_id": student.id,
            "channel": "student",
            "rating": 2,
            "comment": None,
            "question": "签证材料清单",
            "answer": "不完整",
            "status": "open",
            "resolution_note": None,
            "create_time": NOW,
            "update_time": NOW,
        },
    )
    db.commit()

    response = client.get(
        ADMIN_METRICS,
        headers={"Authorization": f"Bearer {admin_token}"},
        params={"days": 7},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["actions"] == {
        "attempts": 4,
        "successes": 2,
        "failures": 1,
        "idempotent": 1,
        "success_rate": 0.6667,
        "tool_failure_rate": 0.3333,
        "p95_latency_ms": 300,
    }
    assert body["cache"]["lookups"] == 8
    assert body["cache"]["hits"] == 5
    assert body["cache"]["hit_rate"] == 0.625
    assert body["unresolved_count"] == 1
    assert body["top_unresolved"][0]["question"] == "签证材料清单"


def test_quality_admin_endpoints_reject_employee(
    client, employee_token,
):
    response = client.get(
        ADMIN_METRICS,
        headers={"Authorization": f"Bearer {employee_token}"},
    )
    assert response.status_code == 403
