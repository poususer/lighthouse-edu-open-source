from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.modules.ai_action import actions, service as action_service
from app.modules.ai_action.models import ai_action_execution, metadata
from app.modules.ai_quality.models import (
    ai_action_metric,
    metadata as quality_metadata,
)
from app.modules.event import repository as event_repository
from app.modules.event import service as event_service
from app.modules.event.schemas import EventWriteRequest
from app.modules.feedback import repository as feedback_repository
from app.modules.lead import repository as lead_repository
from app.modules.student_service import repository as student_repository
from tests.lead.conftest import make_lead

BASE = "/api/v1/internal/ai/actions"


def _schema(db_engine):
    student_repository.metadata.create_all(db_engine)
    feedback_repository.metadata.create_all(db_engine)
    lead_repository.metadata.create_all(db_engine)
    event_repository.metadata.create_all(db_engine)
    with db_engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN contact_info TEXT")
        columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(student_info)")
        }
        for name, definition in (
            ("student_no", "TEXT"),
            ("school", "TEXT"),
            ("major", "TEXT"),
            ("grade", "TEXT"),
            ("abroad_country", "TEXT"),
            ("class_teacher_id", "INTEGER"),
            ("enroll_date", "DATE"),
            ("status", "TEXT NOT NULL DEFAULT 'active'"),
            ("create_time", "DATETIME"),
            ("update_time", "DATETIME"),
        ):
            if name not in columns:
                conn.exec_driver_sql(f"ALTER TABLE student_info ADD COLUMN {name} {definition}")
    metadata.create_all(db_engine)
    quality_metadata.create_all(db_engine)


def test_leave_asks_for_missing_fields_then_executes_once(
    client, db, student, service_headers, db_engine, monkeypatch,
):
    _schema(db_engine)
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    partial = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "student.leave.create",
            "parameters": {"leave_type": "病假"},
            "chat_session_id": "chat-one",
        },
    )
    assert partial.status_code == 200
    assert partial.json()["status"] == "needs_input"
    assert [item["name"] for item in partial.json()["missing_fields"]] == [
        "start_time", "end_time", "reason",
    ]

    ready = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "student.leave.create",
            "parameters": {
                "leave_type": "病假",
                "start_time": "2026-12-01T09:00:00+08:00",
                "end_time": "2026-12-01T17:00:00+08:00",
                "reason": "就医",
            },
            "chat_session_id": "chat-one",
        },
    )
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["normalized_parameters"]["leave_type"] == "sick"
    assert "申请编号" not in body["confirmation_text"]

    class FrozenDateTime(datetime):
        current = datetime(2026, 12, 1, 10, 1, tzinfo=timezone(timedelta(hours=8)))

        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return cls.current.replace(tzinfo=None)
            return cls.current.astimezone(tz)

    monkeypatch.setattr(action_service, "datetime", FrozenDateTime)
    first = client.post(
        f"{BASE}/execute",
        headers=headers,
        json={"action_token": body["action_token"], "confirmed": True},
    )
    FrozenDateTime.current = datetime(
        2026, 12, 1, 10, 31, tzinfo=timezone(timedelta(hours=8))
    )
    second = client.post(
        f"{BASE}/execute",
        headers=headers,
        json={"action_token": body["action_token"], "confirmed": True},
    )
    assert first.status_code == 200 and first.json()["created"] is True
    assert second.status_code == 200 and second.json()["created"] is False
    rows = db.execute(select(ai_action_execution)).mappings().all()
    assert len(rows) == 1
    metric_rows = db.execute(
        select(ai_action_metric).order_by(ai_action_metric.c.id)
    ).mappings().all()
    assert [
        (row["event"], row["outcome"]) for row in metric_rows
    ] == [
        ("prepare", "needs_input"),
        ("prepare", "ready"),
        ("execute", "success"),
        ("execute", "idempotent"),
    ]


