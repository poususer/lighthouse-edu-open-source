from datetime import timedelta

from sqlalchemy import text

from app.core.errors import AppError
from app.modules.smart_report import service
from tests.factories import make_user
from tests.smart_report.conftest import NOW, TODAY

PREFIX = "/api/v1/reports"
AI = {
    "summary": "本期投诉处理整体可控。",
    "key_points": ["工单 1 件"],
    "risks": ["1 件逾期"],
    "actions": ["优先处理逾期工单"],
}


def login_account(client, account):
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def login(client, db, role="admin"):
    return login_account(client, make_user(db, role=role))


def seed_tickets(db):
    db.execute(text("""
        INSERT INTO student_feedback_ticket
            (student_id, ticket_type, category, title, content, status, priority,
             satisfaction, create_time, update_time)
        VALUES (1, 'complaint', '签证办理', '签证材料清单错误', '需要补交材料', 'resolved', 'high',
                5, :created, :updated)
    """), {"created": NOW - timedelta(days=2), "updated": NOW - timedelta(days=1)})
    db.execute(text("""
        INSERT INTO student_feedback_ticket
            (student_id, ticket_type, category, title, content, status, priority,
             create_time, update_time)
        VALUES (1, 'complaint', '生活服务', '接机安排未确认', '等待回复', 'processing', 'medium',
                :created, :created)
    """), {"created": NOW - timedelta(days=10)})
    db.commit()


