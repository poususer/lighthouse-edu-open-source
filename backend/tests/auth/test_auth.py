from datetime import datetime, timezone
import logging

import jwt
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from tests.factories import make_user

PREFIX = "/api/v1/auth"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def login(client, user, password=None):
    return client.post(f"{PREFIX}/login", json={
        "username": user.username, "password": password or user.password,
    })


def test_login_and_me(client, employee):
    response = login(client, employee)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 28800
    claims = jwt.decode(body["access_token"], get_settings().jwt_secret, algorithms=["HS256"])
    assert claims["sub"] == str(employee.id)
    assert claims["role"] == claims["type"] == "employee"
    assert 28790 <= claims["exp"] - datetime.now(timezone.utc).timestamp() <= 28800
    assert body["user"] == {
        "id": employee.id, "username": employee.username, "real_name": employee.username,
        "user_type": "employee", "role_code": "employee", "department": "教务",
        "must_change_password": False,
    }
    me = client.get(f"{PREFIX}/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200 and me.json() == body["user"]


def test_wrong_password_and_unknown_user(client, employee):
    wrong = login(client, employee, "incorrect")
    missing = client.post(f"{PREFIX}/login", json={"username": "absent", "password": "incorrect"})
    assert missing.status_code == wrong.status_code == 401
    assert missing.content == wrong.content
    assert wrong.json()["code"] == "INVALID_CREDENTIALS"


def test_missing_bearer(client):
    response = client.get(f"{PREFIX}/me")
    assert response.status_code == 401 and response.json()["code"] == "UNAUTHORIZED"


def test_disabled_account(client, db):
    account = make_user(db, role="employee", status="disabled")
    denied = login(client, account)
    assert denied.status_code == 403 and denied.json()["code"] == "ACCOUNT_DISABLED"
    assert login(client, account, "wrong").json()["code"] == "INVALID_CREDENTIALS"


@pytest.mark.parametrize("role", ["manager", "team_leader", "student", "admin"])
def test_compatible_roles(client, db, role):
    account = make_user(db, role=role)
    result = login(client, account)
    assert result.status_code == 200
    user = result.json()["user"]
    assert user["role_code"] == role
    assert user["user_type"] == (role if role in ("student", "admin") else "employee")
    assert ("student_id" in user) == (role == "student")


def test_incompatible_role(client, db, employee):
    db.execute(text("UPDATE sys_user SET user_type = 'admin' WHERE id = :id"), {"id": employee.id})
    db.commit()
    assert login(client, employee).status_code == 401


def test_disabled_after_login(client, db, employee, employee_token):
    db.execute(text("UPDATE sys_user SET status = 'disabled' WHERE id = :id"), {"id": employee.id})
    db.commit()
    assert client.get(f"{PREFIX}/me", headers=bearer(employee_token)).status_code == 401


def test_long_utf8_password(client, employee, employee_token):
    prefix = "密" * 24
    response = client.post(f"{PREFIX}/change-password", headers=bearer(employee_token),
                           json={"old_password": employee.password, "new_password": prefix + "甲"})
    assert response.status_code == 204
    assert login(client, employee, prefix + "甲").status_code == 200
    assert login(client, employee, prefix + "乙").status_code == 401


def test_expired_token(client, employee_token):
    key = get_settings().jwt_secret
    payload = jwt.decode(employee_token, key, algorithms=["HS256"])
    payload["exp"] = 1
    expired = jwt.encode(payload, key, algorithm="HS256")
    response = client.get(f"{PREFIX}/me", headers=bearer(expired))
    assert response.status_code == 401 and response.json()["code"] == "TOKEN_EXPIRED"


def test_invalid_signature(client, employee_token):
    header, payload, signature = employee_token.split(".")
    changed = ("B" if signature.startswith("A") else "A") + signature[1:]
    response = client.get(f"{PREFIX}/me", headers=bearer(f"{header}.{payload}.{changed}"))
    assert response.status_code == 401


def test_wrong_old_password(client, employee, employee_token):
    response = client.post(f"{PREFIX}/change-password", headers=bearer(employee_token),
                           json={"old_password": "incorrect", "new_password": "replacement-01"})
    assert response.status_code == 400
    assert login(client, employee).status_code == 200


def test_change_password(client, employee, employee_token):
    response = client.post(f"{PREFIX}/change-password", headers=bearer(employee_token),
                           json={"old_password": employee.password, "new_password": "replacement-02"})
    assert response.status_code == 204 and not response.content
    assert login(client, employee).status_code == 401
    assert login(client, employee, "replacement-02").status_code == 200


def test_update_own_contact(client, db, student, student_token):
    response = client.patch(
        f"{PREFIX}/me/contact",
        headers=bearer(student_token),
        json={"contact_info": "+86 138-0000-0000"},
    )
    assert response.status_code == 200
    assert response.json()["contact_info"] == "13800000000"
    assert client.get(f"{PREFIX}/me", headers=bearer(student_token)).json()["contact_info"] == "13800000000"
    saved = db.execute(
        text("SELECT contact_info FROM sys_user WHERE id = :id"), {"id": student.id}
    ).scalar_one()
    assert saved == "13800000000"


@pytest.mark.parametrize("value", ["", "   ", "1380000000", "12800000000", "abc"])
def test_update_contact_rejects_invalid_mobile(client, db, student, student_token, value):
    response = client.patch(
        f"{PREFIX}/me/contact",
        headers=bearer(student_token),
        json={"contact_info": value},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_CONTACT"
    saved = db.execute(
        text("SELECT contact_info FROM sys_user WHERE id = :id"), {"id": student.id}
    ).scalar_one()
    assert saved is None


def test_short_new_password(client, employee, employee_token):
    response = client.post(f"{PREFIX}/change-password", headers=bearer(employee_token),
                           json={"old_password": employee.password, "new_password": "短密码"})
    assert response.status_code == 400
    assert set(response.json()) == {"code", "message", "details"}


def test_role_guard(role_client, student_token, admin_token):
    denied = role_client.get("/admin-probe", headers=bearer(student_token))
    assert denied.status_code == 403
    assert denied.json()["details"]["required_role"] == "admin"
    assert "管理员" in denied.json()["message"]
    assert role_client.get("/admin-probe", headers=bearer(admin_token)).status_code == 200


def test_deleted_user(client, db, employee, employee_token):
    db.execute(text("DELETE FROM sys_user WHERE id = :id"), {"id": employee.id})
    db.commit()
    assert client.get(f"{PREFIX}/me", headers=bearer(employee_token)).status_code == 401


def test_chat_token_scopes(client, student, student_token):
    from app.core.security import decode_chat_token
    from app.core.errors import AppError

    response = client.post(f"{PREFIX}/chat-token", headers=bearer(student_token))
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == 1800
    chat = body["chat_token"]
    claims = decode_chat_token(chat)
    assert claims["purpose"] == "chat" and claims["sub"] == str(student.id)
    assert 1790 <= claims["exp"] - datetime.now(timezone.utc).timestamp() <= 1800
    with pytest.raises(AppError):
        decode_chat_token(student_token)
    assert client.get(f"{PREFIX}/me", headers=bearer(chat)).status_code == 401


def test_stateless_logout(client, employee, employee_token, caplog):
    with caplog.at_level(logging.INFO):
        response = client.post(f"{PREFIX}/logout", headers=bearer(employee_token))
    assert response.status_code == 204 and not response.content
    assert str(employee.id) in caplog.text and "logout" in caplog.text
    assert employee_token not in caplog.text
    assert client.get(f"{PREFIX}/me", headers=bearer(employee_token)).status_code == 200
