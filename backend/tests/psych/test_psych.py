from sqlalchemy import select, text

from app.modules.psych import repository as psych_repository
from app.modules.todo import repository as todo_repository
from tests.academic.helpers import add_student, agent_headers, login
from tests.factories import make_user

RECORDS = "/api/v1/internal/ai/psych/records"
ALERTS = "/api/v1/psych/alerts"


def record(client, account, **overrides):
    payload = {
        "emotion_tag": "焦虑",
        "emotion_score": 20,
        "content": "最近复习压力比较大，睡眠不好",
        "trigger_keywords": ["考试", "失眠"],
        "risk_level": "low",
    }
    payload.update(overrides)
    return client.post(RECORDS, json=payload, headers=agent_headers(account))


def update_alert(client, headers, alert_id, *, status, follow_record=None, teacher_id=None):
    payload = {"status": status}
    if follow_record is not None:
        payload["follow_record"] = follow_record
    if teacher_id is not None:
        payload["teacher_id"] = teacher_id
    return client.patch(f"{ALERTS}/{alert_id}", json=payload, headers=headers)


def alert_row(db, alert_id):
    return db.execute(
        select(psych_repository.psych_alert).where(psych_repository.psych_alert.c.id == alert_id)
    ).mappings().one()


def todo_row(db, alert_id):
    return db.execute(select(todo_repository.todo_item).where(
        todo_repository.todo_item.c.related_type == "psych_alert",
        todo_repository.todo_item.c.related_id == alert_id,
    )).mappings().one()


def profile_row(db, student_id):
    return db.execute(select(psych_repository.psych_profile).where(
        psych_repository.psych_profile.c.student_id == student_id,
    )).mappings().one()


def test_high_risk_creates_alert_and_todo(client, db):
    teacher = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    content = "出现自伤表述，需要立即关注"

    response = record(client, student, risk_level="high", content=content)

    assert response.status_code == 201
    body = response.json()
    assert body["alert_created"] is True
    assert body["risk_level"] == "high"
    alert = alert_row(db, body["alert_id"])
    assert alert["teacher_id"] == teacher.id
    assert alert["status"] == "pending"
    assert alert["trigger_reason"] == content
    todo = todo_row(db, body["alert_id"])
    assert todo["assignee_id"] == teacher.id
    assert todo["todo_type"] == "custom"
    assert todo["priority"] == "urgent"
    assert todo["title"] == f"心理关注：{student.username}"
    assert profile_row(db, student_id)["risk_level"] == "high"


def test_medium_risk_only_records(client, db):
    student, student_id = add_student(db)

    response = record(client, student, risk_level="medium")

    assert response.status_code == 201
    assert response.json()["alert_created"] is False
    assert db.execute(select(psych_repository.psych_alert)).all() == []
    assert profile_row(db, student_id)["risk_level"] == "medium"


def test_risk_level_never_decreases(client, db):
    student, student_id = add_student(db)
    assert record(client, student, risk_level="high").status_code == 201

    second = record(client, student, risk_level="low", content="今天状态平稳一些")

    assert second.status_code == 201
    assert second.json()["risk_level"] == "high"
    assert profile_row(db, student_id)["risk_level"] == "high"
    records = db.execute(select(psych_repository.psych_record)).all()
    assert len(records) == 2