def test_generate_complaint_weekly(client, db, smart_db, monkeypatch):
    headers = login(client, db)
    seed_tickets(db)
    monkeypatch.setattr(service, "write_narrative", lambda *a, **k: AI)

    response = client.post(PREFIX, headers=headers, json={"report_type": "complaint_weekly"})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    metrics = body["content"]["metrics"]
    assert metrics["tickets"]["total"] == 1
    assert metrics["tickets"]["resolved"] == 1
    assert metrics["tickets"]["satisfaction_avg"] == 5.0
    assert metrics["open"]["overdue7_count"] == 1
    assert body["content"]["ai"]["summary"] == AI["summary"]
    assert body["period_end"] == TODAY.isoformat()

    listing = client.get(PREFIX, headers=headers, params={"type": "complaint_weekly"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = client.get(f"{PREFIX}/{body['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["report_title"] == body["report_title"]


def test_writer_failure_keeps_metrics_and_marks_failed(client, db, smart_db, monkeypatch):
    headers = login(client, db)
    seed_tickets(db)

    def boom(*args, **kwargs):
        raise AppError("REPORT_AI_UNAVAILABLE", 503, "报告撰写服务不可用，请稍后重试")

    monkeypatch.setattr(service, "write_narrative", boom)
    response = client.post(PREFIX, headers=headers, json={"report_type": "complaint_weekly"})
    assert response.status_code == 503

    rows = db.execute(text("SELECT status, report_content FROM report_generation")).all()
    assert len(rows) == 1
    assert rows[0].status == "failed"
    assert "tickets" in rows[0].report_content


def test_default_periods(client, db, smart_db, monkeypatch):
    headers = login(client, db)
    monkeypatch.setattr(service, "write_narrative", lambda *a, **k: AI)

    daily = client.post(PREFIX, headers=headers, json={"report_type": "daily_summary"}).json()
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    assert daily["period_start"] == yesterday
    assert daily["period_end"] == yesterday

    weekly = client.post(PREFIX, headers=headers, json={"report_type": "customer_ops"}).json()
    assert weekly["period_start"] == (TODAY - timedelta(days=6)).isoformat()


def test_invalid_period_rejected(client, db, smart_db):
    headers = login(client, db)
    response = client.post(PREFIX, headers=headers, json={
        "report_type": "weekly_summary",
        "period_start": TODAY.isoformat(),
        "period_end": (TODAY - timedelta(days=3)).isoformat(),
    })
    assert response.status_code == 400


def test_employee_forbidden(client, db, smart_db):
    headers = login(client, db, role="employee")
    response = client.post(PREFIX, headers=headers, json={"report_type": "weekly_summary"})
    assert response.status_code == 403
    assert client.get(PREFIX, headers=headers).status_code == 403


def test_manager_without_department_cannot_generate_team_summary(client, db, smart_db):
    account = make_user(db, role="manager")
    db.execute(text("UPDATE sys_user SET department = NULL WHERE id = :id"), {"id": account.id})
    db.commit()
    headers = login_account(client, account)

    response = client.post(PREFIX, headers=headers, json={"report_type": "daily_summary"})
    assert response.status_code == 403
    assert "部门" in response.json()["message"]


def test_customer_ops_metrics(client, db, smart_db, monkeypatch):
    headers = login(client, db)
    monkeypatch.setattr(service, "write_narrative", lambda *a, **k: AI)
    db.execute(text("""
        INSERT INTO crm_lead (customer_name, intended_country, source_channel, status,
                              create_time, update_time, last_contact_time)
        VALUES ('测试新线索', '新加坡', 'event', 'new', :t, :t, NULL)
    """), {"t": NOW - timedelta(days=1)})
    db.execute(text("""
        INSERT INTO crm_lead (customer_name, intended_country, source_channel, status,
                              create_time, update_time, last_contact_time)
        VALUES ('测试签约', '德国', '转介绍', 'signed', :t, :t, :t)
    """), {"t": NOW - timedelta(days=1)})
    db.execute(text("""
        INSERT INTO crm_lead (customer_name, intended_country, source_channel, status,
                              lost_reason, create_time, update_time, last_contact_time)
        VALUES ('测试流失', '英国', '官网咨询', 'lost', '预算不足', :t, :t, :t)
    """), {"t": NOW - timedelta(days=2)})
    db.commit()

    body = client.post(PREFIX, headers=headers, json={"report_type": "customer_ops"}).json()
    metrics = body["content"]["metrics"]
    # 新增按创建时间统计，不区分当前状态：本期共创建 3 条线索。
    assert metrics["intent"]["new"] == 3
    assert {x["name"] for x in metrics["intent"]["by_country"]} == {"新加坡", "德国", "英国"}
    assert metrics["signed"]["count"] == 1
    assert metrics["lost"]["count"] == 1
    assert metrics["lost"]["reasons"][0]["name"] == "预算不足"


def test_parse_ai_tolerates_fences_and_raw_newlines():
    fenced = "```json\n{\"summary\": \"第一行\n第二行\", \"key_points\": [\"a\"], \"risks\": [], \"actions\": []}\n```"
    parsed = service._parse_ai(fenced)
    assert parsed["summary"] == "第一行\n第二行"
    assert parsed["key_points"] == ["a"]

    doubled = service._parse_ai(r'"{\"summary\": \"双编码\"}"')
    assert doubled["summary"] == "双编码"

    assert service._parse_ai("不是 JSON")["summary"] == "不是 JSON"


def test_psych_attention_detects_drop(client, db, smart_db, monkeypatch):
    headers = login(client, db)
    monkeypatch.setattr(service, "write_narrative", lambda *a, **k: AI)
    student = make_user(db, role="student")
    student_id = db.execute(text("SELECT id FROM student_info WHERE user_id = :u"),
                            {"u": student.id}).scalar_one()
    db.execute(text("""
        INSERT INTO student_psych_record (student_id, emotion_tag, emotion_score, record_date)
        VALUES (:s, '焦虑', 40, :d)
    """), {"s": student_id, "d": (TODAY - timedelta(days=1)).isoformat()})
    db.execute(text("""
        INSERT INTO student_psych_record (student_id, emotion_tag, emotion_score, record_date)
        VALUES (:s, '平稳', 85, :d)
    """), {"s": student_id, "d": (TODAY - timedelta(days=9)).isoformat()})
    db.commit()

    body = client.post(PREFIX, headers=headers, json={"report_type": "psych_weekly"}).json()
    metrics = body["content"]["metrics"]
    assert metrics["records"]["count"] == 1
    assert metrics["records"]["avg_score"] == 40.0
    assert metrics["attention"][0]["drop"] == 45.0
