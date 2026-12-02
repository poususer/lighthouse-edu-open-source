from datetime import datetime, timedelta

from sqlalchemy import select, text

from app.core import audit
from app.modules.academic import repository as academic_repository
from app.modules.audit.models import audit_log
from tests.academic.helpers import add_deadline, add_progress, add_student, login
from tests.factories import make_user


def _headers(client, account):
    return login(client, account)


def _overview(client, account, **params):
    return client.get(
        "/api/v1/deadlines/overview", params=params, headers=_headers(client, account),
    )


def _complete(db, deadline_id, student_id, done=1, when=None):
    db.execute(academic_repository.academic_deadline_completion.insert().values(
        deadline_id=deadline_id,
        student_id=student_id,
        done=done,
        done_time=when,
        create_time=datetime.now(),
        update_time=datetime.now(),
    ))
    db.commit()


def _set_department(db, user_id, department):
    db.execute(text("UPDATE sys_user SET department = :d WHERE id = :id"),
               {"d": department, "id": user_id})
    db.commit()


def _set_student_status(db, student_id, status):
    db.execute(text("UPDATE student_info SET status = :s WHERE id = :id"),
               {"s": status, "id": student_id})
    db.commit()


def _student_ids(response):
    return {item["deadline_id"] for item in response.json()["items"]}


def _by_id(response):
    return {item["deadline_id"]: item for item in response.json()["items"]}


# ---------------- 状态 CASE ----------------

def test_effective_status_case_order(client, db):
    leader = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=leader.id)
    past = datetime.now() - timedelta(days=2)
    future = datetime.now() + timedelta(days=3)

    completed_but_pending = add_deadline(
        db, student_id=student_id, title="个人已完成", when=future, status="pending")
    _complete(db, completed_but_pending, student_id, when=datetime.now())
    past_pending = add_deadline(
        db, student_id=student_id, title="过期待完成", when=past, status="pending")
    past_reminded = add_deadline(
        db, student_id=student_id, title="过期已提醒", when=past, status="reminded")
    future_reminded = add_deadline(
        db, student_id=student_id, title="未来已提醒", when=future, status="reminded")
    future_pending = add_deadline(
        db, student_id=student_id, title="未来待完成", when=future, status="pending")

    response = _overview(
        client, leader, time_range="all", incomplete_only="false")
    assert response.status_code == 200
    items = _by_id(response)
    assert items[completed_but_pending]["status"] == "done"
    assert items[completed_but_pending]["done_time"].endswith("+08:00")
    assert items[past_pending]["status"] == "missed"
    assert items[past_reminded]["status"] == "missed"
    assert items[future_reminded]["status"] == "reminded"
    assert items[future_pending]["status"] == "pending"


# ---------------- 权限矩阵 ----------------

def test_permission_matrix(client, db):
    admin = make_user(db, role="admin")
    manager = make_user(db, role="manager")
    leader = make_user(db, role="team_leader")
    other_leader = make_user(db, role="team_leader")
    employee = make_user(db, role="employee")
    other_employee = make_user(db, role="employee")
    _set_department(db, other_leader.id, "其他部门")

    student, own_id = add_student(db, class_teacher_id=leader.id)
    _, other_id = add_student(db, class_teacher_id=other_leader.id)
    _, orphan_id = add_student(db)
    add_progress(db, student_id=own_id, handler_id=employee.id)

    own_deadline = add_deadline(db, student_id=own_id, title="本人节点")
    other_deadline = add_deadline(db, student_id=other_id, title="他人节点")
    orphan_deadline = add_deadline(db, student_id=orphan_id, title="无班主任节点")
    all_ids = {own_deadline, other_deadline, orphan_deadline}

    student_response = _overview(client, student, time_range="all")
    assert student_response.status_code == 403

    assert _student_ids(_overview(client, admin, time_range="all")) == all_ids
    assert _student_ids(_overview(client, manager, time_range="all")) == {own_deadline}
    assert _student_ids(_overview(client, leader, time_range="all")) == {own_deadline}
    assert _student_ids(_overview(client, employee, time_range="all")) == {own_deadline}
    assert _student_ids(_overview(client, other_employee, time_range="all")) == set()
    # 越权学生一条都不出现。
    leader_items = _overview(client, leader, time_range="all").json()["items"]
    assert {item["student_id"] for item in leader_items} == {own_id}
    assert other_deadline not in {item["deadline_id"] for item in leader_items}
    assert orphan_deadline not in {item["deadline_id"] for item in leader_items}


