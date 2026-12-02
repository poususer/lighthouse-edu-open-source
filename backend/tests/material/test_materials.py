from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.audit.models import audit_change, audit_log
from tests.material.helpers import (
    add_handler,
    add_student,
    create_material,
    login,
    make_member,
    upload,
)


def latest(engine, operation_id):
    with Session(engine) as session:
        row = session.execute(
            select(audit_log)
            .where(audit_log.c.operation_id == operation_id)
            .order_by(audit_log.c.id.desc())
            .limit(1)
        ).mappings().one()
        changes = session.execute(
            select(audit_change)
            .where(audit_change.c.audit_id == row["id"])
            .order_by(audit_change.c.id)
        ).mappings().all()
        return row, changes


def material_ids(client, headers, student_id):
    response = client.get(f"/api/v1/students/{student_id}/materials", headers=headers)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_permission_matrix(client, db):
    admin = make_member(db, role="admin")
    teacher = make_member(db, role="team_leader")
    other_teacher = make_member(db, role="team_leader")
    handler = make_member(db, role="employee")
    other_employee = make_member(db, role="employee")
    same_dept_manager = make_member(db, role="manager")
    other_dept_manager = make_member(db, role="manager", department="市场")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    other_student_account, other_student_id = add_student(db)
    add_handler(db, employee_id=handler.id, student_id=student_id)

    admin_h = login(client, admin)
    teacher_h = login(client, teacher)
    handler_h = login(client, handler)
    student_h = login(client, student)

    assert create_material(client, admin_h, student_id).status_code == 201
    assert create_material(client, teacher_h, student_id).status_code == 201
    assert create_material(client, handler_h, student_id).status_code == 201

    # 管理员、班主任、负责顾问可以看。
    for headers in (admin_h, teacher_h, handler_h):
        assert client.get(f"/api/v1/students/{student_id}/materials", headers=headers).status_code == 200

    # 其他员工、别的班主任、同部门经理、跨部门经理都看不到。
    assert client.get(f"/api/v1/students/{student_id}/materials", headers=login(client, other_employee)).status_code == 403
    assert client.get(f"/api/v1/students/{student_id}/materials", headers=login(client, other_teacher)).status_code == 403
    manager_h = login(client, same_dept_manager)
    manager_view = client.get(f"/api/v1/students/{student_id}/materials", headers=manager_h)
    assert manager_view.status_code == 200
    assert manager_view.json()["can_manage"] is False
    assert client.get(
        f"/api/v1/students/{student_id}/materials", headers=teacher_h,
    ).json()["can_manage"] is True
    assert client.get(f"/api/v1/students/{student_id}/materials", headers=login(client, other_dept_manager)).status_code == 403

    # 主管只有读取范围，不自动获得新增权限。
    assert create_material(client, manager_h, student_id).status_code == 403
    denied = create_material(client, login(client, other_employee), student_id)
    assert denied.status_code == 403 and denied.json()["code"] == "FORBIDDEN"

    # 学生只看自己，直连别人的清单 403。
    assert client.get("/api/v1/students/me/materials", headers=student_h).status_code == 200
    assert client.get(f"/api/v1/students/{other_student_id}/materials", headers=student_h).status_code == 403
    # 学生不能走员工的新增入口。
    assert create_material(client, student_h, student_id).status_code == 403


