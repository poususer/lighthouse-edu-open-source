from datetime import timedelta

from sqlalchemy import text

from tests.report.conftest import (
    TODAY,
    expire_report,
    login,
    make_department,
    make_report,
    make_staff,
)

PREFIX = "/api/v1/daily-reports"


def submit_report(client, headers, *, content="今日工作", **fields) -> int:
    report_id = client.post(
        PREFIX, headers=headers, json={"raw_content": "今日工作"},
    ).json()["id"]
    response = client.patch(
        f"{PREFIX}/{report_id}",
        headers=headers,
        json={"content": content, "status": "submitted", **fields},
    )
    assert response.status_code == 200
    return report_id


def test_repeat_create_same_day_keeps_one_row(client, db):
    employee = make_staff(db)
    headers = login(client, employee)

    first = client.post(PREFIX, headers=headers,
                        json={"report_date": TODAY.isoformat(), "raw_content": "第一次口述"})
    assert first.status_code == 201
    body = first.json()
    assert body["status"] == "draft"
    assert body["content"] == "第一次口述"
    assert body["employee_id"] == employee.id
    assert body["create_time"].endswith("+08:00")

    second = client.post(PREFIX, headers=headers, json={"raw_content": "第二次口述"})
    assert second.status_code == 200
    assert second.json()["id"] == body["id"]
    assert second.json()["raw_content"] == "第二次口述"

    listing = client.get(PREFIX, headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    count = db.execute(text(
        "SELECT COUNT(*) FROM employee_daily_report WHERE employee_id = :id"
    ), {"id": employee.id}).scalar_one()
    assert count == 1


def test_repeat_create_after_submission_conflicts(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    report_id = client.post(
        PREFIX, headers=headers, json={"raw_content": "今日工作"},
    ).json()["id"]

    submitted = client.patch(f"{PREFIX}/{report_id}", headers=headers,
                             json={"status": "submitted"})
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"

    repeated = client.post(PREFIX, headers=headers, json={"raw_content": "再补一句"})
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "REPORT_SUBMITTED"


def test_submit_requires_non_empty_content(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    report_id = client.post(PREFIX, headers=headers, json={"raw_content": "   "}).json()["id"]

    response = client.patch(f"{PREFIX}/{report_id}", headers=headers,
                            json={"status": "submitted"})
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_first_submission_creates_version_and_revision_window(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    report_id = submit_report(client, headers, content="整理后的今日工作")

    response = client.get(f"{PREFIX}/{report_id}", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["version_count"] == 1
    assert body["can_revise"] is True
    assert body["can_reopen"] is False
    assert body["first_submitted_time"].endswith("+08:00")
    assert body["revision_deadline"].endswith("+08:00")

    row = db.execute(text("""
        SELECT version_no, action, content
        FROM employee_daily_report_history
        WHERE report_id = :report_id
    """), {"report_id": report_id}).mappings().one()
    assert row["version_no"] == 1
    assert row["action"] == "submitted"
    assert row["content"] == "整理后的今日工作"


def test_revision_updates_latest_and_keeps_versions(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    report_id = submit_report(client, headers, content="第一版")

    response = client.patch(f"{PREFIX}/{report_id}", headers=headers, json={
        "content": "修订后的正文",
        "key_progress": ["完成A", "完成B"],
        "risks": ["风险A"],
        "next_plan": "继续跟进",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "submitted"
    assert body["version_count"] == 2
    assert body["can_revise"] is True
    assert body["content"] == "修订后的正文"

    history = client.get(f"{PREFIX}/{report_id}/history", headers=headers)
    assert history.status_code == 200
    items = history.json()["items"]
    assert [item["version_no"] for item in items] == [1, 2]
    assert [item["action"] for item in items] == ["submitted", "revised"]
    assert items[0]["content"] == "第一版"
    assert items[1]["key_progress"] == ["完成A", "完成B"]
    assert items[1]["actor_name"] == employee.username


def test_noop_revision_does_not_create_version_or_notification(client, db):
    employee = make_staff(db)
    manager = make_staff(db, role="manager")
    headers = login(client, employee)
    report_id = submit_report(client, headers, content="保持原样")

    response = client.patch(f"{PREFIX}/{report_id}", headers=headers, json={
        "content": "保持原样",
        "key_progress": [],
        "risks": [],
        "next_plan": "",
    })
    assert response.status_code == 200
    assert response.json()["version_count"] == 1
    history_count = db.execute(text("""
        SELECT COUNT(*) FROM employee_daily_report_history WHERE report_id = :report_id
    """), {"report_id": report_id}).scalar_one()
    assert history_count == 1
    notifications = db.execute(text("""
        SELECT COUNT(*) FROM notification_log
        WHERE user_id = :manager_id AND notification_type = 'report_revised'
    """), {"manager_id": manager.id}).scalar_one()
    assert notifications == 0


def test_revision_notifies_same_department_managers(client, db):
    employee = make_staff(db, department="教务")
    manager = make_staff(db, role="manager", department="教务")
    outsider = make_staff(db, role="manager", department="市场")
    headers = login(client, employee)
    report_id = submit_report(client, headers, content="第一版")

    response = client.patch(f"{PREFIX}/{report_id}", headers=headers,
                            json={"content": "第二版"})
    assert response.status_code == 200

    notifications = db.execute(text("""
        SELECT user_id, title, content, related_type, related_id
        FROM notification_log
        WHERE notification_type = 'report_revised'
        ORDER BY user_id
    """)).mappings().all()
    assert [row["user_id"] for row in notifications] == [manager.id]
    assert notifications[0]["title"] == "日报修改提醒"
    assert TODAY.isoformat() in notifications[0]["content"]
    assert notifications[0]["related_type"] == "daily_report"
    assert notifications[0]["related_id"] == report_id
    assert outsider.id != manager.id


def test_expired_revision_requires_manager_reopen(client, db):
    employee = make_staff(db, department="教务")
    manager = make_staff(db, role="manager", department="教务")
    employee_headers = login(client, employee)
    manager_headers = login(client, manager)
    report_id = submit_report(client, employee_headers, content="第一版")
    expire_report(db, report_id)

    expired = client.patch(f"{PREFIX}/{report_id}", headers=employee_headers,
                           json={"content": "超时修改"})
    assert expired.status_code == 409
    assert expired.json()["code"] == "REPORT_REVISION_EXPIRED"

    reopened = client.post(f"{PREFIX}/{report_id}/reopen", headers=manager_headers)
    assert reopened.status_code == 200
    assert reopened.json()["can_reopen"] is False
    assert reopened.json()["revision_deadline"].endswith("+08:00")

    employee_view = client.get(f"{PREFIX}/{report_id}", headers=employee_headers)
    assert employee_view.json()["can_revise"] is True

    revised = client.patch(f"{PREFIX}/{report_id}", headers=employee_headers,
                           json={"content": "退回后的修订"})
    assert revised.status_code == 200
    assert revised.json()["version_count"] == 2

    duplicate_reopen = client.post(
        f"{PREFIX}/{report_id}/reopen", headers=manager_headers,
    )
    assert duplicate_reopen.status_code == 409
    assert duplicate_reopen.json()["code"] == "REPORT_REVISION_ACTIVE"

    history = client.get(f"{PREFIX}/{report_id}/history", headers=employee_headers)
    items = history.json()["items"]
    assert [item["action"] for item in items] == [
        "submitted", "reopened", "revised",
    ]
    assert items[1]["version_no"] is None
    assert items[1]["actor_employee_id"] == manager.id
    assert items[1]["content"] is None


def test_manager_cannot_reopen_own_report_admin_can(client, db):
    manager = make_staff(db, role="manager")
    admin = make_staff(db, role="admin", department=None)
    manager_headers = login(client, manager)
    admin_headers = login(client, admin)
    report_id = submit_report(client, manager_headers, content="经理自己的日报")
    expire_report(db, report_id)

    denied = client.post(f"{PREFIX}/{report_id}/reopen", headers=manager_headers)
    assert denied.status_code == 403

    reopened = client.post(f"{PREFIX}/{report_id}/reopen", headers=admin_headers)
    assert reopened.status_code == 200


def test_history_uses_report_view_permissions(client, db):
    employee = make_staff(db, department="教务")
    colleague = make_staff(db, department="教务")
    manager = make_staff(db, role="manager", department="教务")
    outsider = make_staff(db, role="manager", department="市场")
    admin = make_staff(db, role="admin", department=None)
    headers = login(client, employee)
    report_id = submit_report(client, headers, content="第一版")
    client.patch(f"{PREFIX}/{report_id}", headers=headers, json={"content": "第二版"})

    for account in (employee, manager, admin):
        response = client.get(
            f"{PREFIX}/{report_id}/history", headers=login(client, account),
        )
        assert response.status_code == 200
        assert len(response.json()["items"]) == 2

    for account in (colleague, outsider):
        response = client.get(
            f"{PREFIX}/{report_id}/history", headers=login(client, account),
        )
        assert response.status_code == 403


def test_legacy_submitted_report_is_locked_until_reopened(client, db):
    employee = make_staff(db, department="教务")
    manager = make_staff(db, role="manager", department="教务")
    employee_headers = login(client, employee)
    manager_headers = login(client, manager)
    report_id = make_report(db, employee.id, status="submitted", content="存量原稿")

    locked = client.patch(f"{PREFIX}/{report_id}", headers=employee_headers,
                          json={"content": "直接修改"})
    assert locked.status_code == 409
    assert locked.json()["code"] == "REPORT_REVISION_EXPIRED"

    reopened = client.post(f"{PREFIX}/{report_id}/reopen", headers=manager_headers)
    assert reopened.status_code == 200

    history = client.get(f"{PREFIX}/{report_id}/history", headers=employee_headers)
    items = history.json()["items"]
    assert [item["action"] for item in items] == ["legacy", "reopened"]
    assert items[0]["version_no"] == 1
    assert items[0]["content"] == "存量原稿"

    revised = client.patch(f"{PREFIX}/{report_id}", headers=employee_headers,
                           json={"content": "存量修订"})
    assert revised.status_code == 200
    assert revised.json()["version_count"] == 2


def test_multiple_reopens_keep_all_versions_and_events(client, db):
    employee = make_staff(db, department="教务")
    manager = make_staff(db, role="manager", department="教务")
    employee_headers = login(client, employee)
    manager_headers = login(client, manager)
    report_id = submit_report(client, employee_headers, content="第一版")

    expire_report(db, report_id)
    assert client.post(
        f"{PREFIX}/{report_id}/reopen", headers=manager_headers,
    ).status_code == 200
    assert client.patch(
        f"{PREFIX}/{report_id}", headers=employee_headers,
        json={"content": "第二版"},
    ).status_code == 200

    expire_report(db, report_id)
    assert client.post(
        f"{PREFIX}/{report_id}/reopen", headers=manager_headers,
    ).status_code == 200
    revised = client.patch(
        f"{PREFIX}/{report_id}", headers=employee_headers,
        json={"content": "第三版"},
    )
    assert revised.status_code == 200
    assert revised.json()["version_count"] == 3

    history = client.get(
        f"{PREFIX}/{report_id}/history", headers=employee_headers,
    )
    assert history.status_code == 200
    items = history.json()["items"]
    assert [item["action"] for item in items] == [
        "submitted", "reopened", "revised", "reopened", "revised",
    ]
    assert [item["version_no"] for item in items] == [1, None, 2, None, 3]
    assert [item["content"] for item in items if item["version_no"]] == [
        "第一版", "第二版", "第三版",
    ]


def test_summary_uses_latest_revision(client, db):
    employee = make_staff(db)
    admin = make_staff(db, role="admin", department=None)
    headers = login(client, employee)
    report_id = submit_report(
        client, headers, content="第一版", key_progress=["旧进展"], risks=["旧风险"],
    )
    client.patch(f"{PREFIX}/{report_id}", headers=headers, json={
        "content": "最新版", "key_progress": ["新进展"], "risks": ["新风险"],
    })

    response = client.get(f"{PREFIX}/summary", headers=login(client, admin), params={
        "from": TODAY.isoformat(), "to": TODAY.isoformat(),
    })
    assert response.status_code == 200
    assert response.json()["highlights"] == ["新进展"]
    assert response.json()["risks"] == ["新风险"]


def test_report_date_window(client, db):
    employee = make_staff(db)
    headers = login(client, employee)

    future = client.post(PREFIX, headers=headers,
                         json={"report_date": (TODAY + timedelta(days=1)).isoformat(),
                               "raw_content": "明天"})
    assert future.status_code == 400
    assert future.json()["code"] == "INVALID_REPORT_DATE"

    too_old = client.post(PREFIX, headers=headers,
                          json={"report_date": (TODAY - timedelta(days=8)).isoformat(),
                                "raw_content": "上上周"})
    assert too_old.status_code == 400
    assert too_old.json()["code"] == "INVALID_REPORT_DATE"

    edge = client.post(PREFIX, headers=headers,
                       json={"report_date": (TODAY - timedelta(days=7)).isoformat(),
                             "raw_content": "第七天"})
    assert edge.status_code == 201


def test_employee_cannot_see_colleague_report(client, db):
    alice = make_staff(db)
    bob = make_staff(db)
    alice_report = make_report(db, alice.id)
    alice_headers = login(client, alice)
    bob_headers = login(client, bob)

    hidden = client.get(f"{PREFIX}/{alice_report}", headers=bob_headers)
    assert hidden.status_code == 403
    assert hidden.json()["code"] == "FORBIDDEN"

    listing = client.get(PREFIX, headers=bob_headers)
    assert listing.json()["total"] == 0


def test_manager_sees_department_but_not_other_departments(client, db):
    manager = make_staff(db, role="manager", department="教务")
    colleague = make_staff(db, department="教务")
    outsider = make_staff(db, department="市场")
    headers = login(client, manager)
    colleague_report = make_report(db, colleague.id)
    outsider_report = make_report(db, outsider.id)

    assert client.get(f"{PREFIX}/{colleague_report}", headers=headers).status_code == 200
    hidden = client.get(f"{PREFIX}/{outsider_report}", headers=headers)
    assert hidden.status_code == 403

    listing = client.get(PREFIX, headers=headers)
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == colleague_report


def test_admin_sees_all_reports(client, db):
    admin = make_staff(db, role="admin", department=None)
    alice = make_staff(db, department="教务")
    carol = make_staff(db, department="市场")
    headers = login(client, admin)
    first = make_report(db, alice.id)
    second = make_report(db, carol.id)

    listing = client.get(PREFIX, headers=headers)
    assert listing.json()["total"] == 2
    assert {item["id"] for item in listing.json()["items"]} == {first, second}
    assert client.get(f"{PREFIX}/{second}", headers=headers).status_code == 200


def test_summary_matches_manual_sql(client, db):
    admin = make_staff(db, role="admin", department=None)
    alice = make_staff(db, department="教务")
    bob = make_staff(db, department="教务")
    carol = make_staff(db, department="市场")
    dave = make_staff(db, department="市场")
    make_report(db, alice.id, status="submitted",
                key_progress=["完成A", "完成B"], risks=["风险1", "风险2"])
    make_report(db, bob.id, status="submitted",
                key_progress=["完成B", "完成C"], risks=["风险1"])
    make_report(db, carol.id, status="draft", key_progress=["草稿"], risks=[])
    headers = login(client, admin)

    response = client.get(f"{PREFIX}/summary", headers=headers,
                          params={"from": TODAY.isoformat(), "to": TODAY.isoformat()})
    assert response.status_code == 200
    body = response.json()
    assert body["period_start"] == TODAY.isoformat()
    assert body["employee_count"] == 4
    assert body["submitted_count"] == 2
    assert body["highlights"] == ["完成A", "完成B", "完成C"]
    assert body["risks"] == ["风险1", "风险2"]
    assert {item["employee_id"] for item in body["pending_employees"]} == {
        carol.id, dave.id,
    }

    manual_employees = db.execute(text(
        "SELECT COUNT(*) FROM sys_user WHERE user_type = 'employee' AND status = 'normal'"
    )).scalar_one()
    manual_submitted = db.execute(text("""
        SELECT COUNT(DISTINCT employee_id) FROM employee_daily_report
        WHERE status = 'submitted' AND report_date BETWEEN :start AND :end
    """), {"start": TODAY.isoformat(), "end": TODAY.isoformat()}).scalar_one()
    assert body["employee_count"] == manual_employees
    assert body["submitted_count"] == manual_submitted


def test_summary_department_filter_and_scope(client, db):
    admin = make_staff(db, role="admin", department=None)
    manager = make_staff(db, role="manager", department="教务")
    alice = make_staff(db, department="教务")
    carol = make_staff(db, department="市场")
    make_report(db, alice.id, status="submitted", key_progress=["教务进展"])
    make_report(db, carol.id, status="submitted", key_progress=["市场进展"])
    education_id = make_department(db, "教务")
    market_id = make_department(db, "市场")

    admin_headers = login(client, admin)
    filtered = client.get(f"{PREFIX}/summary", headers=admin_headers, params={
        "from": TODAY.isoformat(), "to": TODAY.isoformat(), "department_id": education_id,
    })
    assert filtered.status_code == 200
    assert filtered.json()["employee_count"] == 2
    assert filtered.json()["submitted_count"] == 1
    assert filtered.json()["highlights"] == ["教务进展"]

    manager_headers = login(client, manager)
    own = client.get(f"{PREFIX}/summary", headers=manager_headers, params={
        "from": TODAY.isoformat(), "to": TODAY.isoformat(),
    })
    assert own.status_code == 200
    assert own.json()["employee_count"] == 2
    assert own.json()["submitted_count"] == 1

    forbidden = client.get(f"{PREFIX}/summary", headers=manager_headers, params={
        "from": TODAY.isoformat(), "to": TODAY.isoformat(), "department_id": market_id,
    })
    assert forbidden.status_code == 403

    employee_headers = login(client, alice)
    denied = client.get(f"{PREFIX}/summary", headers=employee_headers, params={
        "from": TODAY.isoformat(), "to": TODAY.isoformat(),
    })
    assert denied.status_code == 403


def test_report_not_found(client, db):
    employee = make_staff(db)
    headers = login(client, employee)

    response = client.get(f"{PREFIX}/9999", headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == "REPORT_NOT_FOUND"
    patched = client.patch(f"{PREFIX}/9999", headers=headers, json={"content": "x"})
    assert patched.status_code == 404


def test_manager_detail_matches_employee_only_list_scope(client, db):
    manager = make_staff(db, role="manager")
    admin = make_staff(db, role="admin", department="教务")
    report_id = make_report(db, admin.id)
    headers = login(client, manager)
    assert client.get(PREFIX, headers=headers).json()["total"] == 0
    assert client.get(f"{PREFIX}/{report_id}", headers=headers).status_code == 403
