from sqlalchemy import text

from tests.lead.conftest import login, make_follow_up, make_lead, make_profile, make_staff

PREFIX = "/api/v1/leads"


def test_create_defaults_owner_and_returns_detail(client, db):
    employee = make_staff(db)
    headers = login(client, employee)

    response = client.post(PREFIX, headers=headers, json={
        "customer_name": "张三",
        "contact_info": "13800000001",
        "source_channel": "官网",
        "intended_country": "新加坡",
    })

    assert response.status_code == 201
    body = response.json()
    assert body["owner_employee_id"] == employee.id
    assert body["status"] == "new"
    assert body["customer_name"] == "张三"
    assert body["create_time"].endswith("+08:00")

    detail = client.get(f"{PREFIX}/{body['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["follow_ups"] == []
    assert "background_info" not in detail.json()


def test_duplicate_contact_conflicts(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    existing_id = make_lead(db, employee.id, contact_info="138 0000-1111")

    response = client.post(PREFIX, headers=headers,
                                json={"customer_name": "李四", "contact_info": "13800001111"})

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "DUPLICATE_LEAD"
    assert body["details"]["existing_lead_id"] == existing_id


def test_employee_scope_list_and_detail(client, db):
    alice = make_staff(db)
    bob = make_staff(db)
    alice_headers = login(client, alice)
    bob_headers = login(client, bob)
    alice_lead = make_lead(db, alice.id, customer_name="Alice")
    bob_lead = make_lead(db, bob.id, customer_name="Bob")

    listing = client.get(PREFIX, headers=alice_headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert [item["id"] for item in listing.json()["items"]] == [alice_lead]

    hidden = client.get(f"{PREFIX}/{bob_lead}", headers=alice_headers)
    assert hidden.status_code == 404 and hidden.json()["code"] == "LEAD_NOT_FOUND"
    patched = client.patch(f"{PREFIX}/{bob_lead}", headers=alice_headers,
                                json={"remark": "越权"})
    assert patched.status_code == 404
    assert client.get(f"{PREFIX}/{alice_lead}", headers=bob_headers).status_code == 404


def test_list_leads_status_first_and_sort(client, db):
    staff = make_staff(db)
    headers = login(client, staff)
    make_lead(db, staff.id, customer_name="已签约", status="signed",
              create_time="2026-01-01 00:00:00")
    make_lead(db, staff.id, customer_name="新线索旧", status="new",
              create_time="2026-01-02 00:00:00")
    make_lead(db, staff.id, customer_name="新线索新", status="new",
              create_time="2026-01-03 00:00:00")

    # 默认：新线索在前，同状态内按创建时间倒序
    default = client.get(PREFIX, headers=headers).json()["items"]
    assert [item["customer_name"] for item in default] == ["新线索新", "新线索旧", "已签约"]

    by_status = client.get(PREFIX, headers=headers, params={"sort": "status"}).json()["items"]
    assert [item["status"] for item in by_status] == ["new", "new", "signed"]

    by_time = client.get(PREFIX, headers=headers,
                         params={"sort": "create_time"}).json()["items"]
    assert [item["customer_name"] for item in by_time] == ["已签约", "新线索旧", "新线索新"]

    bad = client.get(PREFIX, headers=headers, params={"sort": "customer_name"})
    assert bad.status_code == 400 and bad.json()["code"] == "INVALID_SORT"


def test_manager_scope_is_department(client, db):
    manager = make_staff(db, role="manager", department="教务")
    colleague = make_staff(db, department="教务")
    outsider = make_staff(db, department="市场")
    headers = login(client, manager)
    colleague_lead = make_lead(db, colleague.id)
    own_lead = make_lead(db, manager.id)
    outsider_lead = make_lead(db, outsider.id)

    listing = client.get(PREFIX, headers=headers)
    assert listing.json()["total"] == 2
    assert {item["id"] for item in listing.json()["items"]} == {colleague_lead, own_lead}

    assert client.get(f"{PREFIX}/{colleague_lead}", headers=headers).status_code == 200
    assert client.get(f"{PREFIX}/{outsider_lead}", headers=headers).status_code == 404


def test_admin_sees_all_leads(client, db):
    admin = make_staff(db, role="admin", department=None)
    alice = make_staff(db, department="教务")
    carol = make_staff(db, department="市场")
    headers = login(client, admin)
    first = make_lead(db, alice.id)
    second = make_lead(db, carol.id)

    listing = client.get(PREFIX, headers=headers)
    assert listing.json()["total"] == 2
    assert {item["id"] for item in listing.json()["items"]} == {first, second}
    assert client.get(f"{PREFIX}/{second}", headers=headers).status_code == 200


def test_status_cannot_be_patched_directly(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="new")

    for status in ("qualified", "contacting", "signed"):
        response = client.patch(f"{PREFIX}/{lead_id}", headers=headers, json={"status": status})
        assert response.status_code == 409
        assert response.json()["code"] == "STATUS_MANAGED_BY_WORKFLOW"
    assert client.get(f"{PREFIX}/{lead_id}", headers=headers).json()["status"] == "new"

    lost = client.patch(f"{PREFIX}/{lead_id}", headers=headers,
                             json={"status": "lost", "lost_reason": "预算不足"})
    assert lost.status_code == 200 and lost.json()["status"] == "lost"
    terminal = client.patch(f"{PREFIX}/{lead_id}", headers=headers, json={"remark": "改备注"})
    assert terminal.status_code == 400
    assert terminal.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_lost_requires_reason_and_is_terminal(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="contacting")

    missing = client.patch(f"{PREFIX}/{lead_id}", headers=headers, json={"status": "lost"})
    assert missing.status_code == 400 and missing.json()["code"] == "INVALID_REQUEST"
    blank = client.patch(f"{PREFIX}/{lead_id}", headers=headers,
                              json={"status": "lost", "lost_reason": "  "})
    assert blank.status_code == 400

    lost = client.patch(f"{PREFIX}/{lead_id}", headers=headers,
                             json={"status": "lost", "lost_reason": "预算不足"})
    assert lost.status_code == 200
    assert lost.json()["status"] == "lost"
    assert lost.json()["lost_reason"] == "预算不足"

    reopen = client.patch(f"{PREFIX}/{lead_id}", headers=headers,
                               json={"status": "contacting"})
    assert reopen.status_code == 400
    assert reopen.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_follow_up_keeps_status_for_new_and_qualified(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="new")

    response = client.post(f"{PREFIX}/{lead_id}/follow-ups", headers=headers,
                                json={"follow_type": "phone", "content": " 已电话沟通 "})

    assert response.status_code == 201
    assert response.json()["content"] == "已电话沟通"
    assert response.json()["employee_id"] == employee.id
    assert response.json()["create_time"].endswith("+08:00")

    detail = client.get(f"{PREFIX}/{lead_id}", headers=headers).json()
    assert detail["status"] == "new"
    assert detail["last_contact_time"].endswith("+08:00")
    assert len(detail["follow_ups"]) == 1

    db.execute(text("UPDATE crm_lead SET status = 'qualified' WHERE id = :id"), {"id": lead_id})
    db.commit()
    assert client.post(f"{PREFIX}/{lead_id}/follow-ups", headers=headers,
                            json={"content": "研判后再沟通"}).status_code == 201
    assert client.get(f"{PREFIX}/{lead_id}", headers=headers).json()["status"] == "qualified"


def test_start_communication_requires_qualified(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    new_id = make_lead(db, employee.id, status="new")

    early = client.post(f"{PREFIX}/{new_id}/start-communication", headers=headers)
    assert early.status_code == 400
    assert early.json()["code"] == "INVALID_STATUS_TRANSITION"

    lead_id = make_lead(db, employee.id, status="qualified")
    started = client.post(f"{PREFIX}/{lead_id}/start-communication", headers=headers)
    assert started.status_code == 200
    assert started.json()["status"] == "contacting"

    repeated = client.post(f"{PREFIX}/{lead_id}/start-communication", headers=headers)
    assert repeated.status_code == 400
    assert repeated.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_follow_up_permissions(client, db):
    alice = make_staff(db, department="教务")
    bob = make_staff(db, department="教务")
    same_dept_manager = make_staff(db, role="manager", department="教务")
    other_manager = make_staff(db, role="manager", department="市场")
    admin = make_staff(db, role="admin", department=None)
    lead_id = make_lead(db, alice.id)

    denied = client.post(f"{PREFIX}/{lead_id}/follow-ups", headers=login(client, bob),
                              json={"content": "同事代写"})
    assert denied.status_code == 403 and denied.json()["code"] == "FORBIDDEN"

    assert client.post(f"{PREFIX}/{lead_id}/follow-ups",
                            headers=login(client, other_manager),
                            json={"content": "跨部门"}).status_code == 403
    assert client.post(f"{PREFIX}/{lead_id}/follow-ups",
                            headers=login(client, same_dept_manager),
                            json={"content": "本部门经理跟进"}).status_code == 201
    assert client.post(f"{PREFIX}/{lead_id}/follow-ups",
                            headers=login(client, admin),
                            json={"content": "管理员跟进"}).status_code == 201


def test_follow_up_content_must_not_be_blank(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id)

    response = client.post(f"{PREFIX}/{lead_id}/follow-ups", headers=headers,
                                json={"content": "   "})
    assert response.status_code == 400 and response.json()["code"] == "INVALID_REQUEST"


def test_owner_assignment_rules(client, db):
    manager = make_staff(db, role="manager", department="教务")
    alice = make_staff(db, department="教务")
    colleague = make_staff(db, department="教务")
    outsider = make_staff(db, department="市场")
    disabled = make_staff(db, department="教务", status="disabled")
    student = make_staff(db, role="student", department=None)
    admin = make_staff(db, role="admin", department=None)
    lead_id = make_lead(db, alice.id)
    alice_headers = login(client, alice)

    assert client.patch(f"{PREFIX}/{lead_id}", headers=alice_headers,
                             json={"owner_employee_id": colleague.id}).status_code == 403
    assert client.post(PREFIX, headers=alice_headers,
                            json={"customer_name": "转派", "owner_employee_id": colleague.id}
                            ).status_code == 403

    manager_headers = login(client, manager)
    assert client.patch(f"{PREFIX}/{lead_id}", headers=manager_headers,
                             json={"owner_employee_id": outsider.id}).status_code == 403
    assert client.patch(f"{PREFIX}/{lead_id}", headers=manager_headers,
                             json={"owner_employee_id": disabled.id}).status_code == 400
    assert client.patch(f"{PREFIX}/{lead_id}", headers=manager_headers,
                             json={"owner_employee_id": student.id}).status_code == 400
    assert client.post(PREFIX, headers=manager_headers,
                            json={"customer_name": "跨部门派单",
                                  "owner_employee_id": outsider.id}).status_code == 403

    assigned = client.patch(f"{PREFIX}/{lead_id}", headers=manager_headers,
                                 json={"owner_employee_id": colleague.id})
    assert assigned.status_code == 200 and assigned.json()["owner_employee_id"] == colleague.id

    created = client.post(PREFIX, headers=manager_headers,
                               json={"customer_name": "经理派单", "owner_employee_id": alice.id})
    assert created.status_code == 201 and created.json()["owner_employee_id"] == alice.id

    admin_headers = login(client, admin)
    moved = client.patch(f"{PREFIX}/{lead_id}", headers=admin_headers,
                              json={"owner_employee_id": outsider.id})
    assert moved.status_code == 200 and moved.json()["owner_employee_id"] == outsider.id


def test_detail_returns_latest_20_follow_ups_and_profile_summary(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    profile_id = make_profile(db, match_result="matched", matched_product="新加坡留学",
                              match_score=87.5, match_reason="学历与预算匹配",
                              background_info='{"hidden": "全文"}')
    lead_id = make_lead(db, employee.id, customer_profile_id=profile_id,
                        background_info=None)
    for index in range(25):
        make_follow_up(db, lead_id, employee.id, content=f"第 {index} 次")

    detail = client.get(f"{PREFIX}/{lead_id}", headers=headers).json()

    assert len(detail["follow_ups"]) == 20
    ids = [item["id"] for item in detail["follow_ups"]]
    assert ids == sorted(ids, reverse=True)
    assert detail["profile_summary"] == {
        "match_result": "matched",
        "matched_product": "新加坡留学",
        "match_score": 87.5,
        "match_reason": "学历与预算匹配",
    }
    assert "background_info" not in detail["profile_summary"]


def test_list_filters_and_pagination(client, db):
    admin = make_staff(db, role="admin", department=None)
    alice = make_staff(db, department="教务")
    bob = make_staff(db, department="市场")
    headers = login(client, admin)
    first = make_lead(db, alice.id, customer_name="张三", status="new", source_channel="官网")
    second = make_lead(db, alice.id, customer_name="李四", status="contacting",
                       source_channel="转介绍")
    third = make_lead(db, bob.id, customer_name="王五", status="contacting",
                      source_channel="官网")

    by_status = client.get(PREFIX, headers=headers, params={"status": "contacting"}).json()
    assert by_status["total"] == 2
    assert {item["id"] for item in by_status["items"]} == {second, third}

    by_owner = client.get(PREFIX, headers=headers, params={"owner_id": alice.id}).json()
    assert by_owner["total"] == 2 and {item["id"] for item in by_owner["items"]} == {first, second}

    by_keyword = client.get(PREFIX, headers=headers, params={"keyword": "张"}).json()
    assert by_keyword["total"] == 1 and by_keyword["items"][0]["id"] == first

    by_channel = client.get(PREFIX, headers=headers, params={"source_channel": "官网"}).json()
    assert by_channel["total"] == 2 and {item["id"] for item in by_channel["items"]} == {first, third}

    page = client.get(PREFIX, headers=headers,
                           params={"page": 2, "page_size": 2}).json()
    assert page["page"] == 2 and page["page_size"] == 2
    assert page["total"] == 3 and len(page["items"]) == 1

    too_large = client.get(PREFIX, headers=headers, params={"page_size": 201})
    assert too_large.status_code == 400 and too_large.json()["code"] == "INVALID_REQUEST"


def test_list_statuses_filter(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    new_id = make_lead(db, employee.id, status="new")
    qualified_id = make_lead(db, employee.id, status="qualified")
    contacting_id = make_lead(db, employee.id, status="contacting")

    page = client.get(PREFIX, headers=headers,
                      params={"statuses": "qualified,contacting"}).json()
    assert page["total"] == 2
    assert {item["id"] for item in page["items"]} == {qualified_id, contacting_id}
    assert new_id not in {item["id"] for item in page["items"]}

    invalid = client.get(PREFIX, headers=headers, params={"statuses": "qualified,nope"})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_REQUEST"


def test_student_and_anonymous_are_forbidden(client, db):
    student = make_staff(db, role="student", department=None)
    assert client.get(PREFIX, headers=login(client, student)).status_code == 403
    assert client.get(PREFIX).status_code == 401


def test_unknown_lead_returns_404(client, db):
    employee = make_staff(db)
    headers = login(client, employee)

    missing = client.get(f"{PREFIX}/999999", headers=headers)
    assert missing.status_code == 404 and missing.json()["code"] == "LEAD_NOT_FOUND"
    assert client.patch(f"{PREFIX}/999999", headers=headers,
                             json={"remark": "x"}).status_code == 404
    assert client.post(f"{PREFIX}/999999/follow-ups", headers=headers,
                            json={"content": "x"}).status_code == 404


def test_chat_session_round_trip(client, db):
    headers = login(client, make_staff(db))
    created = client.post(PREFIX, headers=headers, json={
        "customer_name": "会话线索", "chat_session_id": "test-session-1",
    })
    assert created.status_code == 201
    detail = client.get(f"{PREFIX}/{created.json()['id']}", headers=headers)
    assert detail.json()["chat_session_id"] == "test-session-1"


def test_patch_rejects_null_and_preserves_terminal_reason(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="lost", lost_reason="预算不足")
    url = f"{PREFIX}/{lead_id}"
    for patch in ({"status": None}, {"owner_employee_id": None}, {"lost_reason": ""}):
        assert client.patch(url, headers=headers, json=patch).status_code == 400
    assert client.get(url, headers=headers).json()["lost_reason"] == "预算不足"
