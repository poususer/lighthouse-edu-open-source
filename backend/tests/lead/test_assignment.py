from datetime import datetime, timedelta

from sqlalchemy import text

from app.modules.lead.service import assign_overdue
from tests.lead.conftest import login, make_lead, make_staff

BASE = "/api/v1/leads"


def test_claim_release_and_reclaim(client, db, employee):
    other = make_staff(db, department="市场")
    alice, bob = login(client, employee), login(client, other)
    lead_id = make_lead(db, None, pool_since=datetime.now() - timedelta(days=2))
    url = f"{BASE}/{lead_id}"
    assert client.get(BASE, headers=alice).json()["total"] == 0
    assert client.get(BASE, params={"pool": True}, headers=bob).json()["total"] == 1
    assert client.post(url + "/claim", headers=alice).json()["owner_employee_id"] == employee.id
    assert client.post(url + "/claim", headers=bob).status_code == 409
    assert client.post(url + "/release", headers=bob).status_code == 404
    note = client.get("/api/v1/notifications", headers=alice).json()["items"][0]
    assert note["related_id"] == lead_id
    assert client.patch(f"/api/v1/notifications/{note['id']}/read", headers=alice).json()["read_time"]
    assert client.post(url + "/release", headers=alice).status_code == 200
    assert not assign_overdue(db)
    assert client.post(url + "/claim", headers=bob).status_code == 200
    assert db.execute(text("SELECT assignee_id, status FROM todo_item ORDER BY id")).all() == [
        (employee.id, "cancelled"), (other.id, "pending")]
    assert db.scalar(text("SELECT COUNT(*) FROM notification_log")) == 2


def test_timeout_counts_qualified_and_rechecks_load(db):
    make_staff(db, role="manager", department=None)
    a, b = make_staff(db), make_staff(db)
    make_staff(db, status="disabled")
    make_lead(db, a.id, status="qualified")
    make_lead(db, b.id, status="signed")
    for _ in range(2):
        make_lead(db, None, pool_since=datetime.now() - timedelta(hours=25))
    make_lead(db, None, pool_since=datetime.now())
    assert assign_overdue(db) and assign_overdue(db)
    assert not assign_overdue(db)
    assert db.scalars(text("SELECT user_id FROM notification_log ORDER BY id")).all() == [b.id, a.id]

def test_timeout_waits_for_eligible_employee(db):
    make_staff(db, role="manager", department=None)
    make_staff(db, status="disabled")
    lead_id = make_lead(db, None, pool_since=datetime.now() - timedelta(hours=25))
    assert not assign_overdue(db)
    db.rollback()
    owner = make_staff(db)
    assert assign_overdue(db)
    assert db.scalar(text("SELECT owner_employee_id FROM crm_lead WHERE id=:id"), {"id": lead_id}) == owner.id
