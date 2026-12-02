import pytest
from sqlalchemy import text

from app.core.errors import AppError
from app.modules.todo import service
from tests.todo.conftest import login, make_staff, make_todo

PREFIX = "/api/v1/todos"


def test_list_only_own_todos(client, db):
    alice = make_staff(db)
    bob = make_staff(db)
    alice_todo = make_todo(db, alice.id, title="Alice 的待办")
    bob_todo = make_todo(db, bob.id, title="Bob 的待办")
    headers = login(client, alice)

    response = client.get(PREFIX, headers=headers)
    assert response.status_code == 200
    assert response.json()["total"] == 1
    item = response.json()["items"][0]
    assert item["id"] == alice_todo
    assert item["assignee_id"] == alice.id
    assert "completed_time" not in item
    assert "due_time" not in item

    admin = make_staff(db, role="admin", department=None)
    admin_list = client.get(PREFIX, headers=login(client, admin))
    assert admin_list.json()["total"] == 0
    assert bob_todo not in [row["id"] for row in admin_list.json()["items"]]


def test_student_can_list_own_todos(client, db):
    student = make_staff(db, role="student", department=None)
    todo_id = make_todo(db, student.id)
    headers = login(client, student)

    response = client.get(PREFIX, headers=headers)
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [todo_id]


def test_other_users_todo_is_forbidden(client, db):
    alice = make_staff(db)
    bob = make_staff(db)
    bob_todo = make_todo(db, bob.id)
    headers = login(client, alice)

    response = client.patch(f"{PREFIX}/{bob_todo}", headers=headers,
                            json={"status": "in_progress"})
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "FORBIDDEN"
    assert body["details"]["required_role"] == "self"
    status = db.execute(text("SELECT status FROM todo_item WHERE id = :id"),
                        {"id": bob_todo}).scalar_one()
    assert status == "pending"


def test_status_flow_sets_completed_time(client, db):
    employee = make_staff(db)
    todo_id = make_todo(db, employee.id)
    headers = login(client, employee)

    started = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                           json={"status": "in_progress"})
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"

    done = client.patch(f"{PREFIX}/{todo_id}", headers=headers, json={"status": "done"})
    assert done.status_code == 200
    assert done.json()["status"] == "done"
    completed_time = db.execute(
        text("SELECT completed_time FROM todo_item WHERE id = :id"), {"id": todo_id},
    ).scalar_one()
    assert completed_time is not None

    reopen = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                          json={"status": "in_progress"})
    assert reopen.status_code == 400
    assert reopen.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_cancelled_is_terminal(client, db):
    employee = make_staff(db)
    todo_id = make_todo(db, employee.id)
    headers = login(client, employee)

    cancelled = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                             json={"status": "cancelled"})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    restore = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                           json={"status": "pending"})
    assert restore.status_code == 400
    assert restore.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_pending_cannot_skip_to_done_and_same_status_is_noop(client, db):
    employee = make_staff(db)
    todo_id = make_todo(db, employee.id)
    headers = login(client, employee)

    skipped = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                           json={"status": "done"})
    assert skipped.status_code == 400

    noop = client.patch(f"{PREFIX}/{todo_id}", headers=headers,
                        json={"status": "pending"})
    assert noop.status_code == 200
    assert noop.json()["status"] == "pending"
    completed_time = db.execute(
        text("SELECT completed_time FROM todo_item WHERE id = :id"), {"id": todo_id},
    ).scalar_one()
    assert completed_time is None


def test_todo_filters(client, db):
    employee = make_staff(db)
    leave = make_todo(db, employee.id, todo_type="leave_approval", title="请假审批")
    make_todo(db, employee.id, todo_type="custom", title="普通待办", status="done")
    headers = login(client, employee)

    by_type = client.get(PREFIX, headers=headers, params={"todo_type": "leave_approval"})
    assert [item["id"] for item in by_type.json()["items"]] == [leave]

    by_status = client.get(PREFIX, headers=headers, params={"status": "done"})
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["title"] == "普通待办"


def test_todo_not_found(client, db):
    employee = make_staff(db)
    response = client.patch(f"{PREFIX}/9999", headers=login(client, employee),
                            json={"status": "in_progress"})
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_create_todo_helper_writes_pending_todo(db, db_engine, monkeypatch):
    monkeypatch.setattr("app.modules.todo.service.get_engine", lambda: db_engine)
    employee = make_staff(db)

    todo_id = service.create_todo(
        employee.id, "leave_approval", "  请假审批  ",
        description="学生 A 请假", related_type="leave_request", related_id=7,
    )

    row = db.execute(text("SELECT * FROM todo_item WHERE id = :id"),
                     {"id": todo_id}).mappings().one()
    assert row["assignee_id"] == employee.id
    assert row["todo_type"] == "leave_approval"
    assert row["title"] == "请假审批"
    assert row["status"] == "pending"
    assert row["priority"] == "medium"
    assert row["related_type"] == "leave_request"
    assert row["related_id"] == 7
    assert row["completed_time"] is None

    with pytest.raises(AppError) as error:
        service.create_todo(employee.id, "not_a_type", "标题")
    assert error.value.http_status == 400