def test_leave_normalizes_natural_language(
    client, student, service_headers, db_engine, monkeypatch,
):
    _schema(db_engine)
    fixed_now = datetime(2026, 12, 1, 10, 0, tzinfo=timezone(timedelta(hours=8)))
    monkeypatch.setattr(actions, "_leave_now", lambda: fixed_now)
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "student.leave.create",
            "parameters": {
                "leave_type": "发烧了",
                "start_time": "明天09:00",
                "end_time": "明天18:00",
                "reason": "发烧",
            },
            "chat_session_id": "natural-leave-chat",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    normalized = body["normalized_parameters"]
    assert normalized["leave_type"] == "sick"
    assert normalized["start_time"] == "2026-12-02T09:00:00+08:00"
    assert normalized["end_time"] == "2026-12-02T18:00:00+08:00"
    assert normalized["reason"] == "发烧"


def test_execution_requires_confirmation_and_matching_actor(
    client, db, student, employee, service_headers, db_engine,
):
    _schema(db_engine)
    student_headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    ready = client.post(
        f"{BASE}/prepare",
        headers=student_headers,
        json={
            "action": "student.feedback.create",
            "parameters": {
                "ticket_type": "建议",
                "title": "食堂建议",
                "content": "希望增加早餐种类",
            },
        },
    ).json()
    denied = client.post(
        f"{BASE}/execute",
        headers=student_headers,
        json={"action_token": ready["action_token"], "confirmed": False},
    )
    assert denied.status_code == 400
    wrong_actor = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    mismatch = client.post(
        f"{BASE}/execute",
        headers=wrong_actor,
        json={"action_token": ready["action_token"], "confirmed": True},
    )
    assert mismatch.status_code == 400


def test_read_action_completes_without_confirmation(
    client, db_engine, student, service_headers,
):
    _schema(db_engine)
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "student.leave.list", "parameters": {}},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["result"]["items"] == []
    assert "action_token" not in response.json()


def test_student_actions_are_role_scoped(client, employee, service_headers):
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "student.event.register", "parameters": {}},
    )
    assert response.status_code == 403


def test_employee_actions_are_role_scoped(client, student, service_headers):
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "employee.lead.list", "parameters": {}},
    )
    assert response.status_code == 403


def test_admin_actions_are_role_scoped(client, employee, service_headers):
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "admin.user.list", "parameters": {}},
    )
    assert response.status_code == 403


def test_admin_user_create_asks_for_required_fields(
    client, admin, service_headers,
):
    headers = {**service_headers, "X-Acting-User-Id": str(admin.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "admin.user.create",
            "parameters": {"username": "new.employee"},
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "needs_input"
    assert [item["name"] for item in response.json()["missing_fields"]] == [
        "real_name", "user_type", "role_code",
    ]


def test_admin_temporary_passwords_are_not_persisted():
    spec = actions.SPECS["admin.user.create"]
    stored = action_service._result_for_storage(spec, {
        "user": {"id": 9},
        "temporary_password": "one-time-secret",
    })
    assert stored == {"user": {"id": 9}}
    reset = actions.SPECS["admin.user.reset_password"]
    stored = action_service._result_for_storage(reset, {
        "user_id": 9,
        "temporary_password": "one-time-secret",
    })
    assert stored == {"user_id": 9}


def test_employee_action_asks_for_required_fields(
    client, employee, service_headers,
):
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "employee.lead.create",
            "parameters": {"customer_name": "张女士"},
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "needs_input"
    assert [item["name"] for item in response.json()["missing_fields"]] == [
        "contact_info",
    ]
    assert response.json()["normalized_parameters"]["customer_name"] == "张女士"


def test_claim_lead_resolves_name_without_asking_for_internal_id(
    client, db, db_engine, employee, service_headers, lead_messages,
):
    _schema(db_engine)
    lead_id = make_lead(
        db, None, customer_name="胡景行", contact_info="13800001234",
        source_channel="site", pool_since=datetime.now(), create_time=datetime.now(),
    )
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    prepared = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "employee.lead.claim",
            "parameters": {"query": "胡景行"},
            "chat_session_id": "claim-chat",
        },
    )
    assert prepared.status_code == 200
    body = prepared.json()
    assert body["status"] == "ready"
    assert body["normalized_parameters"]["lead_id"] == lead_id
    assert "胡景行" in body["confirmation_text"]
    assert "尾号 1234" in body["confirmation_text"]
    assert "13800001234" not in body["confirmation_text"]

    fallback = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "employee.lead.claim",
            "parameters": {"customer_name": "胡景行"},
            "chat_session_id": "claim-chat",
        },
    )
    assert fallback.status_code == 200
    assert fallback.json()["normalized_parameters"]["lead_id"] == lead_id

    claimed = client.post(
        f"{BASE}/execute",
        headers=headers,
        json={"action_token": body["action_token"], "confirmed": True},
    )
    assert claimed.status_code == 200
    assert claimed.json()["result"]["owner_employee_id"] == employee.id


