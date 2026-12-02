"""Validate a small MySQL SELECT grammar and render only the validated tree."""
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.core.errors import AppError

TABLES = frozenset('crm_lead crm_follow_up course_project event_lecture event_registration '
                   'employee_daily_report student_info student_score application_progress '
                   'student_feedback_ticket student_admin_service academic_deadline sys_organization'.split())
TABLE_SCHEMA = {
    'crm_lead': ('id', 'customer_name', 'contact_info', 'gender', 'age', 'education_level',
                 'intended_country', 'intended_major', 'background_info', 'customer_profile_id',
                 'source_channel', 'status', 'owner_employee_id', 'last_contact_time', 'lost_reason',
                 'remark', 'create_time', 'update_time'),
    'crm_follow_up': ('id', 'lead_id', 'employee_id', 'follow_type', 'content', 'next_plan', 'create_time'),
    'course_project': ('id', 'project_name', 'category', 'description', 'target_audience', 'price',
                       'duration', 'tags', 'status', 'create_time', 'update_time'),
    'event_lecture': ('id', 'event_name', 'event_type', 'description', 'start_time', 'end_time', 'location',
                      'max_participants', 'current_participants', 'organizer_id', 'status', 'create_time',
                      'update_time'),
    'event_registration': ('id', 'event_id', 'user_id', 'customer_name', 'contact_info', 'status',
                           'remark', 'create_time'),
    'employee_daily_report': ('id', 'employee_id', 'report_date', 'raw_content', 'content', 'key_progress',
                              'risks', 'next_plan', 'status', 'create_time'),
    'student_info': ('id', 'user_id', 'student_no', 'school', 'major', 'grade', 'abroad_country',
                     'class_teacher_id', 'enroll_date', 'status', 'create_time', 'update_time'),
    'student_score': ('id', 'student_id', 'course_name', 'score', 'semester', 'credit', 'recorded_by',
                      'create_time'),
    'application_progress': ('id', 'student_id', 'target_school', 'target_major', 'stage',
                             'progress_detail', 'deadline', 'next_action', 'handler_id', 'create_time',
                             'update_time'),
    'student_feedback_ticket': ('id', 'student_id', 'ticket_type', 'category', 'title', 'content', 'detail',
                                'status', 'priority', 'assignee_id', 'solution', 'satisfaction',
                                'is_notified', 'create_time', 'update_time'),
    'student_admin_service': ('id', 'student_id', 'service_type', 'leave_type', 'start_time', 'end_time',
                              'reason', 'attachment_url', 'status', 'approver_id', 'approval_comment',
                              'approval_time', 'related_academic_id', 'create_time', 'update_time'),
    'academic_deadline': ('id', 'student_id', 'deadline_type', 'title', 'description', 'deadline',
                          'reminder_enabled', 'reminder_days', 'status', 'create_time', 'update_time'),
    'sys_organization': ('id', 'org_name', 'parent_id', 'org_level', 'manager_id', 'sort_order', 'status',
                         'create_time', 'update_time'),
}
# Explicit grammar prevents new parser features or unknown functions from becoming executable.
NODES = set('Select Union From Join Table TableAlias Column Identifier Star Alias Literal Null Boolean '
            'Where Group Having Order Ordered Limit Offset Distinct Paren Subquery And Or Not EQ NEQ '
            'GT GTE LT LTE Is In Between Like Add Sub Mul Div Count Min Max Avg Sum VarPop '
            'Case If Coalesce'.split())
SCOPES = {
    'crm_lead': 'owner_employee_id IN ({ids})',
    'crm_follow_up': 'lead_id IN (SELECT id FROM crm_lead WHERE owner_employee_id IN ({ids}))',
    'event_lecture': 'organizer_id IN ({ids})',
    'event_registration': 'event_id IN (SELECT id FROM event_lecture WHERE organizer_id IN ({ids}))',
    'employee_daily_report': 'employee_id IN ({ids})',
    'student_info': 'class_teacher_id IN ({ids})',
    **{name: 'student_id IN (SELECT id FROM student_info WHERE class_teacher_id IN ({ids}))'
       for name in ('student_score', 'application_progress', 'student_feedback_ticket',
                    'student_admin_service', 'academic_deadline')},
}


def reject(reason):
    raise AppError('QUERY_REJECTED', 403, reason)


