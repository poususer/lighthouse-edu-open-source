from __future__ import annotations

import hashlib
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pymysql.constants import CLIENT
from sqlalchemy import create_engine

from app.core.config import get_settings

LEDGER = "_schema_migrations"
USE_PATTERN = re.compile(r"\bUSE\s+`[^`]+`\s*;", re.IGNORECASE)


@dataclass(frozen=True)
class Migration:
    filename: str
    checksum: str
    sql: str


def load_migrations(directory: Path) -> list[Migration]:
    if not directory.is_dir():
        raise RuntimeError(f"Migration directory does not exist: {directory}")

    migrations = []
    for path in sorted(directory.glob("*.sql")):
        content = path.read_bytes()
        migrations.append(
            Migration(
                filename=path.name,
                checksum=hashlib.sha256(content).hexdigest(),
                sql=content.decode("utf-8"),
            )
        )
    if not migrations:
        raise RuntimeError(f"No SQL migrations found in {directory}")
    return migrations


def replace_database_name(sql: str, database: str) -> str:
    return USE_PATTERN.sub(f"USE `{database}`;", sql)


def ensure_ledger(cursor) -> None:
    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS `{LEDGER}` (
            `filename` VARCHAR(255) NOT NULL,
            `checksum` CHAR(64) NOT NULL,
            `status` ENUM('running','succeeded','failed') NOT NULL,
            `applied_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            `duration_ms` INT UNSIGNED NOT NULL DEFAULT 0,
            `error_message` TEXT NULL,
            PRIMARY KEY (`filename`)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
    )


def existing_schema_can_be_adopted(cursor) -> bool:
    checks = (
        (
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = 'sys_user' "
            "AND column_name = 'must_change_password'"
        ),
        (
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = 'chat_session' "
            "AND column_name = 'dify_conversation_id'"
        ),
        (
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name IN "
            "('ai_answer_cache', 'chat_window_usage')"
        ),
    )
    for query in checks:
        cursor.execute(query)
        if cursor.fetchone()[0] == 0:
            return False
    return True


def adopt_existing_schema(cursor, migrations: list[Migration]) -> None:
    for migration in migrations:
        cursor.execute(
            f"""
            INSERT INTO `{LEDGER}`
                (`filename`, `checksum`, `status`, `applied_at`, `duration_ms`)
            VALUES (%s, %s, 'succeeded', UTC_TIMESTAMP(), 0)
            ON DUPLICATE KEY UPDATE
                `checksum` = VALUES(`checksum`),
                `status` = 'succeeded',
                `applied_at` = VALUES(`applied_at`),
                `duration_ms` = 0,
                `error_message` = NULL
            """,
            (migration.filename, migration.checksum),
        )
    print(f"Adopted existing schema with {len(migrations)} migrations.")


def record_status(
    cursor,
    migration: Migration,
    status: str,
    duration_ms: int = 0,
    error: str | None = None,
) -> None:
    cursor.execute(
        f"""
        INSERT INTO `{LEDGER}`
            (`filename`, `checksum`, `status`, `applied_at`, `duration_ms`, `error_message`)
        VALUES (%s, %s, %s, UTC_TIMESTAMP(), %s, %s)
        ON DUPLICATE KEY UPDATE
            `checksum` = VALUES(`checksum`),
            `status` = VALUES(`status`),
            `applied_at` = VALUES(`applied_at`),
            `duration_ms` = VALUES(`duration_ms`),
            `error_message` = VALUES(`error_message`)
        """,
        (migration.filename, migration.checksum, status, duration_ms, error),
    )


def run_migrations() -> int:
    settings = get_settings()
    if not settings.db_dsn:
        raise RuntimeError("DB_DSN is required")

    migrations = load_migrations(Path(settings.migrations_dir))
    engine = create_engine(
        settings.db_dsn,
        pool_pre_ping=True,
        connect_args={"client_flag": CLIENT.MULTI_STATEMENTS},
    )
    connection = engine.raw_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT DATABASE()")
        database = cursor.fetchone()[0]
        if not database:
            raise RuntimeError("DB_DSN must select a database")

        ensure_ledger(cursor)
        connection.commit()

        cursor.execute(f"SELECT filename, checksum, status FROM `{LEDGER}`")
        applied = {row[0]: (row[1], row[2]) for row in cursor.fetchall()}
        strategy = settings.migration_strategy.lower()
        if strategy not in {"auto", "strict"}:
            raise RuntimeError("MIGRATION_STRATEGY must be 'auto' or 'strict'")
        if not applied and strategy == "auto" and existing_schema_can_be_adopted(cursor):
            adopt_existing_schema(cursor, migrations)
            connection.commit()
            cursor.execute(f"SELECT filename, checksum, status FROM `{LEDGER}`")
            applied = {row[0]: (row[1], row[2]) for row in cursor.fetchall()}

        executed = 0
        for migration in migrations:
            previous = applied.get(migration.filename)
            if previous and previous[0] != migration.checksum:
                raise RuntimeError(
                    f"Checksum changed for applied migration {migration.filename}. "
                    "Add a new migration instead."
                )
            if previous and previous[1] == "succeeded":
                continue

            print(f"Applying {migration.filename}", flush=True)
            started = time.monotonic()
            record_status(cursor, migration, "running")
            connection.commit()
            try:
                cursor.execute(replace_database_name(migration.sql, database))
                while cursor.nextset():
                    pass
                connection.commit()
            except Exception as exc:
                duration_ms = int((time.monotonic() - started) * 1000)
                connection.rollback()
                record_status(cursor, migration, "failed", duration_ms, str(exc)[:4000])
                connection.commit()
                raise RuntimeError(f"Migration failed: {migration.filename}: {exc}") from exc

            duration_ms = int((time.monotonic() - started) * 1000)
            record_status(cursor, migration, "succeeded", duration_ms)
            connection.commit()
            executed += 1

        print(f"Migrations complete. Applied {executed}, already current {len(migrations) - executed}.")
        return executed
    finally:
        cursor.close()
        connection.close()
        engine.dispose()


def main() -> None:
    try:
        run_migrations()
    except Exception as exc:
        print(f"Migration bootstrap failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