def test_upload_review_and_reupload_flow(client, db, db_engine):
    teacher = make_member(db, role="team_leader")
    other_employee = make_member(db, role="employee", department="市场")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    other_student, other_student_id = add_student(db)

    teacher_h = login(client, teacher)
    student_h = login(client, student)
    other_student_h = login(client, other_student)

    first = create_material(client, teacher_h, student_id, name="护照").json()
    second = create_material(client, teacher_h, student_id, name="成绩单").json()

    # 学生上传待传项 → uploaded。
    response = upload(client, student_h, first["id"], data=b"passport")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "uploaded"
    assert response.json()["file_name"] == "passport.pdf"

    # 已上传状态不能再次上传。
    assert upload(client, student_h, first["id"]).status_code == 400

    # 顾问标记已收。
    reviewed = client.post(f"/api/v1/materials/{first['id']}/review", headers=teacher_h,
                           json={"decision": "received"})
    assert reviewed.status_code == 200 and reviewed.json()["status"] == "received"
    assert reviewed.json()["reviewer_id"] == teacher.id

    # 需补交必须写备注。
    upload(client, student_h, second["id"], name="transcript.pdf", data=b"transcript")
    missing_comment = client.post(f"/api/v1/materials/{second['id']}/review", headers=teacher_h,
                                  json={"decision": "returned"})
    assert missing_comment.status_code == 400
    returned = client.post(f"/api/v1/materials/{second['id']}/review", headers=teacher_h,
                           json={"decision": "returned", "comment": "缺少签证页"})
    assert returned.status_code == 200
    assert returned.json()["status"] == "returned"
    assert returned.json()["review_comment"] == "缺少签证页"
    _, review_changes = latest(db_engine, "reviewMaterial")
    by_field = {change["field_name"]: change for change in review_changes}
    # 审核备注只保留字段名，值不写进审计。
    assert by_field["review_comment"]["value_redacted"] == 1
    assert by_field["review_comment"]["new_value"] is None

    # 学生端能看到备注；需补交可重新上传，审核信息清空。
    my_items = {item["id"]: item for item in
                client.get("/api/v1/students/me/materials", headers=student_h).json()["items"]}
    assert my_items[second["id"]]["review_comment"] == "缺少签证页"
    reuploaded = upload(client, student_h, second["id"], name="transcript-v2.pdf", data=b"v2")
    assert reuploaded.status_code == 200 and reuploaded.json()["status"] == "uploaded"
    assert "review_comment" not in reuploaded.json()

    # 学生不能上传别人的材料。
    others = create_material(client, login(client, make_member(db, role="admin")), other_student_id).json()
    assert upload(client, student_h, others["id"]).status_code == 403

    # 文件下载：班主任、学生本人可下载；别的学生、跨部门员工 403。
    assert client.get(f"/api/v1/materials/{second['id']}/file", headers=teacher_h).content == b"v2"
    assert client.get(f"/api/v1/materials/{second['id']}/file", headers=student_h).content == b"v2"
    assert client.get(f"/api/v1/materials/{second['id']}/file", headers=other_student_h).status_code == 403
    assert client.get(f"/api/v1/materials/{second['id']}/file",
                      headers=login(client, other_employee)).status_code == 403

    # 现有 /files 入口也按材料读取权限判定。
    handler = make_member(db, role="employee")
    add_handler(db, employee_id=handler.id, student_id=student_id)
    admin_h = login(client, make_member(db, role="admin"))
    same_dept_manager_h = login(client, make_member(db, role="manager"))
    assert client.get(f"/api/v1/materials/{second['id']}/file",
                      headers=same_dept_manager_h).content == b"v2"
    file_key = db.execute(text("SELECT file_key FROM student_material WHERE id = :id"),
                          {"id": second["id"]}).scalar_one()
    # 同部门经理可以读取本部门学生材料文件。
    assert client.get(f"/api/v1/files/{file_key}", headers=same_dept_manager_h).status_code == 200
    assert client.get(f"/api/v1/files/{file_key}",
                      headers=login(client, other_employee)).status_code == 403
    # 管理员、班主任、负责顾问、上传学生本人仍可下载。
    assert client.get(f"/api/v1/files/{file_key}", headers=admin_h).status_code == 200
    assert client.get(f"/api/v1/files/{file_key}", headers=teacher_h).status_code == 200
    assert client.get(f"/api/v1/files/{file_key}", headers=login(client, handler)).status_code == 200
    assert client.get(f"/api/v1/files/{file_key}", headers=student_h).content == b"v2"


def test_metadata_update_is_audited_with_old_and_new_values(client, db, db_engine):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)
    material = create_material(client, headers, student_id, name="旧名称").json()

    response = client.patch(f"/api/v1/materials/{material['id']}", headers=headers,
                            json={"name": "新名称", "description": "新说明", "required": False})
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "新名称" and response.json()["required"] is False

    _, changes = latest(db_engine, "updateMaterial")
    by_field = {change["field_name"]: change for change in changes}
    assert by_field["name"]["old_value"] == "旧名称"
    assert by_field["name"]["new_value"] == "新名称"
    assert by_field["required"]["old_value"] == 1
    assert by_field["required"]["new_value"] == 0
    # description 命中了 core/audit.py 的全局脱敏字段：变更本身留痕，值不落库。
    assert by_field["description"]["value_redacted"] == 1

    # 全空白名称被 strip 后拒绝。
    blank = client.patch(f"/api/v1/materials/{material['id']}", headers=headers,
                         json={"name": "   "})
    assert blank.status_code == 400 and blank.json()["code"] == "INVALID_REQUEST"


