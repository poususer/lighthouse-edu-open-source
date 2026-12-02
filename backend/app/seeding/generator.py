from __future__ import annotations

import hashlib
import json
import random
import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import create_engine

from app.core.config import get_settings
from app.core.security import hash_password
from app.seeding.definitions import (
    COUNTRIES,
    COURSES,
    DEPARTMENTS,
    EDUCATION_LEVELS,
    EVENT_NAMES,
    GIVEN_CHARS,
    MAJORS,
    MATERIAL_TEMPLATES,
    SOURCE_CHANNELS,
    SURNAMES,
)

SEED_VERSION = "minimal-v1"
RNG = random.Random(20261202)
PROTECTED_TABLES = {
    "_data_migrations",
    "_schema_migrations",
    "profile_rule",
    "sys_role",
    "sys_user",
}


@dataclass(frozen=True)
class SeedResult:
    counts: dict[str, int]
    password: str


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _name() -> str:
    return RNG.choice(SURNAMES) + "".join(RNG.choice(GIVEN_CHARS) for _ in range(2))


def _insert(cursor, table: str, columns: list[str], values: tuple) -> int:
    names = ", ".join(f"`{column}`" for column in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.execute(f"INSERT INTO `{table}` ({names}) VALUES ({placeholders})", values)
    return int(cursor.lastrowid)


def _insert_many(cursor, table: str, columns: list[str], rows: list[tuple]) -> None:
    if not rows:
        return
    names = ", ".join(f"`{column}`" for column in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.executemany(f"INSERT INTO `{table}` ({names}) VALUES ({placeholders})", rows)


def _counts(cursor) -> dict[str, int]:
    tables = (
        "sys_user",
        "sys_organization",
        "student_info",
        "course_project",
        "event_lecture",
        "crm_lead",
        "employee_daily_report",
        "student_feedback_ticket",
    )
    counts = {}
    for table in tables:
        cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
        counts[table] = cursor.fetchone()[0]
    return counts


def _clear_generated_data(cursor) -> None:
    cursor.execute("SET FOREIGN_KEY_CHECKS=0")
    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'
        """
    )
    tables = [row[0] for row in cursor.fetchall()]
    for table in sorted(tables):
        if table not in PROTECTED_TABLES:
            cursor.execute(f"TRUNCATE TABLE `{table}`")
    cursor.execute("DELETE FROM sys_user WHERE user_type <> 'admin'")
    cursor.execute("DELETE FROM `_data_migrations` WHERE name LIKE 'seed:%'")
    cursor.execute("SET FOREIGN_KEY_CHECKS=1")


def generate_minimal(*, reset: bool = False, confirmed: bool = False) -> SeedResult:
    settings = get_settings()
    if not settings.db_dsn:
        raise RuntimeError("DB_DSN is required")

    password = settings.seed_default_password or secrets.token_urlsafe(12)
    if len(password) < 8:
        raise RuntimeError("SEED_DEFAULT_PASSWORD must contain at least 8 characters")

    password_hash = hash_password(password)
    engine = create_engine(settings.db_dsn, pool_pre_ping=True)
    raw = engine.raw_connection()
    cursor = raw.cursor()
    try:
        cursor.execute(
            "SELECT name FROM `_data_migrations` WHERE name LIKE 'seed:%' ORDER BY name"
        )
        markers = [row[0] for row in cursor.fetchall()]
        if markers and not reset:
            print(f"Seed data is already present: {', '.join(markers)}")
            return SeedResult(counts={}, password="")

        cursor.execute("SELECT COUNT(*) FROM sys_user WHERE user_type = 'admin'")
        if cursor.fetchone()[0] == 0:
            raise RuntimeError("Create the initial administrator before seeding business data")

        if reset:
            if not confirmed:
                raise RuntimeError("--reset requires --yes")
            print("Clearing existing business data as explicitly requested.", flush=True)
            _clear_generated_data(cursor)
        else:
            cursor.execute("SELECT COUNT(*) FROM sys_user WHERE user_type <> 'admin'")
            business_users = cursor.fetchone()[0]
            business_rows = 0
            for table in ("course_project", "crm_lead", "student_info", "event_lecture"):
                cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                business_rows += cursor.fetchone()[0]
            if business_users or business_rows:
                raise RuntimeError(
                    "Database already contains business users. "
                    "Use --reset --yes only when you intend to replace them."
                )

        roles = {}
        cursor.execute("SELECT role_code, id FROM sys_role WHERE status = 1")
        for role_code, role_id in cursor.fetchall():
            roles[role_code] = role_id
        for required in ("manager", "team_leader", "employee", "student"):
            if required not in roles:
                raise RuntimeError(f"Required role is missing: {required}")

        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        today = now.date()
        people_used: set[str] = set()

        def unique_name() -> str:
            while True:
                candidate = _name()
                if candidate not in people_used:
                    people_used.add(candidate)
                    return candidate

        def create_user(
            username: str,
            user_type: str,
            role_code: str,
            department: str,
            phone_offset: int,
        ) -> int:
            return _insert(
                cursor,
                "sys_user",
                [
                    "username",
                    "password_hash",
                    "real_name",
                    "user_type",
                    "role_id",
                    "department",
                    "contact_info",
                    "status",
                    "must_change_password",
                ],
                (
                    username,
                    password_hash,
                    unique_name(),
                    user_type,
                    roles[role_code],
                    department,
                    f"137{phone_offset:08d}",
                    "normal",
                    1,
                ),
            )

        manager_id = create_user("manager01", "employee", "manager", "客户发展中心", 10000001)
        leader_ids = [
            create_user(
                f"teacher{index:02d}",
                "employee",
                "team_leader",
                DEPARTMENTS[index - 1],
                11000000 + index,
            )
            for index in range(1, 4)
        ]
        employee_ids = [
            create_user(
                f"staff{index:02d}",
                "employee",
                "employee",
                DEPARTMENTS[(index - 1) % len(DEPARTMENTS)],
                12000000 + index,
            )
            for index in range(1, 9)
        ]
        student_user_ids = [
            create_user(
                f"student{index:02d}",
                "student",
                "student",
                "学生事务中心",
                13000000 + index,
            )
            for index in range(1, 25)
        ]

        root_org_id = _insert(
            cursor,
            "sys_organization",
            ["org_name", "parent_id", "org_level", "manager_id", "sort_order", "status"],
            ("灯塔国际教育集团", None, 1, manager_id, 1, 1),
        )
        for index, department in enumerate(["总经办", "客户发展中心", "学生事务中心", *DEPARTMENTS], start=1):
            _insert(
                cursor,
                "sys_organization",
                ["org_name", "parent_id", "org_level", "manager_id", "sort_order", "status"],
                (
                    department,
                    root_org_id,
                    2,
                    manager_id if department == "总经办" else RNG.choice(employee_ids),
                    index,
                    1,
                ),
            )

        student_profiles: list[dict] = []
        student_rows = []
        for index, user_id in enumerate(student_user_ids, start=1):
            profile = {
                "id": index,
                "user_id": user_id,
                "student_no": f"2026{index:05d}",
                "school": RNG.choice(["岭南大学", "华南理工大学", "广东工业大学", "广州大学"]),
                "major": MAJORS[index % len(MAJORS)],
                "country": COUNTRIES[index % len(COUNTRIES)],
                "teacher_id": leader_ids[index % len(leader_ids)],
            }
            student_profiles.append(profile)
            student_rows.append(
                (
                    user_id,
                    profile["student_no"],
                    profile["school"],
                    profile["major"],
                    "2026 级",
                    profile["country"],
                    profile["teacher_id"],
                    date.today() - timedelta(days=120 - index * 3),
                    "active",
                )
            )
        _insert_many(
            cursor,
            "student_info",
            [
                "user_id",
                "student_no",
                "school",
                "major",
                "grade",
                "abroad_country",
                "class_teacher_id",
                "enroll_date",
                "status",
            ],
            student_rows,
        )

        _insert_many(
            cursor,
            "course_project",
            ["project_name", "category", "description", "target_audience", "price", "duration", "tags", "status"],
            [(*course[:-1], _json(course[-1]), 1) for course in COURSES],
        )

        event_rows = []
        for index, event_name in enumerate(EVENT_NAMES):
            start = now + timedelta(days=(index - 2) * 7, hours=2 if index % 2 else 7)
            end = start + timedelta(hours=2)
            status = "ended" if end < now else "ongoing" if start <= now <= end else "upcoming"
            event_rows.append(
                (
                    event_name,
                    ["online", "offline", "hybrid"][index % 3],
                    "围绕申请路径、材料准备、时间安排和签证事项提供集中讲解与现场答疑。",
                    start,
                    end,
                    "线上会议室" if index % 3 == 0 else "天河区粤教国际大厦 3 楼报告厅",
                    100,
                    0,
                    RNG.choice(employee_ids),
                    status,
                    f"EV{today:%y%m%d}{index + 1:02d}",
                    1 if status != "ended" else 0,
                )
            )
        _insert_many(
            cursor,
            "event_lecture",
            [
                "event_name",
                "event_type",
                "description",
                "start_time",
                "end_time",
                "location",
                "max_participants",
                "current_participants",
                "organizer_id",
                "status",
                "checkin_code",
                "checkin_enabled",
            ],
            event_rows,
        )
        cursor.execute("SELECT id FROM event_lecture ORDER BY id")
        event_ids = [row[0] for row in cursor.fetchall()]
        registration_rows = []
        for index, event_id in enumerate(event_ids):
            registration_rows.append(
                (
                    event_id,
                    student_user_ids[index * 2 % len(student_user_ids)],
                    None,
                    None,
                    "registered",
                    None,
                    hashlib.sha256(f"student-{index}".encode()).hexdigest(),
                )
            )
            registration_rows.append(
                (
                    event_id,
                    None,
                    f"访客{index + 1:02d}",
                    f"136{14000000 + index:08d}",
                    "registered",
                    None,
                    hashlib.sha256(f"visitor-{index}".encode()).hexdigest(),
                )
            )
        _insert_many(
            cursor,
            "event_registration",
            ["event_id", "user_id", "customer_name", "contact_info", "status", "remark", "contact_hash"],
            registration_rows,
        )

        profile_ids = []
        profile_rows = []
        for index in range(12):
            country = COUNTRIES[index % len(COUNTRIES)]
            score = 70 + (index * 7) % 27
            profile_rows.append(
                (
                    f"客户{index + 1:02d}",
                    f"135{15000000 + index:08d}",
                    _json(
                        {
                            "education": EDUCATION_LEVELS[index % len(EDUCATION_LEVELS)],
                            "intended_country": country,
                            "language": RNG.choice(["IELTS 6.0", "IELTS 6.5", "德语 B1", "日语 N2"]),
                        }
                    ),
                    "matched" if score >= 80 else "partial",
                    f"{country}升学规划",
                    score,
                    "结合学历、语言与职业方向完成综合评估。",
                    _json([COURSES[index % len(COURSES)][0]]),
                    RNG.choice(employee_ids),
                    now - timedelta(days=30 - index),
                    now - timedelta(days=30 - index),
                )
            )
        for row in profile_rows:
            profile_ids.append(
                _insert(
                    cursor,
                    "customer_profile",
                    [
                        "customer_name",
                        "contact_info",
                        "background_info",
                        "match_result",
                        "matched_product",
                        "match_score",
                        "match_reason",
                        "recommended_programs",
                        "evaluator_id",
                        "create_time",
                        "update_time",
                    ],
                    row,
                )
            )

        lead_ids = []
        statuses = ["new", "qualified", "contacting", "signed", "lost"]
        for index in range(36):
            status = statuses[index % len(statuses)]
            owner = None if index % 7 == 0 else employee_ids[index % len(employee_ids)]
            created = now - timedelta(days=45 - index)
            contact = f"134{16000000 + index:08d}"
            profile_id = profile_ids[index] if index < len(profile_ids) else None
            student_id = student_profiles[index]["id"] if status == "signed" and index < 12 else None
            lead_ids.append(
                _insert(
                    cursor,
                    "crm_lead",
                    [
                        "customer_name",
                        "contact_info",
                        "gender",
                        "age",
                        "education_level",
                        "intended_country",
                        "intended_major",
                        "background_info",
                        "customer_profile_id",
                        "source_channel",
                        "status",
                        "owner_employee_id",
                        "pool_since",
                        "last_contact_time",
                        "lost_reason",
                        "remark",
                        "student_id",
                        "create_time",
                        "update_time",
                    ],
                    (
                        f"客户{index + 1:02d}",
                        contact,
                        ["M", "F", "U"][index % 3],
                        18 + index % 15,
                        EDUCATION_LEVELS[index % len(EDUCATION_LEVELS)],
                        COUNTRIES[index % len(COUNTRIES)],
                        MAJORS[index % len(MAJORS)],
                        "关注申请周期、费用与毕业后发展方向。",
                        profile_id,
                        SOURCE_CHANNELS[index % len(SOURCE_CHANNELS)],
                        status,
                        owner,
                        created if owner is None else None,
                        created + timedelta(days=2) if owner else None,
                        "预算与时间安排暂不匹配" if status == "lost" else None,
                        "最近一次沟通后等待客户反馈。" if owner else "待认领并安排首次联系。",
                        student_id,
                        created,
                        created + timedelta(days=2),
                    ),
                )
            )

        follow_up_rows = []
        for index, lead_id in enumerate(lead_ids[:20]):
            follow_up_rows.append(
                (
                    lead_id,
                    employee_ids[index % len(employee_ids)],
                    ["phone", "wechat", "meeting", "email"][index % 4],
                    "确认申请方向与近期可准备的材料。",
                    "发送院校与时间规划清单。",
                    now - timedelta(days=30 - index),
                )
            )
        _insert_many(
            cursor,
            "crm_follow_up",
            ["lead_id", "employee_id", "follow_type", "content", "next_plan", "create_time"],
            follow_up_rows,
        )

        application_ids = []
        application_rows = []
        for index, student in enumerate(student_profiles):
            for offset in range(2):
                stage = ["document_prep", "submitted", "under_review", "offer_received"][
                    (index + offset) % 4
                ]
                application_rows.append(
                    (
                        student["id"],
                        f"{student['country']}目标院校{offset + 1}",
                        student["major"],
                        stage,
                        "材料整理与院校沟通按计划推进。",
                        today + timedelta(days=25 + index + offset * 10),
                        "核对下一项申请材料",
                        RNG.choice(employee_ids),
                    )
                )
        for row in application_rows:
            application_ids.append(
                _insert(
                    cursor,
                    "application_progress",
                    [
                        "student_id",
                        "target_school",
                        "target_major",
                        "stage",
                        "progress_detail",
                        "deadline",
                        "next_action",
                        "handler_id",
                    ],
                    row,
                )
            )

        material_template_ids = []
        for name, description, items in MATERIAL_TEMPLATES:
            template_id = _insert(
                cursor,
                "material_template",
                ["name", "description", "creator_id", "status"],
                (name, description, manager_id, "active"),
            )
            material_template_ids.append(template_id)
            _insert_many(
                cursor,
                "material_template_item",
                ["template_id", "name", "description", "required", "format_hint", "sort_order"],
                [
                    (template_id, item_name, f"{item_name}材料要求", required, hint, order)
                    for order, (item_name, required, hint) in enumerate(items, start=1)
                ],
            )

        deadline_template_id = _insert(
            cursor,
            "deadline_template",
            ["name", "description", "creator_id", "status"],
            ("研究生申请节点", "按申请阶段安排的通用时间节点", manager_id, "active"),
        )
        _insert_many(
            cursor,
            "deadline_template_item",
            [
                "template_id",
                "title",
                "deadline_type",
                "description",
                "offset_days",
                "reminder_enabled",
                "reminder_days",
                "sort_order",
            ],
            [
                (
                    deadline_template_id,
                    "提交院校申请",
                    "application",
                    "确认院校与专业并完成申请提交。",
                    30,
                    1,
                    _json([7, 3, 1]),
                    1,
                ),
                (
                    deadline_template_id,
                    "准备签证材料",
                    "visa",
                    "核对护照、录取通知与资金证明。",
                    60,
                    1,
                    _json([14, 7, 3]),
                    2,
                ),
            ],
        )

        material_rows = []
        for index, student in enumerate(student_profiles):
            template_id = material_template_ids[index % len(material_template_ids)]
            material_rows.extend(
                [
                    (
                        student["id"],
                        application_ids[index * 2],
                        "个人简历",
                        "完整填写教育与实践经历",
                        1,
                        "pending",
                        None,
                        None,
                        student["user_id"],
                        template_id,
                    ),
                    (
                        student["id"],
                        application_ids[index * 2],
                        "成绩单",
                        "提供学校盖章的完整成绩单",
                        1,
                        "pending",
                        None,
                        None,
                        student["user_id"],
                        template_id,
                    ),
                ]
            )
        _insert_many(
            cursor,
            "student_material",
            [
                "student_id",
                "progress_id",
                "name",
                "description",
                "required",
                "status",
                "file_id",
                "reviewer_id",
                "creator_id",
                "template_id",
            ],
            material_rows,
        )

        score_rows = []
        for index, student in enumerate(student_profiles):
            for semester in ("2025-2026-2", "2026-2027-1"):
                for course_name, credit in (
                    ("学术英语", 4.0),
                    ("专业基础", 4.0),
                    ("跨文化沟通", 2.0),
                ):
                    score_rows.append(
                        (
                            student["id"],
                            course_name,
                            70 + (index * 5 + len(course_name)) % 27,
                            semester,
                            credit,
                            student["teacher_id"],
                            now - timedelta(days=60),
                        )
                    )
        _insert_many(
            cursor,
            "student_score",
            ["student_id", "course_name", "score", "semester", "credit", "recorded_by", "create_time"],
            score_rows,
        )

        leave_rows = []
        for index in range(16):
            student = student_profiles[index % len(student_profiles)]
            start = now + timedelta(days=index % 8, hours=1)
            leave_rows.append(
                (
                    student["id"],
                    "leave",
                    ["sick", "personal", "emergency"][index % 3],
                    start,
                    start + timedelta(hours=6),
                    "身体不适，需要休息并按时复诊。"
                    if index % 3 == 0
                    else "处理个人事务，已提前安排课程。",
                    None,
                    ["pending", "approved", "rejected"][index % 3],
                    student["teacher_id"],
                    "已核对请假时段。" if index % 3 else None,
                    start - timedelta(hours=2) if index % 3 else None,
                )
            )
        _insert_many(
            cursor,
            "student_admin_service",
            [
                "student_id",
                "service_type",
                "leave_type",
                "start_time",
                "end_time",
                "reason",
                "attachment_url",
                "status",
                "approver_id",
                "approval_comment",
                "approval_time",
            ],
            leave_rows,
        )

        feedback_rows = []
        for index in range(12):
            student = student_profiles[index]
            feedback_rows.append(
                (
                    student["id"],
                    ["complaint", "suggestion", "consult"][index % 3],
                    ["院校申请", "签证办理", "生活服务", "课程安排"][index % 4],
                    f"服务事项跟进{index + 1:02d}",
                    "希望进一步确认当前进度与后续安排。",
                    ["pending", "processing", "resolved"][index % 3],
                    ["low", "medium", "high"][index % 3],
                    RNG.choice(employee_ids),
                    "已同步处理计划。" if index % 3 == 2 else None,
                    4 if index % 3 == 2 else None,
                    1 if index % 3 == 2 else 0,
                    now - timedelta(days=15 - index),
                    now - timedelta(days=2 if index > 2 else 0),
                )
            )
        _insert_many(
            cursor,
            "student_feedback_ticket",
            [
                "student_id",
                "ticket_type",
                "category",
                "title",
                "content",
                "status",
                "priority",
                "assignee_id",
                "solution",
                "satisfaction",
                "is_notified",
                "create_time",
                "update_time",
            ],
            feedback_rows,
        )

        report_rows = []
        for day_offset in range(3):
            report_date = today - timedelta(days=day_offset)
            for index, employee_id in enumerate([*leader_ids, *employee_ids]):
                report_rows.append(
                    (
                        employee_id,
                        report_date,
                        "完成意向客户回访、申请材料核对与学生进度沟通。",
                        _json(["完成当日计划回访", "更新申请进度"]),
                        _json([] if index % 4 else ["一名客户等待语言成绩"]),
                        "继续跟进重点客户并核对材料截止时间。",
                        "submitted",
                        now - timedelta(days=day_offset, hours=2),
                        now - timedelta(days=day_offset, hours=4),
                        now - timedelta(days=day_offset, hours=2),
                        1,
                    )
                )
        _insert_many(
            cursor,
            "employee_daily_report",
            [
                "employee_id",
                "report_date",
                "content",
                "key_progress",
                "risks",
                "next_plan",
                "status",
                "create_time",
                "first_submitted_time",
                "last_modified_time",
                "version_count",
            ],
            report_rows,
        )

        todo_rows = []
        for index in range(24):
            assignee = employee_ids[index % len(employee_ids)]
            todo_rows.append(
                (
                    assignee,
                    ["leave_approval", "complaint_follow", "report_remind", "custom"][index % 4],
                    ["审批学生请假", "跟进服务工单", "提交工作日报", "确认申请材料"][index % 4],
                    "请在截止时间前完成并记录处理结果。",
                    "student" if index % 4 == 0 else None,
                    student_profiles[index % len(student_profiles)]["id"] if index % 4 == 0 else None,
                    ["medium", "high", "low"][index % 3],
                    ["pending", "in_progress", "done"][index % 3],
                    now + timedelta(days=index % 7, hours=5),
                    now - timedelta(days=1) if index % 3 == 2 else None,
                )
            )
        _insert_many(
            cursor,
            "todo_item",
            [
                "assignee_id",
                "todo_type",
                "title",
                "description",
                "related_type",
                "related_id",
                "priority",
                "status",
                "due_time",
                "completed_time",
            ],
            todo_rows,
        )

        deadline_rows = []
        for index in range(24):
            student = student_profiles[index]
            deadline_rows.append(
                (
                    student["id"],
                    ["application", "visa", "exam", "paper"][index % 4],
                    ["提交院校申请", "准备签证材料", "语言考试", "课程作业提交"][index % 4],
                    "按目标院校或课程要求准备并完成。",
                    now + timedelta(days=5 + index),
                    1,
                    _json([7, 3, 1]),
                    "pending",
                    deadline_template_id,
                )
            )
        _insert_many(
            cursor,
            "academic_deadline",
            [
                "student_id",
                "deadline_type",
                "title",
                "description",
                "deadline",
                "reminder_enabled",
                "reminder_days",
                "status",
                "template_id",
            ],
            deadline_rows,
        )

        psych_profile_rows = []
        psych_record_rows = []
        for index, student in enumerate(student_profiles):
            score = 62 + (index * 3) % 34
            risk = "high" if score < 65 else "medium" if score < 75 else "low"
            psych_profile_rows.append(
                (
                    student["id"],
                    "平稳" if score >= 75 else "需要关注",
                    score,
                    now - timedelta(days=index % 5),
                    risk,
                    _json({"summary": "近期学习与生活状态总体稳定。"}),
                )
            )
            for day_offset in range(3):
                psych_record_rows.append(
                    (
                        student["id"],
                        "平稳" if score >= 75 else "焦虑",
                        max(1, score - day_offset),
                        "近期在准备申请材料，情绪状态已记录。",
                        today - timedelta(days=day_offset),
                        now - timedelta(days=day_offset),
                    )
                )
        _insert_many(
            cursor,
            "student_psych_profile",
            [
                "student_id",
                "latest_emotion_tag",
                "emotion_score",
                "last_interaction_time",
                "risk_level",
                "weekly_summary",
            ],
            psych_profile_rows,
        )
        _insert_many(
            cursor,
            "student_psych_record",
            [
                "student_id",
                "emotion_tag",
                "emotion_score",
                "interaction_content",
                "record_date",
                "create_time",
            ],
            psych_record_rows,
        )
        _insert_many(
            cursor,
            "student_psych_alert",
            [
                "student_id",
                "trigger_reason",
                "risk_level",
                "status",
                "teacher_id",
                "follow_record",
            ],
            [
                (
                    student_profiles[index]["id"],
                    "连续两次反馈学习压力较大",
                    "medium",
                    "following",
                    student_profiles[index]["teacher_id"],
                    "已安排班主任沟通并持续观察。",
                )
                for index in range(3)
            ],
        )

        notification_rows = []
        for index in range(12):
            notification_rows.append(
                (
                    student_user_ids[index],
                    "deadline",
                    "academic_deadline",
                    index + 1,
                    "申请节点提醒",
                    "有一项申请任务即将到期，请及时查看。",
                    "system",
                    "sent",
                    now - timedelta(days=index % 3),
                )
            )
        _insert_many(
            cursor,
            "notification_log",
            [
                "user_id",
                "notification_type",
                "related_type",
                "related_id",
                "title",
                "content",
                "channel",
                "status",
                "create_time",
            ],
            notification_rows,
        )

        _insert(
            cursor,
            "report_generation",
            [
                "report_type",
                "report_title",
                "report_content",
                "report_html",
                "period_start",
                "period_end",
                "generated_by",
                "status",
            ],
            (
                "daily_summary",
                "本周客户服务概览",
                _json({"leads": len(lead_ids), "students": len(student_profiles)}),
                "<h1>本周客户服务概览</h1><p>本期线索跟进与学生服务按计划推进。</p>",
                today - timedelta(days=7),
                today,
                manager_id,
                "completed",
            ),
        )

        cursor.execute(
            "INSERT INTO `_data_migrations` (name) VALUES (%s)",
            (f"seed:{SEED_VERSION}",),
        )
        raw.commit()
        return SeedResult(counts=_counts(cursor), password=password)
    except Exception:
        raw.rollback()
        raise
    finally:
        cursor.close()
        raw.close()
        engine.dispose()
