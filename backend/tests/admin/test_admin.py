from tests.factories import TestAccount

PREFIX = "/api/v1/admin"
USERS = f"{PREFIX}/users"
ORGS = f"{PREFIX}/organizations"


def login(client, account: TestAccount) -> dict:
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_body(username: str, *, password: str = "password123", real_name: str = "测试用户",
                user_type: str = "employee", role_code: str = "employee",
                department: str | None = None, student: dict | None = None) -> dict:
    body = {"username": username, "password": password, "real_name": real_name,
            "user_type": user_type, "role_code": role_code}
    if department is not None:
        body["department"] = department
    if student is not None:
        body["student"] = student
    return body


def create_user(client, headers: dict, username: str, **overrides) -> dict:
    response = client.post(USERS, headers=headers, json=create_body(username, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


def create_org(client, headers: dict, org_name: str, org_level: int,
               parent_id: int | None = None) -> dict:
    body = {"org_name": org_name, "org_level": org_level}
    if parent_id is not None:
        body["parent_id"] = parent_id
    response = client.post(ORGS, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_list_users_filters_and_pagination(client, db, admin, employee):
    headers = login(client, admin)
    create_user(client, headers, "emp-alpha", real_name="王员工")
    create_user(client, headers, "mgr-beta", real_name="李经理", role_code="manager")
    create_user(client, headers, "stu-gamma", real_name="赵学生",
                user_type="student", role_code="student", student={})

    everyone = client.get(USERS, headers=headers)
    assert everyone.status_code == 200
    body = everyone.json()
    assert body["page"] == 1 and body["page_size"] == 20 and body["total"] == 5
    assert all("password_hash" not in item and "temporary_password" not in item
               for item in body["items"])

    employees = client.get(USERS, headers=headers, params={"user_type": "employee"}).json()
    assert employees["total"] == 3

    by_username = client.get(USERS, headers=headers, params={"keyword": "alpha"}).json()
    assert by_username["total"] == 1 and by_username["items"][0]["username"] == "emp-alpha"

    by_name = client.get(USERS, headers=headers, params={"keyword": "王"}).json()
    assert by_name["total"] == 1 and by_name["items"][0]["real_name"] == "王员工"

    page_two = client.get(USERS, headers=headers,
                          params={"page": 2, "page_size": 2}).json()
    assert page_two["total"] == 5 and len(page_two["items"]) == 2

    too_large = client.get(USERS, headers=headers, params={"page_size": 201})
    assert too_large.status_code == 400 and too_large.json()["code"] == "INVALID_REQUEST"

    denied = client.get(USERS, headers=login(client, employee))
    assert denied.status_code == 403
    assert denied.json()["details"]["required_role"] == "admin"


def test_list_users_sort_and_default_order(client, db, admin):
    headers = login(client, admin)
    create_user(client, headers, "sort-a", real_name="C")
    create_user(client, headers, "sort-b", real_name="A")
    create_user(client, headers, "sort-c", real_name="B")

    # 默认按创建时间倒序：最后创建的在最前
    default = client.get(USERS, headers=headers, params={"keyword": "sort-"}).json()
    assert [item["username"] for item in default["items"]] == ["sort-c", "sort-b", "sort-a"]

    asc = client.get(USERS, headers=headers,
                     params={"keyword": "sort-", "sort": "real_name"}).json()
    assert [item["real_name"] for item in asc["items"]] == ["A", "B", "C"]

    desc = client.get(USERS, headers=headers,
                      params={"keyword": "sort-", "sort": "-real_name"}).json()
    assert [item["real_name"] for item in desc["items"]] == ["C", "B", "A"]

    bad = client.get(USERS, headers=headers, params={"sort": "password_hash"})
    assert bad.status_code == 400 and bad.json()["code"] == "INVALID_SORT"


def test_create_user_duplicate_username(client, db, admin):
    headers = login(client, admin)
    create_user(client, headers, "dup-user")

    response = client.post(USERS, headers=headers, json=create_body("dup-user"))

    assert response.status_code == 409
    assert response.json()["code"] == "USERNAME_TAKEN"


def test_created_user_can_login(client, db, admin):
    headers = login(client, admin)
    created = create_user(client, headers, "login-check", password="secret-pass1",
                          real_name="可登录用户", role_code="manager")

    assert created["role_code"] == "manager"
    assert created["status"] == "normal"
    assert created["create_time"].endswith("+08:00")

    response = client.post("/api/v1/auth/login",
                           json={"username": "login-check", "password": "secret-pass1"})
    assert response.status_code == 200
    assert response.json()["user"]["role_code"] == "manager"


def test_disabled_user_cannot_login(client, db, admin):
    headers = login(client, admin)
    created = create_user(client, headers, "to-disable", password="secret-pass1")

    disabled = client.patch(f"{USERS}/{created['id']}", headers=headers,
                            json={"status": "disabled"})
    assert disabled.status_code == 200 and disabled.json()["status"] == "disabled"

    response = client.post("/api/v1/auth/login",
                           json={"username": "to-disable", "password": "secret-pass1"})
    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_DISABLED"


def test_reset_password(client, db, admin):
    headers = login(client, admin)
    created = create_user(client, headers, "reset-me", password="old-pass-123")
    user_id = created["id"]

    generated = client.post(f"{USERS}/{user_id}/reset-password", headers=headers)
    assert generated.status_code == 200
    temporary = generated.json()["temporary_password"]
    assert len(temporary) == 12

    assert client.post("/api/v1/auth/login",
                       json={"username": "reset-me", "password": "old-pass-123"}
                       ).status_code == 401
    assert client.post("/api/v1/auth/login",
                       json={"username": "reset-me", "password": temporary}
                       ).status_code == 200

    chosen = client.post(f"{USERS}/{user_id}/reset-password", headers=headers,
                         json={"password": "chosen-pass-1"})
    assert chosen.status_code == 200
    assert chosen.json()["temporary_password"] == "chosen-pass-1"
    assert client.post("/api/v1/auth/login",
                       json={"username": "reset-me", "password": "chosen-pass-1"}
                       ).status_code == 200

    listing = client.get(USERS, headers=headers, params={"keyword": "reset-me"}).json()
    assert "temporary_password" not in listing["items"][0]


def test_admin_cannot_lock_self_out(client, db, admin):
    headers = login(client, admin)

    disabled = client.patch(f"{USERS}/{admin.id}", headers=headers,
                            json={"status": "disabled"})
    assert disabled.status_code == 400 and disabled.json()["code"] == "SELF_LOCKOUT"

    demoted = client.patch(f"{USERS}/{admin.id}", headers=headers,
                           json={"role_code": "employee"})
    assert demoted.status_code == 400 and demoted.json()["code"] == "SELF_LOCKOUT"

    assert client.get(USERS, headers=headers).status_code == 200


def test_role_type_mismatch(client, db, admin):
    headers = login(client, admin)

    student_as_employee = client.post(
        USERS, headers=headers,
        json=create_body("bad-type-1", user_type="student", role_code="employee"))
    assert student_as_employee.status_code == 400
    assert student_as_employee.json()["code"] == "ROLE_TYPE_MISMATCH"

    admin_as_employee = client.post(
        USERS, headers=headers,
        json=create_body("bad-type-2", user_type="admin", role_code="employee"))
    assert admin_as_employee.status_code == 400
    assert admin_as_employee.json()["code"] == "ROLE_TYPE_MISMATCH"

    created = create_user(client, headers, "role-switch")
    mismatch = client.patch(f"{USERS}/{created['id']}", headers=headers,
                            json={"role_code": "student"})
    assert mismatch.status_code == 400 and mismatch.json()["code"] == "ROLE_TYPE_MISMATCH"

    promoted = client.patch(f"{USERS}/{created['id']}", headers=headers,
                            json={"role_code": "manager"})
    assert promoted.status_code == 200 and promoted.json()["role_code"] == "manager"


def test_non_admin_denied_on_write_endpoints(client, db, admin, employee):
    headers = login(client, employee)
    other = {"username": "x", "password": "password123", "real_name": "x",
             "user_type": "employee", "role_code": "employee"}

    calls = [
        client.post(USERS, headers=headers, json=other),
        client.patch(f"{USERS}/{admin.id}", headers=headers, json={"real_name": "x"}),
        client.post(f"{USERS}/{admin.id}/reset-password", headers=headers),
        client.get(ORGS, headers=headers),
        client.post(ORGS, headers=headers, json={"org_name": "x", "org_level": 1}),
        client.patch(f"{ORGS}/1", headers=headers, json={"org_name": "x"}),
    ]
    for response in calls:
        assert response.status_code == 403
        assert response.json()["details"]["required_role"] == "admin"


def test_org_tree_hierarchy_and_access(client, db, admin, student):
    headers = login(client, admin)
    root = create_org(client, headers, "灯塔总部", 1)
    department = create_org(client, headers, "教务部", 2, root["id"])
    team = create_org(client, headers, "教务一组", 3, department["id"])
    create_user(client, headers, "tree-emp", real_name="树员工", department="教务部")

    employee_headers = {"Authorization": "Bearer " + client.post(
        "/api/v1/auth/login",
        json={"username": "tree-emp", "password": "password123"}).json()["access_token"]}
    tree = client.get("/api/v1/org", headers=employee_headers)
    assert tree.status_code == 200
    roots = tree.json()
    assert [node["id"] for node in roots] == [root["id"]]
    assert roots[0]["children"][0]["id"] == department["id"]
    assert roots[0]["children"][0]["children"][0]["id"] == team["id"]
    employees = roots[0]["children"][0]["employees"]
    assert len(employees) == 1 and employees[0]["real_name"] == "树员工"

    assert client.get("/api/v1/org", headers=login(client, student)).status_code == 200
    assert client.get("/api/v1/org").status_code == 401


def test_org_rename_keeps_employees_in_tree(client, db, admin):
    headers = login(client, admin)
    department = create_org(client, headers, "Before Rename", 1)
    create_user(client, headers, "rename-org-emp", department="Before Rename")

    renamed = client.patch(f"{ORGS}/{department['id']}", headers=headers,
                           json={"org_name": "After Rename"})
    assert renamed.status_code == 200

    tree = client.get("/api/v1/org", headers=headers)
    assert tree.status_code == 200
    node = next(item for item in tree.json() if item["id"] == department["id"])
    assert node["org_name"] == "After Rename"
    assert [employee["real_name"] for employee in node["employees"]] == ["测试用户"]


def test_org_level_validation(client, db, admin):
    headers = login(client, admin)

    rootless = client.post(ORGS, headers=headers,
                           json={"org_name": "二级无父级", "org_level": 2})
    assert rootless.status_code == 400 and rootless.json()["code"] == "INVALID_REQUEST"

    root = create_org(client, headers, "总部", 1)
    wrong_level = client.post(ORGS, headers=headers,
                              json={"org_name": "跳级", "org_level": 3,
                                    "parent_id": root["id"]})
    assert wrong_level.status_code == 400

    missing_parent = client.post(ORGS, headers=headers,
                                 json={"org_name": "孤儿", "org_level": 2,
                                       "parent_id": 999999})
    assert missing_parent.status_code == 400

    department = create_org(client, headers, "教务部", 2, root["id"])
    team = create_org(client, headers, "教务一组", 3, department["id"])
    too_deep = client.post(ORGS, headers=headers,
                           json={"org_name": "四级", "org_level": 3,
                                 "parent_id": team["id"]})
    assert too_deep.status_code == 400

    client.patch(f"{ORGS}/{department['id']}", headers=headers, json={"status": 0})
    disabled_parent = client.post(ORGS, headers=headers,
                                  json={"org_name": "停用父级下", "org_level": 3,
                                        "parent_id": department["id"]})
    assert disabled_parent.status_code == 400


def test_org_parent_cycle_rejected(client, db, admin):
    headers = login(client, admin)
    root = create_org(client, headers, "总部", 1)
    child = create_org(client, headers, "教务部", 2, root["id"])
    grandchild = create_org(client, headers, "教务一组", 3, child["id"])

    for parent_id in (root["id"], child["id"], grandchild["id"]):
        response = client.patch(f"{ORGS}/{root['id']}", headers=headers,
                                json={"parent_id": parent_id})
        assert response.status_code == 400, parent_id
        assert response.json()["code"] == "INVALID_REQUEST"

    detached = client.patch(f"{ORGS}/{grandchild['id']}", headers=headers,
                            json={"parent_id": None})
    assert detached.status_code == 200
    assert detached.json().get("parent_id") is None and detached.json()["org_level"] == 1

    moved = client.patch(f"{ORGS}/{child['id']}", headers=headers,
                         json={"parent_id": grandchild["id"]})
    assert moved.status_code == 200 and moved.json()["org_level"] == 2


def test_org_update_and_list(client, db, admin):
    headers = login(client, admin)
    first = create_org(client, headers, "总部", 1)
    second = create_org(client, headers, "教务部", 2, first["id"])

    listing = client.get(ORGS, headers=headers)
    assert listing.status_code == 200
    assert {item["id"] for item in listing.json()} == {first["id"], second["id"]}

    updated = client.patch(f"{ORGS}/{second['id']}", headers=headers,
                           json={"org_name": "教务中心", "sort_order": 5,
                                 "manager_id": admin.id, "status": 0})
    assert updated.status_code == 200
    body = updated.json()
    assert body["org_name"] == "教务中心"
    assert body["sort_order"] == 5 and body["manager_id"] == admin.id
    assert body["status"] == 0

    assert client.patch(f"{ORGS}/999999", headers=headers,
                        json={"org_name": "x"}).status_code == 404
    missing = client.patch(f"{ORGS}/999999", headers=headers, json={"org_name": "x"})
    assert missing.json()["code"] == "ORG_NOT_FOUND"


def test_user_update_and_404(client, db, admin):
    headers = login(client, admin)
    create_org(client, headers, "市场部", 1)
    created = create_user(client, headers, "update-me")

    updated = client.patch(f"{USERS}/{created['id']}", headers=headers,
                           json={"real_name": "新名字", "department": "市场部",
                                 "contact_info": "13800000000"})
    assert updated.status_code == 200
    assert updated.json()["real_name"] == "新名字"
    assert updated.json()["department"] == "市场部"
    assert updated.json()["contact_info"] == "13800000000"

    missing = client.patch(f"{USERS}/999999", headers=headers, json={"real_name": "x"})
    assert missing.status_code == 404 and missing.json()["code"] == "USER_NOT_FOUND"
    reset = client.post(f"{USERS}/999999/reset-password", headers=headers)
    assert reset.status_code == 404 and reset.json()["code"] == "USER_NOT_FOUND"


def test_create_user_validation(client, db, admin):
    headers = login(client, admin)

    short_name = client.post(USERS, headers=headers, json=create_body("ab"))
    assert short_name.status_code == 400
    assert short_name.json()["code"] == "INVALID_REQUEST"

    bad_name = client.post(USERS, headers=headers, json=create_body("bad name!"))
    assert bad_name.status_code == 400

    short_password = client.post(USERS, headers=headers,
                                 json=create_body("short-pass", password="1234567"))
    assert short_password.status_code == 400


def test_move_subtree_preserves_levels_and_rejects_fourth_level(client, admin):
    headers = login(client, admin)
    root = create_org(client, headers, "总部", 1)
    dept = create_org(client, headers, "部门", 2, root['id'])
    team = create_org(client, headers, "小组", 3, dept['id'])
    other = create_org(client, headers, "分部", 1)
    assert client.patch(f"{ORGS}/{root['id']}", headers=headers,
                        json={"parent_id": other['id']}).status_code == 400
    assert client.patch(f"{ORGS}/{dept['id']}", headers=headers,
                        json={"parent_id": None}).status_code == 200
    rows = {row['id']: row for row in client.get(ORGS, headers=headers).json()}
    assert rows[root['id']].get('parent_id') is None
    assert rows[team['id']]['org_level'] == 2

def test_disabling_owner_releases_only_open_leads(client, db, admin, employee):
    from sqlalchemy import text
    from tests.lead.conftest import make_lead

    make_lead(db, employee.id, status="qualified")
    make_lead(db, employee.id, status="lost")
    response = client.patch(f"{USERS}/{employee.id}", headers=login(client, admin),
                            json={"status": "disabled"})
    assert response.status_code == 200
    rows = db.execute(text("SELECT owner_employee_id, pool_since FROM crm_lead ORDER BY id")).all()
    assert rows[0][0] is None and rows[0][1] is not None
    assert rows[1] == (employee.id, None)


def test_employee_department_must_be_active_org(client, db, admin):
    headers = login(client, admin)
    create_org(client, headers, "教务部", 1)
    marketing = create_org(client, headers, "市场部", 1)

    invalid = client.post(USERS, headers=headers,
                          json=create_body("bad-dept", department="不存在部"))
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_REQUEST"
    assert invalid.json()["message"] == "部门不存在或已停用"

    created = create_user(client, headers, "good-dept", department="  教务部  ")
    assert created["department"] == "教务部"

    empty = create_user(client, headers, "empty-dept", department="   ")
    assert "department" not in empty

    # 学生的院系是自由文本，不受组织约束
    student = create_user(client, headers, "dept-student", user_type="student",
                          role_code="student", department="随便写的院系", student={})
    assert student["department"] == "随便写的院系"
    changed = client.patch(f"{USERS}/{student['id']}", headers=headers,
                           json={"department": "另一个院系"})
    assert changed.status_code == 200
    assert changed.json()["department"] == "另一个院系"

    # 已停用的组织不能作为部门
    assert client.patch(f"{ORGS}/{marketing['id']}", headers=headers,
                        json={"status": 0}).status_code == 200
    disabled = client.post(USERS, headers=headers,
                           json=create_body("disabled-dept", department="市场部"))
    assert disabled.status_code == 400


def test_employee_department_update_validation(client, db, admin):
    headers = login(client, admin)
    org = create_org(client, headers, "教务部", 1)
    created = create_user(client, headers, "dept-edit")

    ok = client.patch(f"{USERS}/{created['id']}", headers=headers,
                      json={"department": " 教务部 "})
    assert ok.status_code == 200 and ok.json()["department"] == "教务部"

    bad = client.patch(f"{USERS}/{created['id']}", headers=headers,
                       json={"department": "乱写部门"})
    assert bad.status_code == 400 and bad.json()["message"] == "部门不存在或已停用"

    cleared = client.patch(f"{USERS}/{created['id']}", headers=headers,
                           json={"department": None})
    assert cleared.status_code == 200 and "department" not in cleared.json()

    assert client.patch(f"{ORGS}/{org['id']}", headers=headers,
                        json={"status": 0}).status_code == 200
    disabled = client.patch(f"{USERS}/{created['id']}", headers=headers,
                            json={"department": "教务部"})
    assert disabled.status_code == 400


def test_organization_name_unique_ignoring_case_and_space(client, db, admin):
    headers = login(client, admin)
    first = create_org(client, headers, "  North Campus ", 1)
    assert first["org_name"] == "North Campus"

    duplicate = client.post(ORGS, headers=headers,
                            json={"org_name": "north campus", "org_level": 1})
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "ORG_NAME_TAKEN"

    second = create_org(client, headers, "South Campus", 1)
    conflict = client.patch(f"{ORGS}/{second['id']}", headers=headers,
                            json={"org_name": " NORTH CAMPUS "})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ORG_NAME_TAKEN"

    case_only = client.patch(f"{ORGS}/{first['id']}", headers=headers,
                             json={"org_name": "north campus"})
    assert case_only.status_code == 200
    assert case_only.json()["org_name"] == "north campus"


def test_disable_organization_requires_no_active_employees(client, db, admin):
    headers = login(client, admin)
    org = create_org(client, headers, "教务部", 1)
    emp = create_user(client, headers, "org-member", department="教务部")

    blocked = client.patch(f"{ORGS}/{org['id']}", headers=headers, json={"status": 0})
    assert blocked.status_code == 400
    assert blocked.json()["code"] == "ORG_HAS_EMPLOYEES"
    assert blocked.json()["details"]["employee_count"] == 1
    assert "1 名员工" in blocked.json()["message"]

    moved = client.patch(f"{USERS}/{emp['id']}", headers=headers,
                         json={"department": None})
    assert moved.status_code == 200
    allowed = client.patch(f"{ORGS}/{org['id']}", headers=headers, json={"status": 0})
    assert allowed.status_code == 200 and allowed.json()["status"] == 0

    # 已停用员工不阻挡组织停用
    other = create_org(client, headers, "市场部", 1)
    member = create_user(client, headers, "disabled-member", department="市场部")
    assert client.patch(f"{USERS}/{member['id']}", headers=headers,
                        json={"status": "disabled"}).status_code == 200
    assert client.patch(f"{ORGS}/{other['id']}", headers=headers,
                        json={"status": 0}).status_code == 200


def test_list_users_unassigned_filter(client, db, admin):
    from sqlalchemy import text

    headers = login(client, admin)
    create_org(client, headers, "教务部", 1)
    create_user(client, headers, "assigned-emp", department="教务部")
    create_user(client, headers, "no-dept-emp")
    stray = create_user(client, headers, "stray-emp")
    db.execute(text("UPDATE sys_user SET department = '乱写部门' WHERE id = :id"),
               {"id": stray["id"]})
    db.commit()
    disabled = create_user(client, headers, "disabled-no-dept")
    client.patch(f"{USERS}/{disabled['id']}", headers=headers, json={"status": "disabled"})
    create_user(client, headers, "dept-student", user_type="student",
                role_code="student", student={})

    body = client.get(USERS, headers=headers, params={"unassigned": "true"}).json()
    assert body["total"] == 2
    by_name = {item["username"]: item.get("department") for item in body["items"]}
    assert by_name == {"no-dept-emp": None, "stray-emp": "乱写部门"}
