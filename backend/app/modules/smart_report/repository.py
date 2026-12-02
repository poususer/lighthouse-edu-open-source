from datetime import date, datetime, time, timedelta

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.orm import Session

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

report_generation = Table(
    "report_generation",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("report_type", String(32)),
    Column("report_title", String(255)),
    Column("report_content", JSON),
    Column("report_html", Text),
    Column("period_start", Date),
    Column("period_end", Date),
    Column("generated_by", BigInteger),
    Column("status", String(16)),
    Column("error_message", Text),
    Column("create_time", DateTime),
)

sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("real_name", String(64)),
    Column("user_type", String(16)),
    Column("department", String(128)),
    Column("status", String(16)),
)

crm_lead = Table(
    "crm_lead",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("customer_name", String(64)),
    Column("gender", String(4)),
    Column("age", Integer),
    Column("education_level", String(64)),
    Column("intended_country", String(128)),
    Column("intended_major", String(128)),
    Column("customer_profile_id", BigInteger),
    Column("source_channel", String(64)),
    Column("status", String(16)),
    Column("owner_employee_id", BigInteger),
    Column("last_contact_time", DateTime),
    Column("lost_reason", String(255)),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

crm_follow_up = Table(
    "crm_follow_up",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("lead_id", BigInteger),
    Column("employee_id", BigInteger),
    Column("follow_type", String(16)),
    Column("content", Text),
    Column("next_plan", String(255)),
    Column("create_time", DateTime),
)

customer_profile = Table(
    "customer_profile",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("customer_name", String(64)),
    Column("contact_info", String(128)),
    Column("background_info", JSON),
    Column("match_result", String(16)),
    Column("matched_product", String(128)),
    Column("match_score", Numeric(5, 2)),
    Column("match_reason", Text),
    Column("create_time", DateTime),
)

employee_daily_report = Table(
    "employee_daily_report",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("employee_id", BigInteger),
    Column("report_date", Date),
    Column("content", Text),
    Column("key_progress", JSON),
    Column("risks", JSON),
    Column("next_plan", Text),
    Column("status", String(16)),
    Column("create_time", DateTime),
)

student_psych_record = Table(
    "student_psych_record",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger),
    Column("emotion_tag", String(64)),
    Column("emotion_score", Integer),
    Column("record_date", Date),
    Column("create_time", DateTime),
)

student_psych_alert = Table(
    "student_psych_alert",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger),
    Column("trigger_reason", Text),
    Column("risk_level", String(16)),
    Column("status", String(16)),
    Column("resolved_time", DateTime),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

student_feedback_ticket = Table(
    "student_feedback_ticket",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger),
    Column("ticket_type", String(16)),
    Column("category", String(64)),
    Column("title", String(255)),
    Column("content", Text),
    Column("status", String(16)),
    Column("priority", String(16)),
    Column("assignee_id", BigInteger),
    Column("solution", Text),
    Column("satisfaction", Integer),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)


def create_report(db: Session, values: dict) -> int:
    result = db.execute(insert(report_generation).values(**values))
    db.commit()
    return result.inserted_primary_key[0]


def update_report(db: Session, report_id: int, values: dict) -> None:
    db.execute(
        update(report_generation).where(report_generation.c.id == report_id).values(**values)
    )
    db.commit()


def get_report(db: Session, report_id: int) -> dict | None:
    row = db.execute(
        select(report_generation).where(report_generation.c.id == report_id)
    ).first()
    return dict(row._mapping) if row else None