# ---------------- 通用 DDL 统计 ----------------

def test_general_deadline_counts_active_visible_students(client, db):
    leader = make_user(db, role="team_leader")
    other_leader = make_user(db, role="team_leader")
    _set_department(db, other_leader.id, "其他部门")
    student_a, a_id = add_student(db, class_teacher_id=leader.id)
    student_b, b_id = add_student(db, class_teacher_id=leader.id)
    _, inactive_id = add_student(db, class_teacher_id=leader.id)
    _set_student_status(db, inactive_id, "graduated")
    _, hidden_id = add_student(db, class_teacher_id=other_leader.id)

    general_a = add_deadline(
        db, student_id=None, title="通用 A", deadline_type="visa",
        when=datetime.now() + timedelta(days=5), status="pending")
    general_done = add_deadline(
        db, student_id=None, title="通用已完成", deadline_type="paper",
        when=datetime.now() + timedelta(days=5), status="done")
    general_b = add_deadline(
        db, student_id=None, title="通用 B", deadline_type="paper",
        when=datetime.now() + timedelta(days=5), status="pending")

    _complete(db, general_a, a_id)
    # 非 active / 越权学生的完成记录不应计入，也不应出现在未完成名单。
    _complete(db, general_b, inactive_id)
    _complete(db, general_b, hidden_id)

    response = _overview(
        client, leader, time_range="all", incomplete_only="false")
    assert response.status_code == 200
    general = {item["deadline_id"]: item for item in response.json()["general"]}

    a = general[general_a]
    assert a["total_count"] == 2
    assert a["completed_count"] == 1
    assert [(s["student_id"], s["student_name"]) for s in a["incomplete_students"]] == [
        (b_id, student_b.username),
    ]

    done = general[general_done]
    assert done["total_count"] == 2
    assert done["completed_count"] == 2
    assert done["incomplete_students"] == []

    b = general[general_b]
    assert b["total_count"] == 2
    assert b["completed_count"] == 0
    assert {s["student_id"] for s in b["incomplete_students"]} == {a_id, b_id}
    assert inactive_id not in {s["student_id"] for s in b["incomplete_students"]}
    assert hidden_id not in {s["student_id"] for s in b["incomplete_students"]}

    # 通用 DDL 只出现一次。
    assert len(response.json()["general"]) == 3

    # 默认「只显示未完成」时，全员完成的通用 DDL 不出现。
    filtered = _overview(client, leader, time_range="all")
    filtered_ids = {item["deadline_id"] for item in filtered.json()["general"]}
    assert general_done not in filtered_ids
    assert {general_a, general_b} <= filtered_ids

    # 类型筛选精确匹配。
    by_type = _overview(client, leader, time_range="all", deadline_type="visa")
    assert {item["deadline_id"] for item in by_type.json()["general"]} == {general_a}


# ---------------- 时间与完成筛选 ----------------

