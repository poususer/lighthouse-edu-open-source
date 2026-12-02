from sqlalchemy import (JSON, BigInteger, Column, DateTime, Integer, MetaData, Numeric,
                        String, Table, Text, false, func, select)

from app.core import audit
from app.modules.lead.repository import sys_user

metadata = MetaData()
PK = BigInteger().with_variant(Integer, "sqlite")
source = Table(
    "customer_source", metadata, Column("id", PK, primary_key=True), Column("source_type", String),
    Column("raw_content", Text), Column("file_url", String), Column("file_name", String),
    Column("parse_status", String), Column("parse_result", JSON), Column("parse_error", Text),
    Column("operator_id", BigInteger),
)
profile = Table(
    "customer_profile", metadata, Column("id", PK, primary_key=True), Column("source_id", BigInteger),
    Column("customer_name", String), Column("contact_info", String), Column("background_info", JSON),
    Column("match_result", String), Column("matched_product", String), Column("match_score", Numeric(5, 2)),
    Column("match_reason", Text), Column("recommended_programs", JSON), Column("evaluator_id", BigInteger),
    Column("create_time", DateTime),
)
rule = Table(
    "profile_rule", metadata, Column("id", PK, primary_key=True), Column("product_line", String),
    Column("rule_name", String), Column("rule_content", JSON), Column("priority", Integer),
    Column("status", Integer),
)


def start(db, values):
    result = audit.insert_row(db, source, {**values, "parse_status": "processing"})
    db.commit()
    return result.inserted_primary_key[0]


def failed(db, source_id, reason):
    db.rollback()
    audit.update_rows(
        db,
        source,
        source.c.id == source_id,
        {"parse_status": "failed", "parse_error": reason},
    )
    db.commit()


def active_rules(db, product_line):
    stmt = select(rule).where(rule.c.status == 1)
    if product_line is not None:
        stmt = stmt.where(rule.c.product_line == product_line)
    return db.execute(stmt).mappings().all()


def complete(db, source_id, fields, judgment, evaluator, now):
    # Keep the full decision inputs and scores stable even if rules later change.
    snapshot = {
        "fields": fields,
        **{
            key: judgment.get(key)
            for key in (
                "matched_rules",
                "rule_score",
                "llm_score",
                "llm_confidence",
                "decision_source",
                "requires_human_review",
                "evidence",
                "risks",
                "candidates",
            )
        },
    }
    audit.update_rows(
        db,
        source,
        source.c.id == source_id,
        {"parse_status": "success", "parse_result": snapshot},
    )
    values = {
        key: value
        for key, value in judgment.items()
        if key
        in {
            "match_result",
            "matched_product",
            "match_score",
            "match_reason",
            "recommended_programs",
        }
    }
    result = audit.insert_row(
        db,
        profile,
        {
            **values,
            "source_id": source_id,
            "background_info": fields,
            "customer_name": fields["customer_name"],
            "contact_info": fields["contact_info"],
            "evaluator_id": evaluator,
            "create_time": now,
        },
    )
    db.commit()
    return result.inserted_primary_key[0]


def scope(user):
    if user.role_code == "admin":
        return []
    if user.role_code == "manager":
        if not user.department:
            return [false()]
        employees = select(sys_user.c.id).where(sys_user.c.department == user.department,
                                                sys_user.c.user_type == 'employee')
        return [profile.c.evaluator_id.in_(employees)]
    return [profile.c.evaluator_id == user.id]


def rows():
    return select(profile, source.c.parse_result).select_from(
        profile.outerjoin(source, source.c.id == profile.c.source_id))


def one(db, user, profile_id):
    return db.execute(rows().where(profile.c.id == profile_id, *scope(user))).mappings().one_or_none()


def one_for_lead(db, profile_id):
    """线索详情查看研判时使用：权限由线索可见范围决定，不再按研判人过滤。"""
    return db.execute(rows().where(profile.c.id == profile_id)).mappings().one_or_none()


def exists(db, profile_id):
    return db.scalar(select(profile.c.id).where(profile.c.id == profile_id)) is not None


def page(db, user, result, product, page, size):
    conditions = scope(user)
    if result is not None:
        conditions.append(profile.c.match_result == result)
    if product is not None:
        conditions.append(profile.c.matched_product == product)
    total = db.scalar(select(func.count()).select_from(profile).where(*conditions))
    stmt = rows().where(*conditions).order_by(profile.c.create_time.desc(), profile.c.id.desc())
    return total, db.execute(stmt.offset((page - 1) * size).limit(size)).mappings().all()