def list_reports(
    db: Session, report_type: str | None, offset: int, limit: int,
) -> tuple[int, list[dict]]:
    conditions = []
    if report_type is not None:
        conditions.append(report_generation.c.report_type == report_type)
    total = db.execute(
        select(func.count()).select_from(report_generation).where(*conditions)
    ).scalar_one()
    rows = db.execute(
        select(report_generation)
        .where(*conditions)
        .order_by(report_generation.c.create_time.desc(), report_generation.c.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return total, [dict(row._mapping) for row in rows]


def generators_by_id(db: Session, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = db.execute(
        select(sys_user.c.id, sys_user.c.real_name).where(sys_user.c.id.in_(ids))
    ).all()
    return {row.id: row.real_name for row in rows}


def active_employees(db: Session, department: str | None) -> list[dict]:
    conditions = [
        sys_user.c.user_type == "employee",
        sys_user.c.status == "normal",
    ]
    if department:
        conditions.append(sys_user.c.department == department)
    rows = db.execute(
        select(sys_user.c.id, sys_user.c.real_name, sys_user.c.department)
        .where(*conditions)
        .order_by(sys_user.c.id)
    ).all()
    return [dict(row._mapping) for row in rows]


def leads_created(db: Session, start: date, end: date) -> list[dict]:
    lo, hi = _window(start, end)
    rows = db.execute(
        select(crm_lead).where(crm_lead.c.create_time >= lo, crm_lead.c.create_time < hi)
    ).all()
    return [dict(row._mapping) for row in rows]


def leads_by_status(db: Session, status: str) -> list[dict]:
    rows = db.execute(select(crm_lead).where(crm_lead.c.status == status)).all()
    return [dict(row._mapping) for row in rows]


def follow_ups_between(db: Session, start: date, end: date, lead_ids: list[int]) -> list[dict]:
    if not lead_ids:
        return []
    lo, hi = _window(start, end)
    rows = db.execute(
        select(crm_follow_up).where(
            crm_follow_up.c.lead_id.in_(lead_ids),
            crm_follow_up.c.create_time >= lo,
            crm_follow_up.c.create_time < hi,
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def profiles_by_ids(db: Session, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    rows = db.execute(
        select(customer_profile).where(customer_profile.c.id.in_(ids))
    ).all()
    return [dict(row._mapping) for row in rows]


def daily_reports_between(db: Session, start: date, end: date) -> list[dict]:
    rows = db.execute(
        select(employee_daily_report).where(
            employee_daily_report.c.report_date >= start,
            employee_daily_report.c.report_date <= end,
            employee_daily_report.c.status == "submitted",
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def psych_records_between(db: Session, start: date, end: date) -> list[dict]:
    rows = db.execute(
        select(student_psych_record).where(
            student_psych_record.c.record_date >= start,
            student_psych_record.c.record_date <= end,
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def psych_alerts_between(db: Session, start: date, end: date) -> list[dict]:
    lo, hi = _window(start, end)
    rows = db.execute(
        select(student_psych_alert).where(
            student_psych_alert.c.create_time >= lo,
            student_psych_alert.c.create_time < hi,
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def open_psych_alerts(db: Session) -> list[dict]:
    rows = db.execute(
        select(student_psych_alert).where(
            student_psych_alert.c.status.in_(("pending", "following")),
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def tickets_between(db: Session, start: date, end: date) -> list[dict]:
    lo, hi = _window(start, end)
    rows = db.execute(
        select(student_feedback_ticket).where(
            student_feedback_ticket.c.create_time >= lo,
            student_feedback_ticket.c.create_time < hi,
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def open_tickets(db: Session) -> list[dict]:
    rows = db.execute(
        select(student_feedback_ticket).where(
            student_feedback_ticket.c.status.in_(("pending", "processing")),
        )
    ).all()
    return [dict(row._mapping) for row in rows]


def students_by_id(db: Session, ids: list[int]) -> dict[int, str]:
    """student_info has no name column; label students by user name when present."""
    if not ids:
        return {}
    from app.modules.student_service.repository import student_info

    rows = db.execute(
        select(student_info.c.id, sys_user.c.real_name)
        .join(sys_user, sys_user.c.id == student_info.c.user_id, isouter=True)
        .where(student_info.c.id.in_(ids))
    ).all()
    return {row.id: (row.real_name or f"学生#{row.id}") for row in rows}
