from io import BytesIO
from secrets import token_hex

import pytest
from openpyxl import Workbook
from sqlalchemy import func, insert, select, text

from app.core.config import get_settings
from app.modules.file.repository import files
from app.modules.profile import extraction, repository
from tests.lead.conftest import _SCHEMA, login, make_lead, make_staff
from tests.profile.test_rules import rule

API = '/api/v1/profiles'
INTERNAL = '/api/v1/internal/ai/profiles/evaluate'


@pytest.fixture(autouse=True)
def schema(db_engine, lead_messages, tmp_path, monkeypatch):
    repository.metadata.create_all(db_engine)
    files.metadata.create_all(db_engine)
    with db_engine.begin() as c:
        c.exec_driver_sql(_SCHEMA[0])
        c.execute(insert(repository.rule), dict(rule(80), status=1))
    monkeypatch.setenv('UPLOAD_DIR', str(tmp_path / 'uploads'))
    monkeypatch.setenv('DIFY_APP_KEY_PROFILE', '')
    monkeypatch.setenv('AI_SERVICE_TOKEN', token_hex(24))
    get_settings.cache_clear()


def internal(client, user, **fields):
    return client.post(INTERNAL, headers={'X-Acting-User-Id': str(user.id),
                       'X-Service-Token': get_settings().ai_service_token},
                       json={'raw_text': '示例', 'extracted': fields})


def test_internal_score_and_access(client, db, employee, student, admin):
    item = internal(client, employee, name='测试', age=18, match_score=19).json()
    assert item['match_score'] == 80 and item['matched_rules'] == ['R1']
    assert item['rule_score'] == 80 and item['llm_score'] is None
    assert item['decision_source'] == 'rule_fallback'
    assert item['requires_human_review'] is True
    assert item['customer_name'] == '测试' and item['background_info']['budget'] is None
    assert 'match_score' not in item['background_info'] and '未命中' in item['match_reason']
    for user, expected in [(employee, 200), (make_staff(db), 403), (make_staff(db, role='manager'), 200),
                           (make_staff(db, role='manager', department='市场'), 403), (admin, 200)]:
        headers = login(client, user)
        assert client.get(f"{API}/{item['id']}", headers=headers).status_code == expected
        page = client.get(API, params={'match_result': 'matched', 'matched_product': 'P1'}, headers=headers).json()
        assert page['total'] == int(expected == 200)
    assert internal(client, student, age=18).status_code == 403
    assert client.post(INTERNAL, headers={'X-Acting-User-Id': str(employee.id)},
                       json={'raw_text': '示例', 'extracted': {}}).status_code == 401


def test_lead_profile_detail_follows_lead_scope(client, db, employee, monkeypatch):
    fields = {
        "customer_name": "线索研判", "contact_info": "13800002222", "gender": "女", "age": 22,
        "education_level": "本科", "intended_country": "英国", "intended_major": "金融",
        "language_score": None, "budget": None, "remark": None,
    }
    monkeypatch.setattr(extraction, "workflow",
                        lambda *args, **kwargs: {"fields": fields, "judgments": []})
    lead_id = make_lead(db, employee.id, status="new")
    created = client.post(API + "/evaluate", headers=login(client, employee),
                          json={"source_type": "text", "content": "资料", "lead_id": lead_id}).json()

    detail = client.get(f"/api/v1/leads/{lead_id}/profile", headers=login(client, employee))
    assert detail.status_code == 200
    assert detail.json()["id"] == created["id"]
    assert detail.json()["customer_name"] == "线索研判"

    assert client.get(f"/api/v1/leads/{lead_id}/profile",
                      headers=login(client, make_staff(db))).status_code == 404
    no_profile = make_lead(db, employee.id)
    assert client.get(f"/api/v1/leads/{no_profile}/profile",
                      headers=login(client, employee)).status_code == 404


