"""Run against an isolated MySQL 8 database initialized with the project migrations."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from secrets import token_hex
from threading import Barrier

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_engine
from app.modules.auth.schemas import CurrentUser
from app.modules.lead import repository, service
from app.modules.notification.repository import notification_log
from app.modules.todo.repository import todo_item


@pytest.mark.skipif(os.getenv("LEAD_TEST_MYSQL") != "1", reason="需要一次性 MySQL 8 库")
def test_concurrent_claim_and_timeout():
    engine = get_engine()
    with Session(engine) as db:
        actors = []
        for _ in range(2):
            name = token_hex(6)
            uid = db.execute(text("INSERT INTO sys_user (username, real_name, password_hash, user_type, role_id) "
                                  "VALUES (:name, 'QA', 'unused', 'employee', (SELECT id FROM sys_role WHERE role_code='employee'))"), {"name": name}).lastrowid
            actors.append(CurrentUser(id=uid, username=name, real_name=name,
                                      role_code="employee", user_type="employee"))
        now = datetime.now()
        ids = [repository.insert_lead(db, {"customer_name": "QA", "pool_since": since})
               for since in (now, now - timedelta(days=2))]
        db.commit()

    start = Barrier(2)

    def claim(actor):
        with Session(engine) as db:
            start.wait(timeout=10)
            try:
                service.claim_lead(db, actor, ids[0])
                return 200
            except AppError as error:
                return error.http_status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(claim, actors)) == [200, 409]
    with Session(engine) as db:
        assert service.assign_overdue(db)
        assert not service.assign_overdue(db)
        owners = db.scalars(select(repository.crm_lead.c.owner_employee_id)
                            .where(repository.crm_lead.c.id.in_(ids))).all()
        assert set(owners) == {actor.id for actor in actors}
        for table in (notification_log, todo_item):
            assert sorted(db.scalars(select(table.c.related_id)
                                     .where(table.c.related_id.in_(ids)))) == sorted(ids)
