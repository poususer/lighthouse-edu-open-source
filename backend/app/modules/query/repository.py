import re
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, DBAPIError

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.query.guard import TABLES


def result(cursor):
    columns = list(cursor.keys())
    def value(item):
        if isinstance(item, (datetime, date)):
            return item.isoformat()
        if isinstance(item, Decimal):
            return float(item)
        return item
    return columns, [[value(v) for v in row] for row in cursor]


def team_ids(db, user):
    if not user.department:
        return [user.id]
    return db.scalars(text("SELECT id FROM sys_user WHERE department=:dept AND user_type='employee'"),
                      {'dept': user.department}).all()


def run_template(db, sql, params):
    return result(db.execute(sql, params))


def audit(db, *, uid, question, sql, count, duration, status, error):
    db.execute(text('''INSERT INTO nl2sql_audit
        (user_id, question, generated_sql, row_count, duration_ms, status, error_message)
        VALUES (:uid, :question, :sql, :count, :duration, :status, :error)'''),
        dict(uid=uid, question=question, sql=sql, count=count, duration=duration, status=status, error=error))
    db.commit()


@lru_cache(maxsize=1)
def readonly_engine(dsn):
    return create_engine(dsn, pool_pre_ping=True, hide_parameters=True, connect_args={'connect_timeout': 5})


def check_grants(grants, database):
    for grant in grants:
        if grant.startswith('GRANT USAGE ON *.* TO ') and 'WITH GRANT OPTION' not in grant:
            continue
        match = re.fullmatch(r'GRANT SELECT ON `([^`]+)`[.]`([^`]+)` TO .+', grant)
        if (not match or match[1] != database or match[2].lower() not in TABLES
                or 'WITH GRANT OPTION' in grant):
            raise AppError('QUERY_UNAVAILABLE', 503, '查询账号权限超出只读表范围')


def run_readonly(sql):
    settings = get_settings()
    try:
        url = make_url(settings.nl2sql_dsn)
        main = make_url(settings.db_dsn)
        if (url.drivername not in ('mysql+pymysql', 'mysql') or not url.username or not url.database
                or url.username in ('root', main.username)):
            raise ValueError
        with readonly_engine(url.set(drivername='mysql+pymysql')).connect() as conn:
            check_grants(conn.exec_driver_sql('SHOW GRANTS').scalars(), url.database)
            conn.exec_driver_sql('SET SESSION MAX_EXECUTION_TIME=5000')
            conn.exec_driver_sql('START TRANSACTION READ ONLY')
            return result(conn.execution_options(no_parameters=True).exec_driver_sql(sql))
    except (ValueError, ArgumentError):
        raise AppError('QUERY_UNAVAILABLE', 503, '未配置独立只读查询账号') from None
    except DBAPIError as exc:
        code = exc.orig.args[0] if exc.orig.args else None
        if code in (3024, 1317):
            raise AppError('QUERY_TIMEOUT', 504, '查询执行超时') from None
        if code in (1054, 1064, 1052, 1055):
            raise AppError('QUERY_REJECTED', 403, '字段或查询结构不符合数据库要求') from None
        raise AppError('QUERY_UNAVAILABLE', 503, '只读数据库无法完成查询') from None