def test_claim_lead_asks_for_phone_tail_when_name_is_ambiguous(
    client, db, db_engine, employee, service_headers, lead_messages,
):
    _schema(db_engine)
    lead_ids = {}
    for contact in ("13800001234", "13900005678"):
        lead_ids[contact] = make_lead(
            db, None, customer_name="胡景行", contact_info=contact,
            source_channel="site", pool_since=datetime.now(), create_time=datetime.now(),
        )
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "employee.lead.claim", "parameters": {"query": "胡景行"}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "needs_input"
    assert [item["name"] for item in body["missing_fields"]] == ["query"]
    question = body["missing_fields"][0]["question"]
    assert "尾号 1234" in question and "尾号 5678" in question
    assert "线索编号" not in question
    assert "action_token" not in body

    followed = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={"action": "employee.lead.claim", "parameters": {"query": "尾号5678"}},
    )
    assert followed.status_code == 200
    followed_body = followed.json()
    assert followed_body["status"] == "ready"
    assert followed_body["normalized_parameters"]["lead_id"] == lead_ids["13900005678"]


def test_event_registration_asks_only_for_missing_fields(
    client, student, service_headers,
):
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    response = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "student.event.register",
            "parameters": {},
        },
    )
    assert response.status_code == 200
    assert [item["name"] for item in response.json()["missing_fields"]] == [
        "event_id",
    ]


def test_event_registration_executes_with_authenticated_student(
    client, db, db_engine, student, service_headers,
):
    _schema(db_engine)
    db.execute(event_repository.sys_user.update().where(event_repository.sys_user.c.id == student.id).values(contact_info="13800000001"))
    db.commit()
    event = event_service.create_event(db, EventWriteRequest(
        event_name="求职工作坊",
        event_type="offline",
        start_time=datetime.now() + timedelta(days=5),
        max_participants=20,
    ))
    headers = {**service_headers, "X-Acting-User-Id": str(student.id)}
    ready = client.post(
        f"{BASE}/prepare",
        headers=headers,
        json={
            "action": "student.event.register",
            "parameters": {
                "event_id": event.id,
                "customer_name": "林同学",
                "contact_info": "13800000000",
            },
            "chat_session_id": "event-chat",
        },
    ).json()
    assert ready["status"] == "ready"

    executed = client.post(
        f"{BASE}/execute",
        headers=headers,
        json={"action_token": ready["action_token"], "confirmed": True},
    )
    assert executed.status_code == 200
    assert executed.json()["created"] is True
    assert executed.json()["result"]["event_id"] == event.id
    assert executed.json()["result"]["user_id"] == student.id
    assert executed.json()["result"]["contact_info"] == "13800000001"


def test_action_catalog_has_unique_verified_specs():
    assert len(actions.SPECS) == len(set(actions.SPECS))
    assert all(name == spec.name for name, spec in actions.SPECS.items())
    assert all(callable(spec.prepare) and callable(spec.executor)
               for spec in actions.SPECS.values())
    assert {
        "student.leave.create",
        "employee.lead.create",
        "employee.report.update",
        "employee.ticket.resolve",
        "employee.leave.decide",
        "employee.score.create",
        "employee.psych_alert.update",
        "admin.user.create",
        "admin.course.take_down",
        "admin.event.registration.update",
        "admin.audit.list",
        "admin.quality.metrics",
        "admin.quality.feedback.list",
        "admin.quality.feedback.update",
        "admin.answer_cache.stats",
        "admin.answer_cache.invalidate_scope",
    }.issubset(actions.SPECS)
