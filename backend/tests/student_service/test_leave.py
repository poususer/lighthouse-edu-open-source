from sqlalchemy import select

from app.modules.notification import repository as notification_repository
from app.modules.todo import repository as todo_repository
from tests.factories import make_user
from tests.student_service.helpers import add_handler, add_student, create_leave, decide, login

LEAVE = "/api/v1/leave-requests"


def test_create_leave_writes_pending_todo(client, db):
    teacher = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)

    response = create_leave(client, login(client, student))

    assert response.status_code == 201
    body = response.json()
    assert body["student_id"] == student_id
    assert body["status"] == "pending"
    assert body["approver_id"] == teacher.id
    assert body["start_time"].endswith("+08:00")
    todo = db.execute(select(todo_repository.todo_item).where(
        todo_repository.todo_item.c.related_type == "leave_request",
        todo_repository.todo_item.c.related_id == body["id"],
    )).mappings().one()
    assert todo["assignee_id"] == teacher.id
    assert todo["todo_type"] == "leave_approval"
    assert todo["status"] == "pending"


def test_decision_notifies_student_and_completes_todo(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()

    response = decide(client, login(client, teacher), leave["id"], comment="同意")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["approval_comment"] == "同意"
    assert body["approval_time"] is not None

    notifications = db.execute(select(notification_repository.notification_log).where(
        notification_repository.notification_log.c.user_id == student.id,
    )).mappings().all()
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "leave_decided"
    assert notifications[0]["related_type"] == "leave_request"
    assert notifications[0]["related_id"] == leave["id"]

    todo = db.execute(select(todo_repository.todo_item).where(
        todo_repository.todo_item.c.related_type == "leave_request",
        todo_repository.todo_item.c.related_id == leave["id"],
    )).mappings().one()
    assert todo["status"] == "done"
    assert todo["completed_time"] is not None


def test_student_sees_only_own_leaves(client, db):
    first, _ = add_student(db)
    second, second_id = add_student(db)
    leave_id = create_leave(client, login(client, first)).json()["id"]
    create_leave(client, login(client, second))
    headers = login(client, first)

    response = client.get(LEAVE, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [leave_id]

    forbidden = client.get(LEAVE, params={"student_id": second_id}, headers=headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "FORBIDDEN"


def test_team_leader_sees_class_students_only(client, db):
    leader = make_user(db, role="team_leader")
    other_leader = make_user(db, role="team_leader")
    mine, _ = add_student(db, class_teacher_id=leader.id)
    theirs, theirs_id = add_student(db, class_teacher_id=other_leader.id)
    leave_id = create_leave(client, login(client, mine)).json()["id"]
    create_leave(client, login(client, theirs))
    headers = login(client, leader)

    response = client.get(LEAVE, headers=headers)

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == leave_id

    forbidden = client.get(LEAVE, params={"student_id": theirs_id}, headers=headers)
    assert forbidden.status_code == 403


def test_employee_sees_handled_students_only(client, db):
    employee = make_user(db, role="employee")
    mine, mine_id = add_student(db)
    theirs, theirs_id = add_student(db)
    add_handler(db, employee_id=employee.id, student_id=mine_id)
    leave_id = create_leave(client, login(client, mine)).json()["id"]
    create_leave(client, login(client, theirs))
    headers = login(client, employee)

    response = client.get(LEAVE, headers=headers)

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == leave_id
    assert client.get(LEAVE, params={"student_id": theirs_id}, headers=headers).status_code == 403


def test_employee_class_teacher_sees_class_leaves(client, db):
    teacher = make_user(db, role="employee")
    mine, _ = add_student(db, class_teacher_id=teacher.id)
    theirs, theirs_id = add_student(db)
    leave_id = create_leave(client, login(client, mine)).json()["id"]
    create_leave(client, login(client, theirs))
    headers = login(client, teacher)

    response = client.get(LEAVE, params={"student_id": theirs_id}, headers=headers)
    assert response.status_code == 403
    response = client.get(LEAVE, headers=headers)
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == leave_id


def test_non_approver_cannot_decide(client, db):
    teacher = make_user(db, role="team_leader")
    outsider = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()

    response = decide(client, login(client, outsider), leave["id"])

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_decision_is_single_use(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()
    headers = login(client, teacher)

    assert decide(client, headers, leave["id"]).status_code == 200
    response = decide(client, headers, leave["id"])

    assert response.status_code == 409
    assert response.json()["code"] == "ALREADY_DECIDED"


def test_admin_can_decide(client, db):
    teacher = make_user(db, role="team_leader")
    admin = make_user(db, role="admin")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()

    response = decide(client, login(client, admin), leave["id"])

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    todo = db.execute(select(todo_repository.todo_item).where(
        todo_repository.todo_item.c.related_id == leave["id"])).mappings().one()
    assert todo["assignee_id"] == teacher.id and todo["status"] == "done"


def test_leave_requires_valid_times_and_reason(client, db):
    student, _ = add_student(db)
    headers = login(client, student)

    reversed_time = create_leave(
        client, headers,
        start_time="2026-12-03T09:00:00+08:00",
        end_time="2026-12-01T18:00:00+08:00",
    )
    blank_reason = create_leave(client, headers, reason="   ")

    assert reversed_time.status_code == 400
    assert blank_reason.status_code == 400


def test_decision_requires_comment(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    leave = create_leave(client, login(client, student)).json()

    response = decide(client, login(client, teacher), leave["id"], comment=None)

    assert response.status_code == 400


def test_notification_failure_rolls_back_decision(client, db, monkeypatch):
    from app.core.errors import AppError
    from app.modules.notification import service as notifications
    from app.modules.student_service import repository

    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    request_id = create_leave(client, login(client, student)).json()['id']
    headers = login(client, teacher)
    def unavailable(*args, **kwargs):
        raise AppError('UNAVAILABLE', 503, '测试通知不可用')
    with monkeypatch.context() as patch:
        patch.setattr(notifications, 'notify', unavailable)
        assert decide(client, headers, request_id).status_code == 503
    assert repository.get_leave(db, request_id)['status'] == 'pending'
    assert db.scalar(select(todo_repository.todo_item.c.status)) == 'pending'
    assert decide(client, headers, request_id).status_code == 200


def test_leave_attachment_requires_file_access(client, db, db_engine, tmp_path, monkeypatch):
    from app.core.config import get_settings
    from app.modules.file.repository import files
    files.metadata.create_all(db_engine)
    monkeypatch.setattr(get_settings(), 'upload_dir', str(tmp_path))
    owner, _ = add_student(db)
    other, _ = add_student(db)
    headers = login(client, owner)
    ref = client.post('/api/v1/files', headers=headers, files={'file': ('proof.pdf', b'example')}).json()
    leave = create_leave(client, headers, attachment_file_id=ref['file_id'])
    assert leave.status_code == 201 and leave.json()['attachment_url'] == ref['url']
    assert create_leave(client, login(client, other), attachment_file_id=ref['file_id']).status_code == 403
