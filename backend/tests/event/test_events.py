import threading
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.event import service as event_service
from app.modules.event.schemas import RegistrationCreateRequest
from tests.event.conftest import make_event
from tests.factories import TestAccount, make_user

EVENTS = "/api/v1/events"
REGISTRATIONS = "/api/v1/registrations"
ADMIN_EVENTS = "/api/v1/admin/events"
MY_REGISTRATIONS = "/api/v1/students/me/event-registrations"


def login(client, account: TestAccount) -> dict:
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def event_payload(**overrides) -> dict:
    start = (datetime.now() + timedelta(days=5)).replace(microsecond=0)
    body = {"event_name": "默认活动", "event_type": "offline",
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(hours=2)).isoformat(),
            "max_participants": 10, "location": "线上直播"}
    body.update(overrides)
    return body


def create_event(client, headers: dict, **overrides) -> dict:
    response = client.post(ADMIN_EVENTS, headers=headers, json=event_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def register(client, event_id: int, *, headers=None, **body):
    return client.post(f"{EVENTS}/{event_id}/registrations", headers=headers, json=body)


def event_row(db, event_id: int) -> dict:
    row = db.execute(text("SELECT * FROM event_lecture WHERE id = :id"), {"id": event_id})
    return dict(row.mappings().one())


def leads(db) -> list[dict]:
    rows = db.execute(text("SELECT * FROM crm_lead ORDER BY id")).mappings().all()
    return [dict(row) for row in rows]


def registration_rows(db) -> list[dict]:
    rows = db.execute(text("SELECT * FROM event_registration ORDER BY id")).mappings().all()
    return [dict(row) for row in rows]


def test_event_create_list_and_filters(client, db, admin, employee):
    headers = login(client, admin)
    first = create_event(client, headers, event_name="开放日")
    create_event(client, headers, event_name="线上讲座", event_type="online")
    third = create_event(client, headers, event_name="已取消")
    cancelled = client.patch(f"{ADMIN_EVENTS}/{third['id']}", headers=headers,
                             json=event_payload(event_name="已取消", status="cancelled"))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"

    listing = client.get(EVENTS)
    assert listing.status_code == 200
    assert listing.json()["total"] == 3

    upcoming = client.get(EVENTS, params={"status": "upcoming"}).json()
    assert upcoming["total"] == 2
    online = client.get(EVENTS, params={"event_type": "online"}).json()
    assert online["total"] == 1
    page = client.get(EVENTS, params={"page": 2, "page_size": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 1

    detail = client.get(f"{EVENTS}/{first['id']}")
    assert detail.status_code == 200
    assert detail.json()["current_participants"] == 0
    assert detail.json()["start_time"].endswith("+08:00")

    employee_headers = login(client, employee)
    assert client.post(ADMIN_EVENTS, headers=employee_headers,
                       json=event_payload()).status_code == 403
    assert client.patch(f"{ADMIN_EVENTS}/{first['id']}", headers=employee_headers,
                        json=event_payload()).status_code == 403


def test_event_validation(client, db, admin):
    headers = login(client, admin)
    start = (datetime.now() + timedelta(days=2)).replace(microsecond=0)

    bad_end = client.post(ADMIN_EVENTS, headers=headers, json=event_payload(
        start_time=start.isoformat(),
        end_time=(start - timedelta(hours=1)).isoformat()))
    assert bad_end.status_code == 400

    zero_seats = client.post(ADMIN_EVENTS, headers=headers,
                             json=event_payload(max_participants=0))
    assert zero_seats.status_code == 400

    past = (datetime.now() - timedelta(days=1)).replace(microsecond=0)
    past_upcoming = client.post(ADMIN_EVENTS, headers=headers, json=event_payload(
        start_time=past.isoformat(), end_time=(past + timedelta(hours=2)).isoformat()))
    assert past_upcoming.status_code == 400

    assert client.get(f"{EVENTS}/999999").status_code == 404


def test_event_status_transitions(client, db, admin):
    headers = login(client, admin)
    event = create_event(client, headers, event_name="流转")
    event_id = event["id"]

    ongoing = client.patch(f"{ADMIN_EVENTS}/{event_id}", headers=headers,
                           json=event_payload(event_name="流转", status="ongoing"))
    assert ongoing.status_code == 200
    ended = client.patch(f"{ADMIN_EVENTS}/{event_id}", headers=headers,
                         json=event_payload(event_name="流转", status="ended"))
    assert ended.status_code == 200
    assert client.patch(f"{ADMIN_EVENTS}/{event_id}", headers=headers,
                        json=event_payload(event_name="已结束", status="ended")).status_code == 400

    skip = create_event(client, headers, event_name="跳级")
    jumped = client.patch(f"{ADMIN_EVENTS}/{skip['id']}", headers=headers,
                          json=event_payload(event_name="跳级", status="ended"))
    assert jumped.status_code == 400
    assert jumped.json()["code"] == "INVALID_STATUS_TRANSITION"

    closed = create_event(client, headers, event_name="取消")
    assert client.patch(f"{ADMIN_EVENTS}/{closed['id']}", headers=headers,
                        json=event_payload(event_name="取消", status="cancelled")
                        ).status_code == 200
    reopened = client.patch(f"{ADMIN_EVENTS}/{closed['id']}", headers=headers,
                            json=event_payload(event_name="取消", status="upcoming"))
    assert reopened.status_code == 400

    assert client.patch(f"{ADMIN_EVENTS}/999999", headers=headers,
                        json=event_payload()).status_code == 404


def test_patch_event_allows_partial_update(client, db, admin):
    headers = login(client, admin)
    created = create_event(client, headers, event_name="partial-event")

    updated = client.patch(f"{ADMIN_EVENTS}/{created['id']}", headers=headers,
                           json={"status": "cancelled"})

    assert updated.status_code == 200
    assert updated.json()["event_name"] == "partial-event"
    assert updated.json()["start_time"] == created["start_time"]
    assert updated.json()["status"] == "cancelled"


def test_anonymous_registration_creates_lead(client, db, admin, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=3,
                          name="留学开放日")

    response = register(client, event_id, customer_name="张三",
                        contact_info="138 0000-1111")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "registered"
    assert "user_id" not in body
    assert body["create_time"].endswith("+08:00")

    assert event_row(db, event_id)["current_participants"] == 1
    rows = registration_rows(db)
    assert len(rows) == 1
    assert rows[0]["contact_hash"] is not None and len(rows[0]["contact_hash"]) == 64

    lead_rows = leads(db)
    assert len(lead_rows) == 1
    lead = lead_rows[0]
    assert lead["customer_name"] == "张三"
    assert lead["contact_info"] == "138 0000-1111"
    assert lead["contact_normalized"] == "13800001111"
    assert lead["source_channel"] == "event"
    assert lead["status"] == "new"
    assert lead["owner_employee_id"] is None
    assert lead["remark"].startswith("报名活动：留学开放日（")

    duplicate = register(client, event_id, customer_name="张三",
                         contact_info="138-0000-1111")
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "ALREADY_REGISTERED"
    assert event_row(db, event_id)["current_participants"] == 1
    assert len(registration_rows(db)) == 1
    assert len(leads(db)) == 1


def test_student_registration_uses_account_and_skips_lead(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=5)
    student = make_user(db, role="student", contact_info="13700000001")
    db.execute(text("""
        INSERT INTO crm_lead (customer_name, contact_info, source_channel, status,
                              owner_employee_id, create_time)
        VALUES ('既有线索', '13700000001', 'manual', 'new', :owner, CURRENT_TIMESTAMP)
    """), {"owner": employee.id})
    db.commit()

    response = register(client, event_id, customer_name="请求体姓名",
                        contact_info="13911112222", headers=login(client, student))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user_id"] == student.id
    assert body["customer_name"] == student.username
    assert body["contact_info"] == "13700000001"
    assert event_row(db, event_id)["current_participants"] == 1

    # 学生报名不新增线索，也不刷新既有线索的联系时间。
    lead_rows = leads(db)
    assert len(lead_rows) == 1
    assert lead_rows[0]["customer_name"] == "既有线索"
    assert lead_rows[0]["last_contact_time"] is None

    duplicate = register(client, event_id, headers=login(client, student))
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "ALREADY_REGISTERED"


def test_student_without_contact_cannot_register(client, db, student, employee):
    event_id = make_event(db, organizer_id=employee.id)
    response = register(client, event_id, customer_name="学生",
                        contact_info="13700000001", headers=login(client, student))
    assert response.status_code == 400
    assert response.json()["code"] == "CONTACT_REQUIRED"
    assert "联系方式" in response.json()["message"]
    assert event_row(db, event_id)["current_participants"] == 0
    assert registration_rows(db) == [] and leads(db) == []


def test_student_can_fill_contact_then_register(client, db, student, employee):
    event_id = make_event(db, organizer_id=employee.id)
    headers = login(client, student)

    missing = register(client, event_id, headers=headers)
    assert missing.status_code == 400
    assert missing.json()["code"] == "CONTACT_REQUIRED"

    updated = client.patch(
        "/api/v1/auth/me/contact",
        headers=headers,
        json={"contact_info": "139 1234-5678"},
    )
    assert updated.status_code == 200
    assert updated.json()["contact_info"] == "13912345678"

    registered = register(client, event_id, headers=headers)
    assert registered.status_code == 201, registered.text
    assert registered.json()["contact_info"] == "13912345678"
    assert event_row(db, event_id)["current_participants"] == 1


def test_logged_in_employee_registration_keeps_lead(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id)
    response = register(client, event_id, customer_name="员工代报",
                        contact_info="13500000001", headers=login(client, employee))
    assert response.status_code == 201
    assert response.json()["customer_name"] == "员工代报"
    assert event_row(db, event_id)["current_participants"] == 1
    lead_rows = leads(db)
    assert len(lead_rows) == 1 and lead_rows[0]["source_channel"] == "event"


def test_student_reregisters_after_cancel_reuses_record(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=1)
    student = make_user(db, role="student", contact_info="13600000001")
    headers = login(client, student)
    first = register(client, event_id, headers=headers)
    assert first.status_code == 201, first.text
    registration_id = first.json()["id"]

    cancelled = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=headers,
                             json={"status": "cancelled"})
    assert cancelled.status_code == 200
    assert event_row(db, event_id)["current_participants"] == 0

    again = register(client, event_id, headers=headers)
    assert again.status_code == 201, again.text
    assert again.json()["id"] == registration_id
    assert again.json()["status"] == "registered"
    assert event_row(db, event_id)["current_participants"] == 1
    assert len(registration_rows(db)) == 1
    assert leads(db) == []


def test_attended_registration_still_blocks_reregister(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=5)
    student = make_user(db, role="student", contact_info="13600000002")
    headers = login(client, student)
    registration_id = register(client, event_id, headers=headers).json()["id"]
    client.patch(f"{REGISTRATIONS}/{registration_id}", headers=login(client, employee),
                 json={"status": "attended"})

    again = register(client, event_id, headers=headers)
    assert again.status_code == 409 and again.json()["code"] == "ALREADY_REGISTERED"
    assert len(registration_rows(db)) == 1


def test_my_event_registrations(client, db, employee):
    first_event = make_event(db, organizer_id=employee.id, name="活动一")
    second_event = make_event(db, organizer_id=employee.id, name="活动二")
    student = make_user(db, role="student", contact_info="13700000002")
    other = make_user(db, role="student", contact_info="13700000003")
    headers = login(client, student)
    first = register(client, first_event, headers=headers).json()
    second = register(client, second_event, headers=headers).json()
    register(client, second_event, headers=login(client, other))

    mine = client.get(MY_REGISTRATIONS, headers=headers)
    assert mine.status_code == 200
    items = mine.json()
    assert [item["id"] for item in items] == [second["id"], first["id"]]
    assert {item["event_id"] for item in items} == {first_event, second_event}

    assert client.get(MY_REGISTRATIONS, headers=login(client, employee)).status_code == 403
    assert client.get(MY_REGISTRATIONS).status_code == 401


def test_closed_event_rejects_registration(client, db, employee):
    for status in ("ended", "cancelled"):
        event_id = make_event(db, organizer_id=employee.id, status=status)
        response = register(client, event_id, customer_name="迟到",
                            contact_info=f"1350000000{status[0]}")
        assert response.status_code == 409
        assert response.json()["code"] == "EVENT_CLOSED"
        assert event_row(db, event_id)["current_participants"] == 0
    assert registration_rows(db) == []


def test_event_full(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=1)
    assert register(client, event_id, customer_name="先到",
                    contact_info="13400000001").status_code == 201
    full = register(client, event_id, customer_name="后到", contact_info="13400000002")
    assert full.status_code == 409
    assert full.json()["code"] == "EVENT_FULL"
    assert event_row(db, event_id)["current_participants"] == 1
    assert len(registration_rows(db)) == 1
    assert len(leads(db)) == 1


def test_concurrent_last_seat(db_engine, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=1)
    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker(contact: str) -> None:
        barrier.wait()
        with Session(db_engine) as session:
            try:
                event_service.register_for_event(session, event_id, RegistrationCreateRequest(
                    customer_name="并发", contact_info=contact))
                results.append("ok")
            except AppError as exc:
                results.append(exc.code)
                session.rollback()
            except Exception as exc:  # noqa: BLE001 - 线程内异常转为断言信息
                results.append(type(exc).__name__)
                session.rollback()

    threads = [threading.Thread(target=worker, args=(contact,))
               for contact in ("13300000001", "13300000002")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["EVENT_FULL", "ok"]
    assert event_row(db, event_id)["current_participants"] == 1
    assert len(registration_rows(db)) == 1
    assert len(leads(db)) == 1


def test_registration_list_and_permissions(client, db, admin, employee, student):
    event_id = make_event(db, organizer_id=employee.id)
    register(client, event_id, customer_name="名单客户", contact_info="13200000001")

    staff_list = client.get(f"{EVENTS}/{event_id}/registrations",
                            headers=login(client, employee))
    assert staff_list.status_code == 200
    assert staff_list.json()["total"] == 1
    assert staff_list.json()["items"][0]["contact_info"] == "13200000001"

    assert client.get(f"{EVENTS}/{event_id}/registrations",
                      headers=login(client, student)).status_code == 403
    assert client.get(f"{EVENTS}/{event_id}/registrations").status_code == 401
    assert client.get(f"{EVENTS}/999999/registrations",
                      headers=login(client, employee)).status_code == 404


def test_cancel_restore_and_permissions(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=5)
    student = make_user(db, role="student", contact_info="13100000001")
    registration = register(client, event_id, customer_name="学生",
                            contact_info="13100000001", user_id=student.id, headers=login(client, student))
    assert registration.status_code == 201
    registration_id = registration.json()["id"]

    other = make_user(db, role="student")
    denied = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=login(client, other),
                          json={"status": "cancelled"})
    assert denied.status_code == 403

    cancelled = client.patch(f"{REGISTRATIONS}/{registration_id}",
                             headers=login(client, student), json={"status": "cancelled"})
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert event_row(db, event_id)["current_participants"] == 0

    staff_headers = login(client, employee)
    restored = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                            json={"status": "registered"})
    assert restored.status_code == 200
    assert event_row(db, event_id)["current_participants"] == 1

    again = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                         json={"status": "cancelled"})
    assert again.status_code == 200
    assert event_row(db, event_id)["current_participants"] == 0
    repeat = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                          json={"status": "cancelled"})
    assert repeat.status_code == 200
    assert event_row(db, event_id)["current_participants"] == 0

    invalid = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                           json={"status": "attended"})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_STATUS_TRANSITION"

    client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                 json={"status": "registered"})
    attended = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                            json={"status": "attended"})
    assert attended.status_code == 200
    terminal = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=staff_headers,
                            json={"status": "cancelled"})
    assert terminal.status_code == 400

    assert client.patch(f"{REGISTRATIONS}/999999", headers=staff_headers,
                        json={"status": "cancelled"}).status_code == 404


