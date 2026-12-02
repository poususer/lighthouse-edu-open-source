from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import audit_change, audit_log
from app.modules.feedback import repository as feedback_repository
from app.modules.notification import repository as notification_repository
from app.modules.psych import repository as psych_repository
from app.modules.student_service import repository as student_repository
from app.modules.todo import repository as todo_repository
from app.modules.todo import service as todo_service
from tests.factories import make_user
from tests.student_service.helpers import add_student, create_leave, decide, login

NOW = datetime(2026, 12, 1, 10, 0, 0)


def _transfer(client, account, student_id: int, target_id: int, reason: str | None = None):
    body = {"class_teacher_id": target_id}
    if reason is not None:
        body["reason"] = reason
    return client.post(
        f"/api/v1/students/{student_id}/transfer", json=body, headers=login(client, account),
    )


def _add_ticket(db, student_id: int, assignee_id: int, *, status: str = "pending") -> int:
    ticket_id = feedback_repository.insert_ticket(db, {
        "student_id": student_id,
        "ticket_type": "complaint",
        "title": "签证材料问题",
        "content": "材料被退回",
        "status": status,
        "priority": "medium",
        "assignee_id": assignee_id,
        "is_notified": 0,
        "create_time": NOW,
        "update_time": NOW,
    })
    if status in ("pending", "processing"):
        todo_service.create_todo(
            assignee_id, "complaint_follow", "反馈跟进",
            related_type="feedback_ticket", related_id=ticket_id, db=db,
        )
    db.commit()
    return ticket_id


def _add_alert(db, student_id: int, teacher_id: int, *, status: str = "pending") -> int:
    alert_id = psych_repository.insert_alert(db, {
        "student_id": student_id,
        "trigger_reason": "持续低落",
        "risk_level": "high",
        "status": status,
        "teacher_id": teacher_id,
        "create_time": NOW,
        "update_time": NOW,
    })
    if status in ("pending", "following"):
        todo_service.create_todo(
            teacher_id, "custom", "心理关注",
            related_type="psych_alert", related_id=alert_id, db=db,
        )
    db.commit()
    return alert_id


def _notifications(db, user_id: int):
    return db.execute(
        select(notification_repository.notification_log).where(
            notification_repository.notification_log.c.user_id == user_id,
        )
    ).mappings().all()


def test_teacher_transfers_student_and_loses_access(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)

    response = _transfer(client, teacher, student_id, replacement.id, "分工调整")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "student_id": student_id,
        "class_teacher_id": replacement.id,
        "previous_class_teacher_id": teacher.id,
        "leave_count": 0,
        "ticket_count": 0,
        "alert_count": 0,
    }

    replacement_headers = login(client, replacement)
    profile = client.get(f"/api/v1/students/{student_id}", headers=replacement_headers)
    assert profile.status_code == 200
    assert profile.json()["class_teacher_id"] == replacement.id
    assert client.get(f"/api/v1/students/{student_id}",
                      headers=login(client, teacher)).status_code == 403

    notes = _notifications(db, replacement.id)
    assert len(notes) == 1
    assert notes[0]["notification_type"] == "student_transferred"
    assert notes[0]["related_type"] == "student"
    assert notes[0]["related_id"] == student_id
    assert student.username in notes[0]["content"]
    assert teacher.username in notes[0]["content"]
    assert "请假 0 条、工单 0 条、心理预警 0 条" in notes[0]["content"]
    assert "分工调整" in notes[0]["content"]
    assert [n for n in _notifications(db, student.id)
            if n["notification_type"] == "student_transferred"] == []


