from contextlib import contextmanager
from datetime import date, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.audit.models import audit_change, audit_log
from app.modules.feedback import repository as feedback_repository
from app.modules.feedback.repository import metadata as feedback_metadata
from app.modules.psych import repository as psych_repository
from app.modules.psych.repository import metadata as psych_metadata
from app.modules.score import repository as score_repository
from app.modules.score.repository import metadata as score_metadata


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def latest(engine, operation_id):
    with Session(engine) as session:
        row = session.execute(
            select(audit_log)
            .where(audit_log.c.operation_id == operation_id)
            .order_by(audit_log.c.id.desc())
            .limit(1)
        ).mappings().one()
        changes = session.execute(
            select(audit_change)
            .where(audit_change.c.audit_id == row["id"])
            .order_by(audit_change.c.id)
        ).mappings().all()
        return row, changes


@contextmanager
def request_audit(engine, operation_id, path="/audit-test"):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
        "scheme": "http",
        "method": "POST",
        "root_path": "",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "state": {},
    }
    audit.begin_request(Request(scope))
    audit.bind_engine(engine)
    try:
        yield
    finally:
        audit.finish_request(operation_id)


def ticket_values(content):
    now = datetime(2026, 11, 30, 12, 0, 0)
    return {
        "student_id": 1,
        "ticket_type": "complaint",
        "content": content,
        "create_time": now,
        "update_time": now,
    }


def test_login_failure_is_audited_without_raw_username(client, db_engine):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "ghost-user", "password": "not-the-password"},
    )
    assert response.status_code == 401

    row, changes = latest(db_engine, "login")
    assert row["result"] == "failed"
    assert row["error_code"] == "INVALID_CREDENTIALS"
    assert row["actor_kind"] == "anonymous"
    assert row["actor_user_id"] is None
    assert row["actor_key"].startswith("username:")
    assert "ghost-user" not in row["actor_key"]
    assert changes == []


def test_successful_login_identifies_user(client, employee, db_engine):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": employee.username, "password": employee.password},
    )
    assert response.status_code == 200

    row, _ = latest(db_engine, "login")
    assert row["result"] == "success"
    assert row["actor_kind"] == "user"
    assert row["actor_user_id"] == employee.id
    assert row["object_type"] == "sys_user"
    assert row["object_id"] == str(employee.id)


def test_update_records_field_diff_and_redacts_contact(
    client, admin_token, employee, db_engine
):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN contact_info TEXT")
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN create_time DATETIME")

    response = client.patch(
        f"/api/v1/admin/users/{employee.id}",
        headers=bearer(admin_token),
        json={"real_name": "新姓名", "contact_info": "13800000000"},
    )
    assert response.status_code == 200

    row, changes = latest(db_engine, "updateUser")
    assert row["actor_user_id"]
    by_field = {change["field_name"]: change for change in changes}
    assert by_field["real_name"]["old_value"] == employee.username
    assert by_field["real_name"]["new_value"] == "新姓名"
    assert by_field["real_name"]["value_redacted"] == 0
    assert by_field["contact_info"]["old_value"] is None
    assert by_field["contact_info"]["new_value"] is None
    assert by_field["contact_info"]["value_redacted"] == 1
    assert "password_hash" not in by_field


def test_sensitive_read_is_audited(client, admin_token, db_engine):
    feedback_metadata.create_all(db_engine)
    response = client.get(
        "/api/v1/feedback-tickets",
        headers=bearer(admin_token),
    )
    assert response.status_code == 200

    row, changes = latest(db_engine, "listFeedbackTickets")
    assert row["action"] == "view"
    assert row["object_type"] == "feedback_ticket_list"
    assert changes == []


def test_audit_query_is_read_only_and_meta_audited(client, admin_token, db_engine):
    response = client.get(
        "/api/v1/admin/audit-logs",
        headers=bearer(admin_token),
        params={"action": "login", "page_size": 5},
    )
    assert response.status_code == 200
    assert {"page", "page_size", "total", "items"} <= set(response.json())

    row, _ = latest(db_engine, "listAuditLogs")
    assert row["action"] == "audit_query"
    assert row["object_type"] == "audit_log_list"


def test_audit_query_requires_admin(client, employee_token):
    response = client.get(
        "/api/v1/admin/audit-logs",
        headers=bearer(employee_token),
    )
    assert response.status_code == 403


def test_rolled_back_changes_are_not_audited(db_engine):
    feedback_metadata.create_all(db_engine)
    values = ticket_values("committed")

    with request_audit(db_engine, "rollbackProbe"):
        with Session(db_engine) as session:
            feedback_repository.insert_ticket(session, ticket_values("rolled back"))
            session.rollback()
            committed_id = feedback_repository.insert_ticket(session, values)
            session.commit()

    row, changes = latest(db_engine, "rollbackProbe")
    assert row["object_type"] == "student_feedback_ticket"
    assert row["object_id"] == str(committed_id)
    assert {change["object_id"] for change in changes} == {str(committed_id)}
    assert len(changes) == len(values)
    assert len({change["field_name"] for change in changes}) == len(values)


def test_nested_rollback_only_discards_savepoint_changes(db_engine):
    feedback_metadata.create_all(db_engine)
    values = ticket_values("outer")

    with request_audit(db_engine, "nestedRollbackProbe"):
        with Session(db_engine) as session:
            outer_id = feedback_repository.insert_ticket(session, values)
            try:
                with session.begin_nested():
                    feedback_repository.insert_ticket(
                        session, ticket_values("inner")
                    )
                    raise RuntimeError("rollback savepoint")
            except RuntimeError:
                pass
            session.commit()

    row, changes = latest(db_engine, "nestedRollbackProbe")
    assert row["object_id"] == str(outer_id)
    assert {change["object_id"] for change in changes} == {str(outer_id)}
    assert len(changes) == len(values)


def test_sensitive_values_are_redacted(db_engine):
    for metadata in (feedback_metadata, psych_metadata, score_metadata):
        metadata.create_all(db_engine)
    now = datetime(2026, 11, 30, 12, 0, 0)

    with request_audit(db_engine, "sensitiveProbe"):
        with Session(db_engine) as session:
            psych_repository.insert_record(
                session,
                {
                    "student_id": 1,
                    "emotion_tag": "anxious",
                    "emotion_score": 80,
                    "interaction_content": "therapist-only text",
                    "record_date": date(2026, 11, 30),
                    "create_time": now,
                },
            )
            score_repository.insert_score(
                session,
                {
                    "student_id": 1,
                    "course_name": "Mathematics",
                    "score": 95,
                    "semester": "2026-fall",
                    "recorded_by": 1,
                    "create_time": now,
                },
            )
            feedback_repository.insert_ticket(
                session, ticket_values("complaint body")
            )
            session.commit()

    _, changes = latest(db_engine, "sensitiveProbe")
    assert {change["object_type"] for change in changes} == {
        "student_psych_record",
        "student_score",
        "student_feedback_ticket",
    }
    assert all(change["old_value"] is None for change in changes)
    assert all(change["new_value"] is None for change in changes)
    assert all(change["value_redacted"] == 1 for change in changes)
    assert "therapist-only text" not in repr(changes)
    assert "complaint body" not in repr(changes)
