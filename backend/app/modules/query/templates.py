from datetime import date, timedelta
import re

from sqlalchemy import text

from app.core.errors import AppError
from app.modules.query.schemas import Parameter, QueryTemplate

STAFF = ('admin', 'manager', 'employee', 'team_leader')


def definition(key, name, description, params, sql):
    schema = QueryTemplate(query_key=key, name=name, description=description,
                           params=[Parameter(name=n, type=t) for n, t in params])
    return schema, text(sql)


# All identity and department binds are supplied by the server.
TEMPLATES = dict([
    ('lead_funnel', definition('lead_funnel', '线索漏斗', '按状态统计指定日期范围内的线索',
        [('date_from', 'date'), ('date_to', 'date')], """
        SELECT l.status, COUNT(*) AS lead_count FROM crm_lead l
        WHERE l.create_time >= :start AND l.create_time < :end AND
          (:role = 'admin' OR l.owner_employee_id = :uid OR (:role = 'manager' AND
           l.owner_employee_id IN (SELECT id FROM sys_user WHERE department = :dept AND user_type = 'employee')))
        GROUP BY l.status ORDER BY l.status""")),
    ('event_registrations', definition('event_registrations', '活动报名统计', '按活动开始月份统计报名、到场与取消',
        [('month', 'string')], """
        SELECT e.id, e.event_name, COUNT(r.id) AS registrations,
               COUNT(CASE WHEN r.status='attended' THEN 1 END) AS attended,
               COUNT(CASE WHEN r.status='cancelled' THEN 1 END) AS cancelled
        FROM event_lecture e LEFT JOIN event_registration r ON r.event_id=e.id
        WHERE e.start_time >= :start AND e.start_time < :end AND
          (:role = 'admin' OR e.organizer_id = :uid OR (:role = 'manager' AND
           e.organizer_id IN (SELECT id FROM sys_user WHERE department = :dept AND user_type = 'employee')))
        GROUP BY e.id, e.event_name ORDER BY e.id""")),
    ('report_completion', definition('report_completion', '日报提交情况', '统计可见员工当日的应交、已交和未交人数',
        [('date', 'date')], """
        SELECT u.department, COUNT(*) AS expected, COUNT(r.id) AS submitted,
               COUNT(*)-COUNT(r.id) AS pending
        FROM sys_user u LEFT JOIN employee_daily_report r ON r.employee_id=u.id
            AND r.report_date=:day AND r.status='submitted'
        WHERE u.user_type='employee' AND u.status='normal' AND
          (:role='admin' OR u.id=:uid OR (:role='manager' AND u.department=:dept))
        GROUP BY u.department ORDER BY u.department""")),
    ('course_catalog', definition('course_catalog', '在架课程', '显示已上架课程的名称、类别、价格和周期', [], """
        SELECT project_name, category, price, duration FROM course_project WHERE status=1 ORDER BY id""")),
    ('psych_risk', definition('psych_risk', '心理风险分布', '按 ISO 周和风险等级统计可见预警数量',
        [('week', 'string')], """
        SELECT a.risk_level, COUNT(*) AS alert_count FROM student_psych_alert a
        JOIN student_info s ON s.id=a.student_id WHERE a.create_time>=:start AND a.create_time<:end
          AND (:role='admin' OR s.class_teacher_id IN
               (SELECT id FROM sys_user WHERE department=:dept AND user_type='employee'))
        GROUP BY a.risk_level ORDER BY a.risk_level""")),
])


def available(key, user):
    return user.role_code in STAFF and (key != 'psych_risk' or user.role_code in ('admin', 'manager'))


def bindings(schema, params, user):
    if set(params) != {param.name for param in schema.params}:
        raise AppError('INVALID_REQUEST', 400, '模板参数缺失或包含未定义的参数')
    values = {'role': user.role_code, 'uid': user.id, 'dept': user.department or None}
    try:
        if schema.query_key == 'lead_funnel':
            start, last = (date.fromisoformat(params[k]) for k in ('date_from', 'date_to'))
            if last < start:
                raise ValueError
            values.update(start=start, end=last + timedelta(days=1))
        elif schema.query_key == 'report_completion':
            values['day'] = date.fromisoformat(params['date'])
        elif schema.query_key == 'event_registrations':
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}', params['month']):
                raise ValueError
            start = date.fromisoformat(params['month']+'-01')
            values.update(start=start, end=(start + timedelta(days=32)).replace(day=1))
        elif schema.query_key == 'psych_risk':
            match = re.fullmatch(r'([0-9]{4})-W([0-9]{2})', params['week'])
            if not match:
                raise ValueError
            start = date.fromisocalendar(int(match[1]), int(match[2]), 1)
            values.update(start=start, end=start + timedelta(days=7))
    except (ValueError, TypeError, OverflowError):
        raise AppError('INVALID_REQUEST', 400, '日期、月份或 ISO 周参数无效') from None
    return values