def test_transfer_moves_pending_leave_and_its_todo(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()

    response = _transfer(client, teacher, student_id, replacement.id)

    assert response.status_code == 200, response.text
    assert response.json()["leave_count"] == 1
    assert student_repository.get_leave(db, leave["id"])["approver_id"] == replacement.id

    todos = db.execute(
        select(todo_repository.todo_item).where(
            todo_repository.todo_item.c.related_type == "leave_request",
            todo_repository.todo_item.c.related_id == leave["id"],
        )
    ).mappings().all()
    assert len(todos) == 1
    assert todos[0]["assignee_id"] == replacement.id
    assert todos[0]["status"] == "pending"
    old_teacher_headers = login(client, teacher)
    assert client.get("/api/v1/leave-requests", headers=old_teacher_headers).json()["total"] == 0
    assert decide(client, old_teacher_headers, leave["id"]).status_code == 403

    decided = decide(client, login(client, replacement), leave["id"], comment="同意")
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    notes = [n for n in _notifications(db, student.id) if n["notification_type"] == "leave_decided"]
    assert len(notes) == 1
    assert notes[0]["related_id"] == leave["id"]


def test_transfer_moves_open_ticket_and_alert(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    ticket_id = _add_ticket(db, student_id, teacher.id, status="processing")
    alert_id = _add_alert(db, student_id, teacher.id, status="following")

    response = _transfer(client, teacher, student_id, replacement.id)

    assert response.status_code == 200, response.text
    assert response.json()["ticket_count"] == 1
    assert response.json()["alert_count"] == 1
    assert feedback_repository.get_ticket(db, ticket_id)["assignee_id"] == replacement.id
    assert psych_repository.get_alert(db, alert_id)["teacher_id"] == replacement.id

    for related_type, related_id in (("feedback_ticket", ticket_id), ("psych_alert", alert_id)):
        todos = db.execute(
            select(todo_repository.todo_item).where(
                todo_repository.todo_item.c.related_type == related_type,
                todo_repository.todo_item.c.related_id == related_id,
            )
        ).mappings().all()
        assert len(todos) == 1
        assert todos[0]["assignee_id"] == replacement.id
        assert todos[0]["status"] == "pending"
        assert todos[0]["assignee_id"] != teacher.id


def test_transfer_keeps_closed_records_with_old_teacher(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()
    decide(client, login(client, teacher), leave["id"], comment="同意")
    ticket_id = _add_ticket(db, student_id, teacher.id, status="resolved")
    alert_id = _add_alert(db, student_id, teacher.id, status="resolved")

    response = _transfer(client, teacher, student_id, replacement.id)

    assert response.status_code == 200, response.text
    assert response.json()["leave_count"] == 0
    assert response.json()["ticket_count"] == 0
    assert response.json()["alert_count"] == 0
    assert student_repository.get_leave(db, leave["id"])["approver_id"] == teacher.id
    assert feedback_repository.get_ticket(db, ticket_id)["assignee_id"] == teacher.id
    assert psych_repository.get_alert(db, alert_id)["teacher_id"] == teacher.id


def test_transfer_permissions(client, db):
    teacher = make_user(db, role="team_leader")
    employee_teacher = make_user(db, role="employee")
    replacement = make_user(db, role="team_leader")
    manager = make_user(db, role="manager")
    outsider = make_user(db, role="team_leader")
    admin = make_user(db, role="admin")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    employee_student, employee_student_id = add_student(db, class_teacher_id=employee_teacher.id)

    assert _transfer(client, manager, student_id, replacement.id).status_code == 403
    assert _transfer(client, outsider, student_id, replacement.id).status_code == 403
    assert _transfer(client, employee_teacher, student_id, replacement.id).status_code == 403
    assert _transfer(client, student, student_id, replacement.id).status_code == 403

    own = _transfer(client, employee_teacher, employee_student_id, replacement.id)
    assert own.status_code == 200, own.text
    assert own.json()["class_teacher_id"] == replacement.id

    any_student = _transfer(client, admin, student_id, replacement.id)
    assert any_student.status_code == 200, any_student.text
    assert any_student.json()["class_teacher_id"] == replacement.id


def test_transfer_rejects_invalid_targets(client, db):
    teacher = make_user(db, role="team_leader")
    disabled = make_user(db, role="team_leader", status="disabled")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)

    for target in (teacher.id, disabled.id, student.id, 9999):
        response = client.post(
            f"/api/v1/students/{student_id}/transfer",
            json={"class_teacher_id": target}, headers=headers,
        )
        assert response.status_code == 400, (target, response.text)
        assert response.json()["code"] == "INVALID_REQUEST"

    assert student_repository.student_by_id(db, student_id)["class_teacher_id"] == teacher.id
    assert _notifications(db, teacher.id) == []


def test_transfer_is_audited_with_old_and_new_values(client, db, db_engine):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()
    ticket_id = _add_ticket(db, student_id, teacher.id)
    alert_id = _add_alert(db, student_id, teacher.id)

    response = _transfer(client, teacher, student_id, replacement.id)
    assert response.status_code == 200, response.text

    with Session(db_engine) as session:
        row = session.execute(
            select(audit_log)
            .where(audit_log.c.operation_id == "transferStudent")
            .order_by(audit_log.c.id.desc())
            .limit(1)
        ).mappings().one()
        changes = session.execute(
            select(audit_change).where(audit_change.c.audit_id == row["id"])
        ).mappings().all()

    by_key = {(c["object_type"], c["field_name"]): c for c in changes}
    expected = {
        ("student_info", "class_teacher_id"): (teacher.id, replacement.id),
        ("student_admin_service", "approver_id"): (teacher.id, replacement.id),
        ("student_feedback_ticket", "assignee_id"): (teacher.id, replacement.id),
        ("student_psych_alert", "teacher_id"): (teacher.id, replacement.id),
    }
    for key, (old, new) in expected.items():
        change = by_key[key]
        assert change["old_value"] == old
        assert change["new_value"] == new
        assert change["value_redacted"] == 0