def test_alert_list_truncates_trigger_reason(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    long_reason = "心" * 40
    alert_id = record(client, student, risk_level="high", content=long_reason).json()["alert_id"]

    response = client.get(ALERTS, headers=login(client, teacher))

    assert response.status_code == 200
    item = next(row for row in response.json()["items"] if row["id"] == alert_id)
    assert item["trigger_reason"] == long_reason[:30] + "…"


def test_non_responsible_teacher_cannot_update(client, db):
    responsible = make_user(db, role="team_leader")
    outsider = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=responsible.id)
    alert_id = record(client, student, risk_level="high").json()["alert_id"]

    response = update_alert(
        client, login(client, outsider), alert_id,
        status="following", follow_record="我来跟进",
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_resolved_requires_follow_record(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    alert_id = record(client, student, risk_level="high").json()["alert_id"]

    response = update_alert(client, login(client, teacher), alert_id, status="resolved")

    assert response.status_code == 400


def test_student_cannot_read_psych_profile(client, db):
    student, student_id = add_student(db)

    response = client.get(
        f"/api/v1/students/{student_id}/psych-profile", headers=login(client, student),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_resolved_completes_todo(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    alert_id = record(client, student, risk_level="high").json()["alert_id"]

    response = update_alert(
        client, login(client, teacher), alert_id,
        status="resolved", follow_record="已联系家长并安排面谈",
    )

    assert response.status_code == 200
    assert response.json()["status"] == "resolved"
    todo = todo_row(db, alert_id)
    assert todo["status"] == "done"
    assert todo["completed_time"] is not None


def test_terminal_alert_cannot_change(client, db):
    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    alert_id = record(client, student, risk_level="high").json()["alert_id"]
    headers = login(client, teacher)
    assert update_alert(client, headers, alert_id, status="resolved",
                        follow_record="已处理").status_code == 200

    response = update_alert(client, headers, alert_id, status="following",
                            follow_record="再跟进一次")

    assert response.status_code == 409
    assert response.json()["code"] == "ALREADY_CLOSED"


def test_dismissed_is_manager_or_admin_only(client, db):
    teacher = make_user(db, role="team_leader")
    admin = make_user(db, role="admin")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    alert_id = record(client, student, risk_level="high").json()["alert_id"]

    denied = update_alert(
        client, login(client, teacher), alert_id,
        status="dismissed", follow_record="误报",
    )
    allowed = update_alert(
        client, login(client, admin), alert_id,
        status="dismissed", follow_record="误报",
    )

    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "dismissed"


def test_profile_returns_records_and_open_alerts(client, db):
    teacher = make_user(db, role="team_leader")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    reason = "连续多日情绪低落，需要关注"
    record(client, student, risk_level="high", content=reason)
    record(client, student, risk_level="medium", content="情绪略有波动")

    response = client.get(
        f"/api/v1/students/{student_id}/psych-profile", headers=login(client, teacher),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["risk_level"] == "high"
    assert len(body["records"]) == 2
    assert len(body["alerts"]) == 1
    assert body["alerts"][0]["trigger_reason"] == reason


def test_employee_class_teacher_reads_psych_profile(client, db):
    teacher = make_user(db, role="employee")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    assert record(client, student, risk_level="medium").status_code == 201

    response = client.get(
        f"/api/v1/students/{student_id}/psych-profile", headers=login(client, teacher),
    )

    assert response.status_code == 200
    assert response.json()["risk_level"] == "medium"


def test_manager_sees_department_only(client, db):
    teacher = make_user(db, role="team_leader")
    manager_in = make_user(db, role="manager")
    manager_out = make_user(db, role="manager")
    db.execute(text("UPDATE sys_user SET department = '市场' WHERE id = :id"),
               {"id": manager_out.id})
    db.commit()
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    record(client, student, risk_level="high")

    inside = client.get(ALERTS, headers=login(client, manager_in))
    outside = client.get(ALERTS, headers=login(client, manager_out))
    profile_inside = client.get(
        f"/api/v1/students/{student_id}/psych-profile", headers=login(client, manager_in),
    )
    profile_outside = client.get(
        f"/api/v1/students/{student_id}/psych-profile", headers=login(client, manager_out),
    )

    assert inside.status_code == 200 and inside.json()["total"] == 1
    assert outside.status_code == 200 and outside.json()["total"] == 0
    assert profile_inside.status_code == 200
    assert profile_outside.status_code == 403


def test_employee_sees_only_assigned_alerts(client, db):
    employee = make_user(db, role="employee")
    teacher = make_user(db, role="team_leader")
    mine, _ = add_student(db, class_teacher_id=employee.id)
    theirs, _ = add_student(db, class_teacher_id=teacher.id)
    record(client, mine, risk_level="high")
    record(client, theirs, risk_level="high")

    response = client.get(ALERTS, headers=login(client, employee))

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_student_cannot_list_alerts(client, db):
    student, _ = add_student(db)

    response = client.get(ALERTS, headers=login(client, student))

    assert response.status_code == 403


def test_internal_record_requires_service_token(client, db):
    student, _ = add_student(db)

    response = client.post(
        RECORDS,
        json={"emotion_tag": "平静", "emotion_score": 80, "content": "状态平稳"},
        headers={"X-Acting-User-Id": str(student.id)},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_notification_failure_rolls_back_whole_record(client, db, monkeypatch):
    from app.core.errors import AppError
    from app.modules.notification import service as notifications

    teacher = make_user(db, role="team_leader")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    def unavailable(*args, **kwargs):
        raise AppError('UNAVAILABLE', 503, '测试通知服务不可用')
    with monkeypatch.context() as patch:
        patch.setattr(notifications, 'notify', unavailable)
        assert record(client, student, risk_level='high').status_code == 503
    for table in (psych_repository.psych_record, psych_repository.psych_profile,
                  psych_repository.psych_alert, todo_repository.todo_item):
        assert db.execute(select(table.c.id)).first() is None
    assert record(client, student, risk_level='high').status_code == 201


def test_profile_filters_individual_alerts_and_reassigns_task(client, db):
    from app.modules.notification.repository import notification_log

    first = make_user(db, role='employee')
    second = make_user(db, role='employee')
    admin = make_user(db, role='admin')
    student, sid = add_student(db, class_teacher_id=first.id)
    one = record(client, student, risk_level='high', content='第一条结构化摘要').json()['alert_id']
    two = record(client, student, risk_level='high', content='第二条结构化摘要').json()['alert_id']
    headers = login(client, admin)
    assert update_alert(client, headers, two, status='following', follow_record='交接', teacher_id=second.id).status_code == 200
    profile = client.get(f'/api/v1/students/{sid}/psych-profile', headers=login(client, second)).json()
    assert [alert['id'] for alert in profile['alerts']] == [two] and one != two
    assert '第一条结构化摘要' not in str(profile)
    tasks = db.execute(select(todo_repository.todo_item.c.assignee_id, todo_repository.todo_item.c.status)
                       .where(todo_repository.todo_item.c.related_id == two)).all()
    assert set(tasks) == {(first.id, 'done'), (second.id, 'pending')}
    messages = db.execute(select(notification_log.c.content, notification_log.c.title)).all()
    assert len(messages) == 3 and all('结构化摘要' not in str(m) for m in messages)
    assert update_alert(client, headers, two, status='resolved', follow_record='已跟进').status_code == 200
    assert db.scalar(select(todo_repository.todo_item.c.status).where(
        todo_repository.todo_item.c.assignee_id==second.id, todo_repository.todo_item.c.related_id==two)) == 'done'
