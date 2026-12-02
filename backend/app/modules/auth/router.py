from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth import service
from app.modules.auth.schemas import (
    ChangePasswordRequest, ChatTokenResponse, ContactUpdateRequest, CurrentUser,
    LoginRequest, TokenResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"], route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@router.post("/login", operation_id="login", response_model_exclude_none=True)
def login(body: LoginRequest, db: Database) -> TokenResponse:
    return service.login(db, body.username, body.password.get_secret_value())


@router.post("/logout", operation_id="logout", status_code=204)
def logout(user: Authenticated) -> Response:
    service.logout(user)
    return Response(status_code=204)


@router.get("/me", operation_id="getMe", response_model_exclude_none=True)
def me(user: Authenticated, db: Database) -> CurrentUser:
    return service.current_user(db, user)


@router.post("/change-password", operation_id="changePassword", status_code=204)
def change_password(body: ChangePasswordRequest, db: Database, user: Authenticated) -> Response:
    service.change_password(db, user.id, body.old_password.get_secret_value(),
                            body.new_password.get_secret_value())
    return Response(status_code=204)


@router.patch("/me/contact", operation_id="updateMyContact",
              response_model=CurrentUser, response_model_exclude_none=True)
def update_my_contact(
    body: ContactUpdateRequest, db: Database, user: Authenticated,
) -> CurrentUser:
    return service.update_contact(db, user.id, body.contact_info)


@router.post("/chat-token", operation_id="issueChatToken")
def issue_chat_token(user: Authenticated) -> ChatTokenResponse:
    return service.chat_token(user)