def test_delete_only_before_upload_and_void_terminal(client, db):
    teacher = make_member(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    teacher_h = login(client, teacher)
    student_h = login(client, student)

    removable = create_material(client, teacher_h, student_id, name="待删除").json()
    assert client.delete(f"/api/v1/materials/{removable['id']}", headers=teacher_h).status_code == 204
    assert removable["id"] not in material_ids(client, teacher_h, student_id)

    uploaded = create_material(client, teacher_h, student_id, name="已上传").json()
    upload(client, student_h, uploaded["id"], data=b"file-bytes")
    blocked = client.delete(f"/api/v1/materials/{uploaded['id']}", headers=teacher_h)
    assert blocked.status_code == 400 and blocked.json()["code"] == "INVALID_STATUS_TRANSITION"

    pending = create_material(client, teacher_h, student_id, name="保留待办").json()
    voided = client.post(f"/api/v1/materials/{uploaded['id']}/void", headers=teacher_h)
    assert voided.status_code == 200 and voided.json()["status"] == "void"
    assert client.delete(f"/api/v1/materials/{uploaded['id']}", headers=teacher_h).status_code == 400
    assert client.post(f"/api/v1/materials/{uploaded['id']}/void", headers=teacher_h).status_code == 409

    # 作废后学生端待办消失，但文件仍可下载。
    my_ids = {item["id"] for item in
              client.get("/api/v1/students/me/materials", headers=student_h).json()["items"]}
    assert uploaded["id"] not in my_ids
    assert pending["id"] in my_ids
    assert client.get(f"/api/v1/materials/{uploaded['id']}/file", headers=teacher_h).content == b"file-bytes"
    assert client.get(f"/api/v1/materials/{uploaded['id']}/file", headers=student_h).content == b"file-bytes"

    # 作废项不能再改。
    assert client.patch(f"/api/v1/materials/{uploaded['id']}", headers=teacher_h,
                        json={"name": "改名"}).status_code == 400


def test_student_me_forbidden_for_staff_and_other_students(client, db):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    _, other_student_id = add_student(db)
    headers = login(client, teacher)

    # 员工没有 /students/me 语义。
    assert client.get("/api/v1/students/me/materials", headers=headers).status_code == 403

    material = create_material(client, headers, student_id).json()
    other_account = login(client, make_member(db, role="admin"))
    other_material = create_material(client, other_account, other_student_id).json()
    assert material["id"] != other_material["id"]


def test_conditional_update_and_delete_do_not_clobber(client, db, db_engine):
    from app.modules.material import repository as material_repository

    teacher = make_member(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    teacher_h = login(client, teacher)
    student_h = login(client, student)

    material = create_material(client, teacher_h, student_id).json()
    # 并发作废后，条件更新不能再把它覆盖成 uploaded。
    with Session(db_engine) as other:
        other.execute(text("UPDATE student_material SET status = 'void' WHERE id = :id"),
                      {"id": material["id"]})
        other.commit()
    with Session(db_engine) as racing:
        result = material_repository.update_material_if(
            racing, material["id"], student_id, ("pending", "returned"), {"status": "uploaded"},
        )
        assert result.rowcount == 0
        racing.rollback()
    with Session(db_engine) as check:
        assert check.execute(text("SELECT status FROM student_material WHERE id = :id"),
                             {"id": material["id"]}).scalar_one() == "void"

    # 已上传材料不能被条件硬删除。
    uploaded = create_material(client, teacher_h, student_id, name="已上传").json()
    assert upload(client, student_h, uploaded["id"], data=b"bytes").status_code == 200
    with Session(db_engine) as racing:
        result = material_repository.delete_material_if_pending(racing, uploaded["id"], student_id)
        assert result.rowcount == 0
        racing.rollback()
    with Session(db_engine) as check:
        assert check.execute(text("SELECT COUNT(*) FROM student_material WHERE id = :id"),
                             {"id": uploaded["id"]}).scalar_one() == 1
