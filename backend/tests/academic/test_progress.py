from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.academic import repository as academic_repository
from app.modules.academic import service as academic_service
from app.modules.audit.models import audit_log
from app.modules.notification.repository import notification_log
from tests.academic.helpers import add_deadline, add_progress, add_student, login
from tests.factories import make_user


def _headers(client, account):
    return login(client, account)


def _progress(client, account, student_id, **overrides):
    body = {"target_school": "示例大学", **overrides}
    return client.post(
        f"/api/v1/students/{student_id}/progress",
        json=body,
        headers=_headers(client, account),
    )


def _deadline(client, account, student_id, **overrides):
    body = {
        "deadline_type": "paper",
        "title": "论文开题",
        "deadline": (datetime.now() + timedelta(days=10)).isoformat(timespec="seconds"),
        **overrides,
    }
    return client.post(
        f"/api/v1/students/{student_id}/deadlines",
        json=body,
        headers=_headers(client, account),
    )


# ---------------- 权限矩阵 ----------------

def test_progress_write_permissions(client, db):
    admin = make_user(db, role="admin")
    manager = make_user(db, role="manager")
    leader = make_user(db, role="team_leader")
    employee = make_user(db, role="employee")
    other_employee = make_user(db, role="employee")
    student, own_id = add_student(db, class_teacher_id=leader.id)
    _, other_id = add_student(db, class_teacher_id=leader.id)

    # 管理员可给任意学生新建；主管只读；班主任只能自己学生；普通员工可建单并成为 handler。
    created = _progress(client, admin, own_id)
    assert created.status_code == 201
    assert created.json()["handler_id"] == admin.id
    assert _progress(client, manager, own_id).status_code == 403
    assert _progress(client, leader, own_id).status_code == 201
    assert _progress(client, leader, other_id).status_code == 201
    employee_created = _progress(client, employee, other_id)
    assert employee_created.status_code == 201
    assert employee_created.json()["handler_id"] == employee.id

    _, stranger_id = add_student(db)
    assert _progress(client, leader, stranger_id).status_code == 403
    assert _progress(client, student, own_id).status_code == 403

    # 修改：管理员全部；班主任自己学生；普通员工只能改自己 handler 的。
    leader_created = _progress(client, leader, own_id).json()
    assert client.patch(
        f"/api/v1/progress/{created.json()['id']}",
        json={"stage": "submitted"}, headers=_headers(client, leader),
    ).status_code == 200
    assert client.patch(
        f"/api/v1/progress/{created.json()['id']}",
        json={"stage": "submitted"}, headers=_headers(client, manager),
    ).status_code == 403
    assert client.patch(
        f"/api/v1/progress/{created.json()['id']}",
        json={"stage": "submitted"}, headers=_headers(client, other_employee),
    ).status_code == 403
    assert client.patch(
        f"/api/v1/progress/{leader_created['id']}",
        json={"next_action": "补交成绩单"}, headers=_headers(client, leader),
    ).status_code == 200
    assert client.patch(
        f"/api/v1/progress/{employee_created.json()['id']}",
        json={"next_action": "确认材料"}, headers=_headers(client, employee),
    ).status_code == 200
    assert client.patch(
        f"/api/v1/progress/{employee_created.json()['id']}",
        json={"next_action": "确认材料"}, headers=_headers(client, other_employee),
    ).status_code == 403


def test_admin_handler_must_be_regular_employee(client, db):
    admin = make_user(db, role="admin")
    manager = make_user(db, role="manager")
    leader = make_user(db, role="team_leader")
    employee = make_user(db, role="employee")
    _, student_id = add_student(db, class_teacher_id=leader.id)

    for account in (manager, leader):
        response = _progress(client, admin, student_id, handler_id=account.id)
        assert response.status_code == 400

    accepted = _progress(client, admin, student_id, handler_id=employee.id)
    assert accepted.status_code == 201
    assert accepted.json()["handler_id"] == employee.id


def test_progress_read_scope(client, db):
    leader = make_user(db, role="team_leader")
    manager = make_user(db, role="manager")
    employee = make_user(db, role="employee")
    other_employee = make_user(db, role="employee")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    add_progress(db, student_id=student_id, handler_id=employee.id)

    url = f"/api/v1/students/{student_id}/progress"
    assert client.get(url, headers=_headers(client, manager)).status_code == 200
    assert client.get(url, headers=_headers(client, leader)).status_code == 200
    assert client.get(url, headers=_headers(client, employee)).status_code == 200
    assert client.get(url, headers=_headers(client, other_employee)).status_code == 403
    assert client.get(url, headers=_headers(client, student)).status_code == 200


