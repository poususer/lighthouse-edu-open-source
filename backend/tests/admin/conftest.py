import pytest

from app.modules.admin import repository
from tests.lead.conftest import _SCHEMA as LEAD_SCHEMA


@pytest.fixture(autouse=True)
def admin_schema(db_engine, lead_messages):
    # 共享 conftest 的 sys_user 只建了最小列；本模块按 db_init.sql 补齐并建组织表。
    with db_engine.begin() as conn:
        conn.exec_driver_sql(LEAD_SCHEMA[0])
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN contact_info TEXT")
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN create_time DATETIME")
        for statement in LEAD_SCHEMA:
            if "student_info" in statement:
                conn.exec_driver_sql(statement)
    repository.metadata.create_all(db_engine)