def test_existing_lead_is_updated_not_duplicated(client, db, employee):
    db.execute(text("""
        INSERT INTO crm_lead (customer_name, contact_info, source_channel, status,
                              owner_employee_id, create_time)
        VALUES ('老客户', '139-0000-1111', 'manual', 'new', :owner, CURRENT_TIMESTAMP)
    """), {"owner": employee.id})
    db.commit()
    event_id = make_event(db, organizer_id=employee.id)

    response = register(client, event_id, customer_name="新名字",
                        contact_info="13900001111")
    assert response.status_code == 201

    lead_rows = leads(db)
    assert len(lead_rows) == 1
    assert lead_rows[0]["customer_name"] == "老客户"
    assert lead_rows[0]["owner_employee_id"] == employee.id
    assert lead_rows[0]["last_contact_time"] is not None


def test_registration_validation(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id)

    assert register(client, event_id, customer_name="缺联系方式").status_code == 400
    blank_contact = register(client, event_id, customer_name="空联系方式",
                             contact_info="   ")
    assert blank_contact.status_code == 400
    assert blank_contact.json()["code"] == "INVALID_REQUEST"
    blank_name = register(client, event_id, customer_name="  ", contact_info="13000000001")
    assert blank_name.status_code == 400

    missing = register(client, 999999, customer_name="无活动", contact_info="13000000002")
    assert missing.status_code == 404
    assert missing.json()["code"] == "EVENT_NOT_FOUND"


def test_registration_requires_verified_identity(client, db, student, employee):
    event_id = make_event(db, organizer_id=employee.id)
    body = {"customer_name": "本人", "contact_info": "13000000011", "user_id": student.id}
    assert register(client, event_id, **body).status_code == 401
    assert register(client, event_id, headers=login(client, employee), **body).status_code == 403
    assert event_row(db, event_id)["current_participants"] == 0
    assert registration_rows(db) == [] and leads(db) == []


def test_full_event_prevents_restoring_cancelled_seat(client, db, employee):
    event_id = make_event(db, organizer_id=employee.id, max_participants=1)
    first = register(client, event_id, customer_name="先报名", contact_info="13000000011").json()
    path = f"{REGISTRATIONS}/{first['id']}"
    headers = login(client, employee)
    assert client.patch(path, headers=headers, json={"status": "cancelled"}).status_code == 200
    assert register(client, event_id, customer_name="后报名", contact_info="13000000022").status_code == 201
    restore = client.patch(path, headers=headers, json={"status": "registered"})
    assert restore.status_code == 409 and restore.json()["code"] == "EVENT_FULL"
    assert event_row(db, event_id)["current_participants"] == 1
    assert registration_rows(db)[0]["status"] == "cancelled"