def test_employee_class_teacher_reads_class_progress(client, db):
    teacher = make_user(db, role="employee")
    handler = make_user(db, role="employee")
    outsider = make_user(db, role="employee")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    progress_id = add_progress(db, student_id=student_id, handler_id=handler.id)

    response = client.get(
        f"/api/v1/students/{student_id}/progress", headers=_headers(client, teacher),
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [progress_id]
    assert client.get(
        f"/api/v1/students/{student_id}/progress", headers=_headers(client, outsider),
    ).status_code == 403


# ---------------- 知悉语义 ----------------

def test_acknowledge_reappears_after_stage_or_next_action_change(client, db):
    leader = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    _, other_id = add_student(db, class_teacher_id=leader.id)
    created = _progress(client, leader, student_id, next_action="准备成绩单")
    progress_id = created.json()["id"]

    mine = client.get("/api/v1/students/me/progress", headers=_headers(client, student)).json()
    assert mine[0]["acknowledged"] is False

    acked = client.post(
        f"/api/v1/students/me/progress/{progress_id}/acknowledge",
        headers=_headers(client, student),
    )
    assert acked.status_code == 200
    assert acked.json()["acknowledged"] is True
    assert acked.json()["ack_time"].endswith("+08:00")

    # 相同内容再次确认仍是已确认。
    assert client.post(
        f"/api/v1/students/me/progress/{progress_id}/acknowledge",
        headers=_headers(client, student),
    ).json()["acknowledged"] is True

    client.patch(
        f"/api/v1/progress/{progress_id}",
        json={"stage": "submitted"}, headers=_headers(client, leader),
    )
    mine = client.get("/api/v1/students/me/progress", headers=_headers(client, student)).json()
    assert mine[0]["acknowledged"] is False

    client.post(
        f"/api/v1/students/me/progress/{progress_id}/acknowledge",
        headers=_headers(client, student),
    )
    client.patch(
        f"/api/v1/progress/{progress_id}",
        json={"next_action": "等待审核"}, headers=_headers(client, leader),
    )
    mine = client.get("/api/v1/students/me/progress", headers=_headers(client, student)).json()
    assert mine[0]["acknowledged"] is False

    # 只能确认自己的申请。
    other, _ = add_student(db, class_teacher_id=leader.id)
    assert client.post(
        f"/api/v1/students/me/progress/{progress_id}/acknowledge",
        headers=_headers(client, other),
    ).status_code == 404


def test_progress_patch_rejects_null_stage(client, db):
    leader = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    progress_id = _progress(client, leader, student_id).json()["id"]

    response = client.patch(
        f"/api/v1/progress/{progress_id}",
        json={"stage": None}, headers=_headers(client, leader),
    )

    assert response.status_code == 400
    mine = client.get(
        "/api/v1/students/me/progress", headers=_headers(client, student),
    ).json()
    assert mine[0]["stage"] == "document_prep"


def test_progress_audit_actions(client, db, db_engine, monkeypatch):
    monkeypatch.setattr(audit, "get_engine", lambda: db_engine)
    leader = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    progress_id = _progress(client, leader, student_id).json()["id"]

    client.patch(
        f"/api/v1/progress/{progress_id}",
        json={"stage": "submitted"}, headers=_headers(client, leader),
    )
    client.post(
        f"/api/v1/students/me/progress/{progress_id}/acknowledge",
        headers=_headers(client, student),
    )
    client.get(
        f"/api/v1/students/{student_id}/progress", headers=_headers(client, leader),
    )

    def latest(operation_id):
        with Session(db_engine) as session:
            return session.execute(
                select(audit_log)
                .where(audit_log.c.operation_id == operation_id)
                .order_by(audit_log.c.id.desc())
                .limit(1)
            ).mappings().one()

    updated = latest("updateStudentProgress")
    assert updated["action"] == "update"
    assert updated["object_type"] == "application_progress"
    assert updated["object_id"] == str(progress_id)

    acked = latest("acknowledgeMyProgress")
    assert acked["action"] == "acknowledge"
    assert acked["object_type"] == "application_progress"

    listed = latest("listStudentProgress")
    assert listed["action"] == "view"
    assert listed["object_type"] == "student_info"
    assert listed["object_id"] == str(student_id)


# ---------------- 学业节点 ----------------

def test_deadline_permissions_and_general_ddl(client, db):
    admin = make_user(db, role="admin")
    manager = make_user(db, role="manager")
    leader = make_user(db, role="team_leader")
    employee = make_user(db, role="employee")
    student_a, a_id = add_student(db, class_teacher_id=leader.id)
    student_b, b_id = add_student(db, class_teacher_id=leader.id)

    general = client.post(
        "/api/v1/deadlines/general",
        json={"deadline_type": "visa", "title": "签证材料",
              "deadline": (datetime.now() + timedelta(days=20)).isoformat(timespec="seconds")},
        headers=_headers(client, admin),
    )
    assert general.status_code == 201
    general_id = general.json()["id"]
    assert general.json()["source"] == "general"
    assert client.post(
        "/api/v1/deadlines/general",
        json={"deadline_type": "visa", "title": "不是管理员",
              "deadline": (datetime.now() + timedelta(days=20)).isoformat(timespec="seconds")},
        headers=_headers(client, leader),
    ).status_code == 403

    personal = _deadline(client, leader, a_id)
    assert personal.status_code == 201
    assert personal.json()["source"] == "personal"
    personal_a = personal.json()["id"]
    personal_b = _deadline(client, leader, b_id).json()["id"]
    assert _deadline(client, employee, a_id).status_code == 403
    assert _deadline(client, manager, a_id).status_code == 403
    assert _deadline(client, leader, 999999).status_code == 404

    # 通用 DDL 两类学生都能看到。
    expected = {a_id: {general_id, personal_a}, b_id: {general_id, personal_b}}
    for account, sid in ((student_a, a_id), (student_b, b_id)):
        items = client.get(
            f"/api/v1/students/{sid}/deadlines", headers=_headers(client, account),
        ).json()
        assert {item["id"] for item in items} == expected[sid]
        assert any(item["source"] == "general" for item in items)

    # 甲名下完成，不影响乙。
    done = client.post(
        f"/api/v1/students/{a_id}/deadlines/{general_id}/complete",
        json={"done": True}, headers=_headers(client, leader),
    )
    assert done.status_code == 200
    assert done.json()["status"] == "done"

    a_items = {item["id"]: item for item in client.get(
        f"/api/v1/students/{a_id}/deadlines", headers=_headers(client, student_a)).json()}
    b_items = {item["id"]: item for item in client.get(
        f"/api/v1/students/{b_id}/deadlines", headers=_headers(client, student_b)).json()}
    assert a_items[general_id]["status"] == "done"
    assert b_items[general_id]["status"] == "pending"

    # 学生与普通员工不能标完成。
    assert client.post(
        f"/api/v1/students/{a_id}/deadlines/{general_id}/complete",
        json={"done": True}, headers=_headers(client, student_a),
    ).status_code == 403
    assert client.post(
        f"/api/v1/students/{a_id}/deadlines/{general_id}/complete",
        json={"done": True}, headers=_headers(client, employee),
    ).status_code == 403

    # 取消完成后恢复待完成。
    undone = client.post(
        f"/api/v1/students/{a_id}/deadlines/{general_id}/complete",
        json={"done": False}, headers=_headers(client, leader),
    )
    assert undone.json()["status"] == "pending"


def test_deadline_update_permissions(client, db):
    admin = make_user(db, role="admin")
    leader = make_user(db, role="team_leader")
    other_leader = make_user(db, role="team_leader")
    employee = make_user(db, role="employee")
    _, student_id = add_student(db, class_teacher_id=leader.id)
    personal = _deadline(client, leader, student_id).json()
    general = client.post(
        "/api/v1/deadlines/general",
        json={"deadline_type": "exam", "title": "期末考试",
              "deadline": (datetime.now() + timedelta(days=10)).isoformat(timespec="seconds")},
        headers=_headers(client, admin),
    ).json()

    assert client.patch(
        f"/api/v1/deadlines/{personal['id']}",
        json={"title": "论文定稿"}, headers=_headers(client, leader),
    ).status_code == 200
    assert client.patch(
        f"/api/v1/deadlines/{personal['id']}",
        json={"title": "越权"}, headers=_headers(client, other_leader),
    ).status_code == 403
    assert client.patch(
        f"/api/v1/deadlines/{personal['id']}",
        json={"title": "越权"}, headers=_headers(client, employee),
    ).status_code == 403
    assert client.patch(
        f"/api/v1/deadlines/{general['id']}",
        json={"title": "越权"}, headers=_headers(client, leader),
    ).status_code == 403
    assert client.patch(
        f"/api/v1/deadlines/{general['id']}",
        json={"title": "签证材料清单"}, headers=_headers(client, admin),
    ).status_code == 200


def test_overdue_deadline_is_missed_and_not_reminded(client, db):
    leader = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    overdue = add_deadline(
        db, student_id=student_id, title="已过期节点",
        when=datetime.now() - timedelta(days=1),
        reminder_enabled=1, reminder_days=[7, 3, 1],
    )

    sent = academic_service.run_deadline_reminders(db)
    db.commit()

    assert sent == 0
    items = client.get(
        "/api/v1/students/me/deadlines", headers=_headers(client, student),
    ).json()
    assert {item["id"]: item["status"] for item in items}[overdue] == "missed"


# ---------------- 提醒去重 ----------------

def _notifications(db, user_id):
    return db.execute(
        select(notification_log).where(notification_log.c.user_id == user_id)
    ).mappings().all()


def test_reminder_is_sent_once_and_survives_restart(client, db, db_engine):
    student, student_id = add_student(db)
    deadline_id = add_deadline(
        db, student_id=student_id, title="7 天内到期",
        when=datetime.now() + timedelta(days=6, hours=12),
        reminder_enabled=1, reminder_days=[7, 3, 1],
    )

    assert academic_service.run_deadline_reminders(db) == 1
    db.commit()
    rows = _notifications(db, student.id)
    assert len(rows) == 1
    assert rows[0]["notification_type"] == "deadline_reminder"
    assert rows[0]["related_type"] == "academic_deadline"
    assert rows[0]["related_id"] == deadline_id

    # 进程重启：新会话再跑一次，不重复发送。
    with Session(db_engine) as fresh:
        assert academic_service.run_deadline_reminders(fresh) == 0
        fresh.commit()
    db.expire_all()
    assert len(_notifications(db, student.id)) == 1

    # 同一节点跨档期仍可再发一次。
    db.execute(
        text("UPDATE academic_deadline SET deadline = :when WHERE id = :id"),
        {"when": datetime.now() + timedelta(days=2, hours=12), "id": deadline_id},
    )
    db.commit()
    assert academic_service.run_deadline_reminders(db) == 1
    db.commit()
    assert len(_notifications(db, student.id)) == 2


def test_reminder_sends_only_closest_tier_per_run(client, db):
    student, student_id = add_student(db)

    first_id = add_deadline(
        db, student_id=student_id, title="两天半后到期",
        when=datetime.now() + timedelta(days=2, hours=12),
        reminder_enabled=1, reminder_days=[7, 3, 1],
    )
    assert academic_service.run_deadline_reminders(db) == 1
    db.commit()
    assert len(_notifications(db, student.id)) == 1
    rows = db.execute(
        select(academic_repository.academic_deadline_reminder)
        .where(academic_repository.academic_deadline_reminder.c.deadline_id == first_id)
        .order_by(academic_repository.academic_deadline_reminder.c.days_before.desc())
    ).mappings().all()
    assert [(row["days_before"], row["status"]) for row in rows] == [
        (7, "skipped"), (3, "sent"),
    ]

    # 下一轮不重复补发被覆盖的档期。
    assert academic_service.run_deadline_reminders(db) == 0

    second_id = add_deadline(
        db, student_id=student_id, title="半天后到期",
        when=datetime.now() + timedelta(hours=12),
        reminder_enabled=1, reminder_days=[7, 3, 1],
    )
    assert academic_service.run_deadline_reminders(db) == 1
    db.commit()
    assert len(_notifications(db, student.id)) == 2
    rows = db.execute(
        select(academic_repository.academic_deadline_reminder)
        .where(academic_repository.academic_deadline_reminder.c.deadline_id == second_id)
        .order_by(academic_repository.academic_deadline_reminder.c.days_before.desc())
    ).mappings().all()
    assert [(row["days_before"], row["status"]) for row in rows] == [
        (7, "skipped"), (3, "skipped"), (1, "sent"),
    ]
    assert academic_service.run_deadline_reminders(db) == 0


def test_reminder_skips_completed_and_disabled(client, db):
    leader = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=leader.id)
    completed_id = add_deadline(
        db, student_id=student_id, title="已完成",
        when=datetime.now() + timedelta(days=6), reminder_enabled=1,
    )
    disabled_id = add_deadline(
        db, student_id=student_id, title="关闭提醒",
        when=datetime.now() + timedelta(days=6),
        reminder_enabled=0, reminder_days=[7, 3, 1],
    )

    client.post(
        f"/api/v1/students/{student_id}/deadlines/{completed_id}/complete",
        json={"done": True}, headers=_headers(client, leader),
    )
    assert academic_service.run_deadline_reminders(db) == 0
    db.commit()
    assert _notifications(db, student.id) == []

    # 关闭提醒的节点即使到期也不提醒。
    db.execute(
        text("UPDATE academic_deadline SET deadline = :when WHERE id = :id"),
        {"when": datetime.now() + timedelta(days=6), "id": disabled_id},
    )
    db.commit()
    assert academic_service.run_deadline_reminders(db) == 0


def test_general_deadline_reminds_each_student_once(client, db):
    student_a, a_id = add_student(db)
    student_b, b_id = add_student(db)
    general_id = add_deadline(
        db, student_id=None, title="通用签证 DDL",
        when=datetime.now() + timedelta(days=6, hours=12),
        reminder_enabled=1, reminder_days=[7, 3, 1],
    )

    assert academic_service.run_deadline_reminders(db) == 2
    db.commit()
    for account in (student_a, student_b):
        rows = _notifications(db, account.id)
        assert len(rows) == 1
        assert rows[0]["related_id"] == general_id
    assert academic_service.run_deadline_reminders(db) == 0
