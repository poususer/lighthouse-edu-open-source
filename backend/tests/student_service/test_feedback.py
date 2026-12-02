from sqlalchemy import select

from app.modules.feedback import repository as feedback_repository
from app.modules.notification import repository as notification_repository
from app.modules.todo import repository as todo_repository
from tests.factories import make_user
from tests.student_service.helpers import add_student, create_ticket, login

TICKETS = "/api/v1/feedback-tickets"


def _todos(db, ticket_id):
    return db.execute(
        select(todo_repository.todo_item)
        .where(
            todo_repository.todo_item.c.related_type == "feedback_ticket",
            todo_repository.todo_item.c.related_id == ticket_id,
        )
        .order_by(todo_repository.todo_item.c.id)
    ).mappings().all()


def _notifications(db, user_id):
    return db.execute(select(notification_repository.notification_log).where(
        notification_repository.notification_log.c.user_id == user_id,
    )).mappings().all()


def test_student_sees_only_own_tickets(client, db):
    first, _ = add_student(db)
    second, _ = add_student(db)
    mine = create_ticket(client, login(client, first)).json()["id"]
    theirs = create_ticket(client, login(client, second)).json()["id"]
    headers = login(client, first)

    response = client.get(TICKETS, headers=headers)

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert [item["id"] for item in response.json()["items"]] == [mine]
    assert client.get(f"{TICKETS}/{theirs}", headers=headers).status_code == 403


def test_create_assigns_class_teacher_with_todo_and_notification(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)

    response = create_ticket(client, login(client, student))

    assert response.status_code == 201
    body = response.json()
    assert body["assignee_id"] == teacher.id
    assert body["status"] == "pending"

    todos = _todos(db, body["id"])
    assert len(todos) == 1
    assert todos[0]["assignee_id"] == teacher.id
    assert todos[0]["todo_type"] == "complaint_follow"
    assert todos[0]["status"] == "pending"

    notifications = _notifications(db, teacher.id)
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "ticket_assigned"
    assert notifications[0]["related_type"] == "feedback_ticket"
    assert notifications[0]["related_id"] == body["id"]
    assert student.username in notifications[0]["content"]
    assert "签证材料问题" in notifications[0]["content"]


def test_ticket_without_class_teacher_notifies_admins_only(client, db):
    admin = make_user(db, role="admin")
    outsider = make_user(db, role="employee")
    student, _ = add_student(db)

    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    row = feedback_repository.get_ticket(db, ticket_id)
    assert row["assignee_id"] is None
    assert row["status"] == "pending"
    admin_notes = _notifications(db, admin.id)
    assert len(admin_notes) == 1
    assert admin_notes[0]["notification_type"] == "ticket_unassigned"
    assert _notifications(db, outsider.id) == []

    headers = login(client, outsider)
    assert client.get(TICKETS, headers=headers).json()["total"] == 0
    assert client.get(f"{TICKETS}/{ticket_id}", headers=headers).status_code == 403


def test_class_teacher_sees_class_students_tickets(client, db):
    teacher = make_user(db, role="team_leader")
    outsider = make_user(db, role="employee")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    teacher_headers = login(client, teacher)
    visible = client.get(TICKETS, headers=teacher_headers)
    assert visible.status_code == 200
    assert [item["id"] for item in visible.json()["items"]] == [ticket_id]
    assert client.get(f"{TICKETS}/{ticket_id}", headers=teacher_headers).status_code == 200

    outsider_headers = login(client, outsider)
    assert client.get(TICKETS, headers=outsider_headers).json()["total"] == 0
    assert client.get(f"{TICKETS}/{ticket_id}", headers=outsider_headers).status_code == 403