def _validate_columns(tree, tables):
    aliases = {node.alias.lower() for node in tree.find_all(exp.Alias)}
    table_aliases = {
        table.alias_or_name.lower(): table.name.lower()
        for table in tree.find_all(exp.Table)
    }
    visible = {
        column
        for table in tables
        for column in TABLE_SCHEMA[table]
    }
    for column in tree.find_all(exp.Column):
        name = column.name.lower()
        if not name or name == '*':
            continue
        if name in aliases:
            continue
        qualifier = (column.table or '').lower()
        if qualifier:
            table = table_aliases.get(qualifier)
            if table is not None and name not in TABLE_SCHEMA[table]:
                reject('查询涉及未开放字段：' + table + '.' + name[:64])
            continue
        if name not in visible:
            reject('查询涉及未开放字段：' + name[:64])


def validate(sql, allowed_tables=None):
    if not sql.strip() or len(sql.encode()) > 16000:
        reject('生成的 SQL 为空或过长')
    if any(marker in sql for marker in ('/*', '*/', '--', '#', chr(0))):
        reject('查询不接受注释或控制字符')
    try:
        statements = sqlglot.parse(sql, dialect='mysql')
    except (SqlglotError, RecursionError):
        reject('无法解析 MySQL 查询')
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.Union)):
        reject('只允许一条 SELECT 或 UNION 查询')
    tree = statements[0]
    tables = frozenset(allowed_tables) if allowed_tables is not None else TABLES
    if not tables or not tables <= TABLES:
        reject('查询所需的表不在本次授权范围内')
    for node in tree.walk():
        if node.comments:
            reject('查询不接受注释')
        if type(node).__name__ not in NODES:
            reject('查询包含未开放的语法或函数')
        if isinstance(node, exp.Subquery) and not isinstance(node.this, (exp.Select, exp.Union)):
            reject('子查询必须是 SELECT')
        if isinstance(node, exp.Table):
            if node.db or node.catalog or node.name.lower() not in tables:
                reject('查询涉及未开放的表：' + node.name[:64])
            node.set('this', exp.to_identifier(node.name.lower()))
        if isinstance(node, exp.Identifier) and not re.fullmatch(r'\w+', node.name):
            reject('不支持该标识符')
        if isinstance(node, exp.Column) and (node.db or node.catalog):
            reject('不允许跨库字段')
        if isinstance(node, exp.Literal):
            if node.is_string:
                if any(c in node.this for c in (chr(39), chr(92), chr(0))):
                    reject('字符串包含不支持的转义')
            elif not re.fullmatch(r'[0-9]+(?:[.][0-9]+)?', node.this):
                reject('不支持的数值字面量')
        if isinstance(node, exp.Select) and (node.args.get('kind') or node.args.get('operation_modifiers')):
            reject('不支持的 SELECT 修饰符')
        if isinstance(node, exp.Union) and not all(isinstance(branch, (exp.Select, exp.Union))
                                                   for branch in (node.this, node.expression)):
            reject('UNION 分支必须是 SELECT')
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            reject('明细查询必须显式列出开放字段，不接受 SELECT *')
        if isinstance(node, (exp.Limit, exp.Offset)):
            n = node.expression
            if not isinstance(n, exp.Literal) or n.is_string or not n.this.isdigit() or len(n.this) > 10:
                reject('分页必须使用非负整数')
    if not next(tree.find_all(exp.Table), None):
        reject('查询必须读取开放的业务表')
    _validate_columns(tree, tables)
    limit = tree.args.get('limit')
    if limit is None or int(limit.expression.this) > 200:
        tree = tree.limit(200)
    return tree


def executable(tree, employee_ids=None):
    if employee_ids is not None:
        # Only server-resolved integer IDs and fixed table/filter definitions enter the derived tables.
        ids = ','.join(str(int(uid)) for uid in employee_ids) or 'NULL'
        for table in list(tree.find_all(exp.Table)):
            name = table.name.lower()
            if name not in SCOPES:
                continue
            scope = SCOPES[name].format(ids=ids)
            source = sqlglot.parse_one(f'SELECT * FROM {name} WHERE {scope}', dialect='mysql')
            table.replace(source.subquery(alias=table.alias_or_name))
    try:
        return tree.sql(dialect='mysql', identify=True)
    except (SqlglotError, RecursionError):
        reject('无法生成安全的 MySQL 查询')