def test_evaluate_from_lead_writes_back_and_advances_new(client, db, employee, monkeypatch):
    fields = {
        "customer_name": "回写客户", "contact_info": "13800001111", "gender": "女", "age": 21,
        "education_level": "本科", "intended_country": "新加坡", "intended_major": "金融",
        "language_score": None, "budget": None, "remark": None,
    }
    monkeypatch.setattr(extraction, "workflow",
                        lambda *args, **kwargs: {"fields": fields, "judgments": []})

    lead_id = make_lead(db, employee.id, status="new", intended_country="旧国家")
    response = client.post(API + "/evaluate", headers=login(client, employee),
                           json={"source_type": "text", "content": "资料", "lead_id": lead_id})
    assert response.status_code == 200
    lead = db.execute(text(
        "SELECT status, customer_profile_id, gender, age, education_level, intended_country, "
        "intended_major FROM crm_lead WHERE id = :id"), {"id": lead_id}).mappings().one()
    assert lead["status"] == "qualified"
    assert lead["customer_profile_id"] == response.json()["id"]
    assert (lead["gender"], lead["age"], lead["education_level"]) == ("F", 21, "本科")
    assert lead["intended_country"] == "新加坡" and lead["intended_major"] == "金融"

    contacted = make_lead(db, employee.id, status="contacting", intended_country="旧国家")
    assert client.post(API + "/evaluate", headers=login(client, employee),
                       json={"source_type": "text", "content": "资料", "lead_id": contacted}).status_code == 200
    lead = db.execute(text(
        "SELECT status, intended_major FROM crm_lead WHERE id = :id"),
        {"id": contacted}).mappings().one()
    assert lead["status"] == "contacting" and lead["intended_major"] == "金融"


def test_evaluate_from_lead_requires_access(client, db, employee):
    other = make_staff(db)
    lead_id = make_lead(db, other.id, status="new")
    response = client.post(API + "/evaluate", headers=login(client, employee),
                           json={"source_type": "text", "content": "资料", "lead_id": lead_id})
    assert response.status_code == 403


def test_standalone_evaluate_does_not_create_lead(client, db, employee):
    before = db.execute(select(func.count()).select_from(repository.profile)).scalar_one()
    item = internal(client, employee, name='独立研判', phone='standalone-1', age=18).json()
    after = db.execute(select(func.count()).select_from(repository.profile)).scalar_one()
    assert after == before + 1
    assert db.execute(text("SELECT COUNT(*) FROM crm_lead")).scalar_one() == 0
    assert client.get(f"{API}/{item['id']}", headers=login(client, employee)).status_code == 200


def test_hybrid_result_and_breakdown_are_persisted(client, employee, db, monkeypatch):
    monkeypatch.setattr(
        extraction,
        'judge',
        lambda *args, **kwargs: {
            'judgments': [
                {
                    'product_line': 'P1',
                    'score': 91,
                    'confidence': 0.9,
                    'recommended_programs': [],
                    'evidence': ['年龄 18 岁'],
                    'risks': ['预算待确认'],
                    'reason': '年龄符合项目要求',
                }
            ]
        },
    )
    item = internal(client, employee, name='混合研判', age=18).json()
    assert item['match_result'] == 'matched'
    assert item['rule_score'] == 80 and item['llm_score'] == 91
    assert item['match_score'] == 87.15
    assert item['decision_source'] == 'hybrid'
    assert item['evidence'] == ['年龄 18 岁']
    assert item['candidates'][0]['final_score'] == 87.15

    snapshot = db.execute(select(repository.source)).mappings().one()['parse_result']
    assert snapshot['decision_source'] == 'hybrid'
    assert snapshot['candidates'][0]['product_line'] == 'P1'


def test_xlsx_local(client, employee):
    headers = login(client, employee)
    book = Workbook()
    book.active.append(['姓名','年龄'])
    book.active.append(['样例',18])
    buf = BytesIO()
    book.save(buf)
    key = client.post('/api/v1/files', headers=headers, files={'file': ('资料.xlsx', buf.getvalue())}).json()['file_id']
    r = client.post(API+'/evaluate', headers=headers, json={'source_type':'file', 'file_id':key})
    assert r.status_code == 200 and r.json()['customer_name'] == '样例' and r.json()['match_score'] == 80
    assert r.json()['decision_source'] == 'rule_fallback'


def test_workflow_failure_keeps_only_failed_source(client, employee, db, monkeypatch):
    monkeypatch.setenv('DIFY_APP_KEY_PROFILE', '')
    get_settings.cache_clear()
    r = client.post(API+'/evaluate', headers=login(client, employee), json={'source_type':'text', 'content':'文本'})
    assert r.status_code == 503 and r.json()['code'] == 'EXTRACTION_UNAVAILABLE'
    row = db.execute(select(repository.source)).mappings().one()
    assert row['parse_status'] == 'failed' and row['parse_error']
    assert db.scalar(select(func.count()).select_from(repository.profile)) == 0
