from tests.factories import TestAccount

COURSES = "/api/v1/courses"
ADMIN_COURSES = "/api/v1/admin/courses"


def login(client, account: TestAccount) -> dict:
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_course(client, headers: dict, **overrides) -> dict:
    body = {"project_name": "新加坡本科申请", "category": "留学申请", "price": 19800,
            "tags": ["新加坡", "本科"]}
    body.update(overrides)
    response = client.post(ADMIN_COURSES, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_public_list_only_published(client, db, admin, employee, student):
    admin_headers = login(client, admin)
    create_course(client, admin_headers, project_name="上架一")
    create_course(client, admin_headers, project_name="上架二")
    create_course(client, admin_headers, project_name="下架", status=0)

    public = client.get(COURSES)
    assert public.status_code == 200
    assert public.json()["total"] == 2

    public_down = client.get(COURSES, params={"status": 0})
    assert public_down.status_code == 200
    assert public_down.json()["total"] == 2

    staff = client.get(COURSES, headers=login(client, employee), params={"status": 0})
    assert staff.status_code == 200
    assert staff.json()["total"] == 1
    assert staff.json()["items"][0]["project_name"] == "下架"

    staff_all = client.get(COURSES, headers=login(client, employee))
    assert staff_all.json()["total"] == 3

    student_view = client.get(COURSES, headers=login(client, student), params={"status": 0})
    assert student_view.json()["total"] == 2


def test_course_filters_and_pagination(client, db, admin):
    headers = login(client, admin)
    create_course(client, headers, project_name="新加坡硕士", category="新加坡")
    create_course(client, headers, project_name="德国本科", category="德国")
    create_course(client, headers, project_name="德国硕士", category="德国")

    by_category = client.get(COURSES, params={"category": "德国"}).json()
    assert by_category["total"] == 2

    by_keyword = client.get(COURSES, params={"keyword": "硕士"}).json()
    assert by_keyword["total"] == 2

    page = client.get(COURSES, params={"page": 2, "page_size": 2}).json()
    assert page["page"] == 2 and page["page_size"] == 2
    assert page["total"] == 3 and len(page["items"]) == 1

    too_large = client.get(COURSES, params={"page_size": 201})
    assert too_large.status_code == 400


def test_course_detail_hides_unpublished(client, db, admin, employee, student):
    headers = login(client, admin)
    down = create_course(client, headers, project_name="下架详情", status=0)

    assert client.get(f"{COURSES}/{down['id']}").status_code == 404
    assert client.get(f"{COURSES}/{down['id']}",
                      headers=login(client, student)).status_code == 404
    visible = client.get(f"{COURSES}/{down['id']}", headers=login(client, employee))
    assert visible.status_code == 200
    assert visible.json()["status"] == 0
    assert client.get(f"{COURSES}/999999").status_code == 404


def test_create_course_admin_only_and_validation(client, db, admin, employee, student):
    for account in (employee, student):
        denied = client.post(ADMIN_COURSES, headers=login(client, account),
                             json={"project_name": "越权"})
        assert denied.status_code == 403
        assert denied.json()["details"]["required_role"] == "admin"

    headers = login(client, admin)
    missing_name = client.post(ADMIN_COURSES, headers=headers, json={"category": "x"})
    assert missing_name.status_code == 400

    negative_price = client.post(ADMIN_COURSES, headers=headers,
                                 json={"project_name": "负价格", "price": -1})
    assert negative_price.status_code == 400

    created = create_course(client, headers)
    assert created["tags"] == ["新加坡", "本科"]
    assert created["price"] == 19800.0
    assert created["status"] == 1


def test_update_and_soft_delete_course(client, db, admin, employee):
    headers = login(client, admin)
    created = create_course(client, headers, project_name="待改名")
    course_id = created["id"]

    updated = client.patch(f"{ADMIN_COURSES}/{course_id}", headers=headers, json={
        "project_name": "新名称", "price": 0, "tags": ["新标签"], "status": 1,
    })
    assert updated.status_code == 200
    assert updated.json()["project_name"] == "新名称"
    assert updated.json()["price"] == 0.0
    assert updated.json()["tags"] == ["新标签"]

    assert client.patch(f"{ADMIN_COURSES}/999999", headers=headers,
                        json={"project_name": "x"}).status_code == 404

    deleted = client.delete(f"{ADMIN_COURSES}/{course_id}", headers=headers)
    assert deleted.status_code == 204
    staff_view = client.get(f"{COURSES}/{course_id}", headers=login(client, employee))
    assert staff_view.status_code == 200
    assert staff_view.json()["status"] == 0
    assert client.get(COURSES).json()["total"] == 0

    assert client.delete(f"{ADMIN_COURSES}/{course_id}", headers=headers).status_code == 204
    assert client.delete(f"{ADMIN_COURSES}/999999", headers=headers).status_code == 404


def test_patch_course_allows_partial_update(client, db, admin):
    headers = login(client, admin)
    created = create_course(client, headers, project_name="partial-course")

    updated = client.patch(f"{ADMIN_COURSES}/{created['id']}", headers=headers,
                           json={"price": 0})

    assert updated.status_code == 200
    assert updated.json()["project_name"] == "partial-course"
    assert updated.json()["price"] == 0.0
