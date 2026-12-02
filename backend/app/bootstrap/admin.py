from __future__ import annotations

import secrets
import sys

from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import hash_password


def ensure_admin() -> bool:
    settings = get_settings()
    if not settings.db_dsn:
        raise RuntimeError("DB_DSN is required")
    if not settings.bootstrap_admin_username.strip():
        raise RuntimeError("BOOTSTRAP_ADMIN_USERNAME cannot be empty")

    engine = create_engine(settings.db_dsn, pool_pre_ping=True)
    with engine.begin() as connection:
        existing = connection.execute(
            text("SELECT id FROM sys_user WHERE username = :username"),
            {"username": settings.bootstrap_admin_username},
        ).scalar_one_or_none()
        if existing is not None:
            print(
                f"Administrator {settings.bootstrap_admin_username!r} already exists; "
                "password left unchanged."
            )
            return False

        role_id = connection.execute(
            text("SELECT id FROM sys_role WHERE role_code = 'admin' AND status = 1")
        ).scalar_one_or_none()
        if role_id is None:
            raise RuntimeError("Admin role is missing; database migrations did not complete")

        password = settings.bootstrap_admin_password
        generated = not password
        if generated:
            password = secrets.token_urlsafe(15)
        elif len(password) < 8:
            raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD must contain at least 8 characters")

        connection.execute(
            text(
                """
                INSERT INTO sys_user (
                    username, password_hash, real_name, user_type, role_id,
                    department, status, must_change_password
                )
                VALUES (
                    :username, :password_hash, :real_name, 'admin', :role_id,
                    '总经办', 'normal', 1
                )
                """
            ),
            {
                "username": settings.bootstrap_admin_username,
                "password_hash": hash_password(password),
                "real_name": settings.bootstrap_admin_name,
                "role_id": role_id,
            },
        )

    print("Initial administrator created.")
    print(f"Username: {settings.bootstrap_admin_username}")
    if generated:
        print(f"Generated password: {password}")
        print("Store it now. The plaintext password is not saved by the application.")
    else:
        print("Password: value supplied in BOOTSTRAP_ADMIN_PASSWORD")
    print("The account must change its password after the first login.")
    return True


def main() -> None:
    try:
        ensure_admin()
    except Exception as exc:
        print(f"Administrator bootstrap failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
