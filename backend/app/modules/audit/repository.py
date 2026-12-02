from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.models import audit_change, audit_log


def count_logs(db: Session, conditions: list) -> int:
    return int(
        db.execute(select(func.count()).select_from(audit_log).where(*conditions)).scalar_one()
    )


def list_logs(
    db: Session,
    conditions: list,
    offset: int,
    limit: int,
):
    stmt = (
        select(audit_log)
        .where(*conditions)
        .order_by(audit_log.c.create_time.desc(), audit_log.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def list_changes(db: Session, audit_ids: list[int]):
    if not audit_ids:
        return []
    stmt = (
        select(audit_change)
        .where(audit_change.c.audit_id.in_(audit_ids))
        .order_by(audit_change.c.audit_id, audit_change.c.id)
    )
    return db.execute(stmt).mappings().all()
