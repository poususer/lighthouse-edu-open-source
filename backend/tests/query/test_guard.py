import pytest
from sqlglot import parse_one

from app.core.errors import AppError
from app.modules.query.guard import executable, validate
from app.modules.query import repository


@pytest.mark.parametrize('sql', [
    'DELETE FROM crm_lead', 'SELECT id FROM crm_lead; SELECT id FROM crm_lead',
    'SELECT id FROM sys_user', 'SELECT id FROM chat_message', 'SELECT id FROM other_schema.crm_lead',
    'SELECT /* report */ id FROM crm_lead', 'SELECT id FROM crm_lead UNION DELETE FROM crm_lead',
    'SELECT unknown_function(id) FROM crm_lead', 'SELECT id FROM notification_log',
    'SELECT id FROM crm_lead LIMIT -1', 'SELECT',
])
def test_denies_unsupported_query(sql):
    with pytest.raises(AppError) as exc:
        validate(sql)
    assert exc.value.http_status == 403


@pytest.mark.parametrize('suffix,limit', [('', 200), (' LIMIT 201', 200), (' LIMIT 6', 6), (' LIMIT 0', 0)])
def test_limit(suffix, limit):
    tree = validate('SELECT id FROM crm_lead'+suffix)
    assert int(tree.args['limit'].expression.this) == limit


def test_union_and_nested_scopes():
    sql = 'SELECT id FROM crm_lead UNION ALL SELECT lead_id FROM crm_follow_up'
    rendered = executable(validate(sql), [31, 32])
    assert rendered.count('31, 32') == 2 and rendered.endswith('LIMIT 200')
    assert parse_one(rendered, dialect='mysql')


def test_account_requires_only_table_select_grants():
    repository.check_grants(['GRANT USAGE ON *.* TO user',
                             'GRANT SELECT ON `edu`.`crm_lead` TO user'], 'edu')
    for grant in ['GRANT ALL PRIVILEGES ON *.* TO user', 'GRANT SELECT ON `edu`.* TO user',
                  'GRANT SELECT ON `edu`.`sys_user` TO user']:
        with pytest.raises(AppError):
            repository.check_grants([grant], 'edu')