def test_assignee_can_transfer_ticket(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="employee")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]
    headers = login(client, teacher)

    response = client.patch(
        f"{TICKETS}/{ticket_id}", json={"assignee_id": replacement.id}, headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["assignee_id"] == replacement.id

    todos = _todos(db, ticket_id)
    assert len(todos) == 2
    assert todos[0]["assignee_id"] == teacher.id
    assert todos[0]["status"] == "done"
    assert todos[1]["assignee_id"] == replacement.id
    assert todos[1]["status"] == "pending"

    notifications = _notifications(db, replacement.id)
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "ticket_assigned"

    assert client.get(f"{TICKETS}/{ticket_id}", headers=headers).status_code == 200


def test_non_assignee_cannot_transfer_ticket(client, db):
    teacher = make_user(db, role="team_leader")
    outsider = make_user(db, role="employee")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.patch(
        f"{TICKETS}/{ticket_id}", json={"assignee_id": outsider.id},
        headers=login(client, outsider),
    )

    assert response.status_code == 403


def test_non_assignee_cannot_resolve(client, db):
    teacher = make_user(db, role="team_leader")
    outsider = make_user(db, role="employee")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.post(
        f"{TICKETS}/{ticket_id}/resolve",
        json={"solution": "已处理"},
        headers=login(client, outsider),
    )

    assert response.status_code == 403


def test_resolve_completes_todo_and_notifies(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]
    headers = login(client, teacher)

    claimed = client.patch(f"{TICKETS}/{ticket_id}", json={"status": "processing"},
                           headers=headers)
    assert claimed.status_code == 200
    assert claimed.json()["status"] == "processing"

    resolved = client.post(
        f"{TICKETS}/{ticket_id}/resolve",
        json={"solution": "已重新提交材料"},
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["assignee_id"] == teacher.id

    todos = _todos(db, ticket_id)
    assert len(todos) == 1
    assert todos[0]["status"] == "done"
    assert todos[0]["completed_time"] is not None

    notifications = _notifications(db, student.id)
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "ticket_resolved"


def test_resolve_notifies_and_rate_is_single_use(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]
    staff_headers = login(client, teacher)
    client.patch(f"{TICKETS}/{ticket_id}", json={"status": "processing"}, headers=staff_headers)

    resolved = client.post(
        f"{TICKETS}/{ticket_id}/resolve",
        json={"solution": "已重新提交材料"},
        headers=staff_headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    notifications = _notifications(db, student.id)
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "ticket_resolved"

    headers = login(client, student)
    rated = client.post(f"{TICKETS}/{ticket_id}/satisfaction", json={"satisfaction": 5},
                        headers=headers)
    assert rated.status_code == 200
    assert rated.json()["satisfaction"] == 5

    again = client.post(f"{TICKETS}/{ticket_id}/satisfaction", json={"satisfaction": 4},
                        headers=headers)
    assert again.status_code == 409
    assert again.json()["code"] == "ALREADY_RATED"

    resolve_again = client.post(
        f"{TICKETS}/{ticket_id}/resolve", json={"solution": "再处理一次"},
        headers=staff_headers,
    )
    assert resolve_again.status_code == 409
    assert resolve_again.json()["code"] == "ALREADY_RESOLVED"


def test_update_cannot_set_resolved(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]
    headers = login(client, teacher)

    response = client.patch(
        f"{TICKETS}/{ticket_id}",
        json={"assignee_id": teacher.id, "status": "resolved"},
        headers=headers,
    )

    assert response.status_code == 400


def test_rating_requires_resolved_ticket(client, db):
    student, _ = add_student(db)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.post(
        f"{TICKETS}/{ticket_id}/satisfaction", json={"satisfaction": 5},
        headers=login(client, student),
    )

    assert response.status_code == 400


def test_other_student_cannot_rate(client, db):
    owner, _ = add_student(db)
    stranger, _ = add_student(db)
    admin = make_user(db, role="admin")
    ticket_id = create_ticket(client, login(client, owner)).json()["id"]
    client.post(
        f"{TICKETS}/{ticket_id}/resolve", json={"solution": "已处理"}, headers=login(client, admin),
    )

    response = client.post(
        f"{TICKETS}/{ticket_id}/satisfaction", json={"satisfaction": 5},
        headers=login(client, stranger),
    )

    assert response.status_code == 403


def test_manager_sees_department_tickets(client, db):
    teacher = make_user(db, role="team_leader")
    first, _ = add_student(db, class_teacher_id=teacher.id)
    second, _ = add_student(db)
    create_ticket(client, login(client, first))
    create_ticket(client, login(client, second))
    manager = make_user(db, role="manager")

    response = client.get(TICKETS, headers=login(client, manager))

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_admin_can_assign_unassigned_ticket(client, db):
    admin = make_user(db, role="admin")
    employee = make_user(db, role="employee")
    student, _ = add_student(db)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.patch(
        f"{TICKETS}/{ticket_id}", json={"assignee_id": employee.id}, headers=login(client, admin),
    )

    assert response.status_code == 200
    assert response.json()["assignee_id"] == employee.id
    assert [todo["assignee_id"] for todo in _todos(db, ticket_id)] == [employee.id]

    employee_headers = login(client, employee)
    assert client.get(f"{TICKETS}/{ticket_id}", headers=employee_headers).status_code == 200
    assert len(_notifications(db, employee.id)) == 1


def test_ticket_requires_title_and_content(client, db):
    student, _ = add_student(db)
    headers = login(client, student)

    no_title = create_ticket(client, headers, title="  ")
    blank_content = create_ticket(client, headers, content="  ")

    assert no_title.status_code == 400
    assert blank_content.status_code == 400


def test_resolve_without_notify_skips_notification(client, db):
    student, _ = add_student(db)
    admin = make_user(db, role="admin")
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.post(
        f"{TICKETS}/{ticket_id}/resolve",
        json={"solution": "已处理", "notify": False},
        headers=login(client, admin),
    )

    assert response.status_code == 200
    row = db.execute(select(feedback_repository.student_feedback_ticket).where(
        feedback_repository.student_feedback_ticket.c.id == ticket_id,
    )).mappings().one()
    assert row["is_notified"] == 0
    assert _notifications(db, student.id) == []
