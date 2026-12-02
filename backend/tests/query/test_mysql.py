"""Integration on a disposable, initialized MySQL 8 with a separate table-SELECT account."""
import os
from datetime import date
from secrets import token_hex
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.modules.auth.schemas import CurrentUser
from app.modules.query import service
from app.modules.query.schemas import QueryRunRequest


@pytest.mark.skipif(os.getenv('QUERY_TEST_MYSQL') != '1', reason='需要一次性 MySQL 8 双账号库')
def test_mysql_scopes_templates_and_readonly_audit():
    team = 'QA-' + token_hex(4)
    with Session(get_engine()) as db:
        insert_user = text("INSERT INTO sys_user (username, real_name, password_hash, user_type, department) "
                           "VALUES (:name, 'QA', 'unused', 'employee', :dept)")
        uid = db.execute(insert_user, {'name': team, 'dept': team}).lastrowid
        other = db.execute(insert_user, {'name':team+'-other', 'dept':team+'-other'}).lastrowid
        actor = CurrentUser(id=uid, username=team, real_name='QA', department=team,
                            user_type='employee', role_code='manager')
        db.execute(text("INSERT INTO crm_lead (owner_employee_id, customer_name) VALUES (:uid,'demo'),(:other,'other')"),
                   {'uid': uid, 'other': other})
        db.commit()
        today = db.scalar(text('SELECT CURRENT_DATE()'))
        assert isinstance(today, date)
        for key, params in [('lead_funnel', {'date_from':str(today), 'date_to':str(today)}),
                            ('report_completion', {'date':str(today)}),
                            ('event_registrations', {'month':today.strftime('%Y-%m')}),
                            ('psych_risk', {'week':today.strftime('%G-W%V')}), ('course_catalog', {})]:
            result = service.execute(db, actor, QueryRunRequest(query_key=key, params=params))
            assert result.generated_sql is None and result.columns
            if key == 'lead_funnel':
                assert result.rows == [['new', 1]]
            if key == 'report_completion':
                assert result.rows == [[team, 1, 0, 1]]
        sql = "SELECT customer_name FROM crm_lead WHERE customer_name LIKE '%e%'"
        with patch.object(service, 'generate', return_value=sql):
            result = service.execute(db, actor, QueryRunRequest(question='可见客户'))
        assert result.rows == [['demo']] and result.nl2sql_used
        assert db.execute(text('SELECT generated_sql, row_count, status FROM nl2sql_audit WHERE user_id=:uid'),
                          {'uid': uid}).one() == (sql, 1, 'success')