def test_time_range_and_incomplete_filters(client, db):
    leader = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=leader.id)
    now = datetime.now()

    overdue_pending = add_deadline(
        db, student_id=student_id, title="逾期未完成",
        deadline_type="paper", when=now - timedelta(days=2), status="pending")
    overdue_done = add_deadline(
        db, student_id=student_id, title="逾期已完成",
        deadline_type="application", when=now - timedelta(days=2), status="pending")
    _complete(db, overdue_done, student_id, when=now - timedelta(days=1))
    within_week = add_deadline(
        db, student_id=student_id, title="7 天内",
        deadline_type="exam", when=now + timedelta(days=3), status="pending")
    within_month = add_deadline(
        db, student_id=student_id, title="30 天内",
        deadline_type="visa", when=now + timedelta(days=20), status="pending")
    beyond = add_deadline(
        db, student_id=student_id, title="30 天外",
        deadline_type="other", when=now + timedelta(days=60), status="pending")
    done_future = add_deadline(
        db, student_id=student_id, title="未来已完成",
        deadline_type="exam", when=now + timedelta(days=3), status="pending")
    _complete(db, done_future, student_id, when=now)

    assert _student_ids(_overview(client, leader, time_range="overdue")) == {
        overdue_pending}
    assert _student_ids(_overview(client, leader, time_range="week")) == {
        within_week}
    assert _student_ids(_overview(client, leader, time_range="month")) == {
        within_week, within_month}
    assert _student_ids(_overview(client, leader, time_range="all")) == {
        overdue_pending, within_week, within_month, beyond}

    # overdue 语义本身要求未完成：关闭「只显示未完成」也不会带出已完成的逾期节点。
    assert _student_ids(_overview(
        client, leader, time_range="overdue", incomplete_only="false")) == {
        overdue_pending}
    assert _student_ids(_overview(
        client, leader, time_range="week", incomplete_only="false")) == {
        within_week, done_future}
    assert _student_ids(_overview(
        client, leader, time_range="all", incomplete_only="false")) == {
        overdue_pending, overdue_done, within_week, within_month, beyond, done_future}

    # 类型筛选。
    assert _student_ids(_overview(
        client, leader, time_range="all", deadline_type="exam")) == {within_week}


def test_general_deadline_time_filters_are_strict(client, db):
    leader = make_user(db, role="team_leader")
    add_student(db, class_teacher_id=leader.id)
    now = datetime.now()

    overdue = add_deadline(
        db, student_id=None, title="通用逾期",
        when=now - timedelta(days=2), status="pending")
    within_week = add_deadline(
        db, student_id=None, title="通用 7 天内",
        when=now + timedelta(days=3), status="pending")
    within_month = add_deadline(
        db, student_id=None, title="通用 30 天内",
        when=now + timedelta(days=20), status="pending")
    beyond = add_deadline(
        db, student_id=None, title="通用 30 天外",
        when=now + timedelta(days=60), status="pending")

    def general_ids(time_range):
        response = _overview(client, leader, time_range=time_range)
        assert response.status_code == 200
        return {item["deadline_id"] for item in response.json()["general"]}

    assert general_ids("overdue") == {overdue}
    assert general_ids("week") == {within_week}
    assert general_ids("month") == {within_week, within_month}
    assert general_ids("all") == {overdue, within_week, within_month, beyond}


# ---------------- 分页 ----------------

def test_student_nodes_paginate_general_does_not(client, db):
    leader = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=leader.id)
    now = datetime.now()
    created = [
        add_deadline(
            db, student_id=student_id, title=f"节点 {i}",
            when=now + timedelta(days=i + 1))
        for i in range(55)
    ]
    for i in range(3):
        add_deadline(
            db, student_id=None, title=f"通用 {i}",
            when=now + timedelta(days=i + 1))

    first = _overview(client, leader, time_range="all")
    assert first.status_code == 200
    body = first.json()
    assert body["page"] == 1
    assert body["page_size"] == 50
    assert body["total"] == 55
    assert len(body["items"]) == 50
    assert len(body["general"]) == 3
    assert body["items"][0]["deadline_id"] == created[0]

    second = _overview(client, leader, time_range="all", page=2)
    body = second.json()
    assert body["page"] == 2
    assert body["total"] == 55
    assert [item["deadline_id"] for item in body["items"]] == created[50:]
    assert len(body["general"]) == 3


# ---------------- 审计 ----------------

def test_overview_records_read_audit(client, db, db_engine, monkeypatch):
    monkeypatch.setattr(audit, "get_engine", lambda: db_engine)
    leader = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=leader.id)
    add_deadline(db, student_id=student_id, when=datetime.now() + timedelta(days=2))

    assert _overview(client, leader, time_range="all").status_code == 200

    from sqlalchemy.orm import Session

    with Session(db_engine) as session:
        row = session.execute(
            select(audit_log)
            .where(audit_log.c.operation_id == "getDeadlineOverview")
            .order_by(audit_log.c.id.desc())
            .limit(1)
        ).mappings().one()
    assert row["action"] == "view"
    assert row["object_type"] == "academic_deadline_overview"
