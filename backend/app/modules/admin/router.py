from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_admin
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.admin import service
from app.modules.admin.schemas import (
    Organization,
    OrganizationCreateRequest,
    OrganizationTreeNode,
    OrganizationUpdateRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
    User,
    UserCreateRequest,
    UserPage,
    UserStatus,
    UserType,
    UserUpdateRequest,
)
from app.modules.auth.schemas import CurrentUser

router = APIRouter(route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@router.get("/api/v1/admin/users", operation_id="listUsers", response_model=UserPage,
            response_model_exclude_none=True)
def list_users(
    db: Database,
    user: Admin,
    user_type: UserType | None = None,
    keyword: str | None = None,
    status: UserStatus | None = None,
    sort: str | None = None,
    unassigned: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> UserPage:
    return service.list_users(db, user_type=user_type, keyword=keyword, status=status,
                              sort=sort, unassigned=unassigned,
                              page=page, page_size=page_size)


@router.post("/api/v1/admin/users", operation_id="createUser", status_code=201,
             response_model=User, response_model_exclude_none=True)
def create_user(body: UserCreateRequest, db: Database, user: Admin) -> User:
    return service.create_user(db, body)


@router.patch("/api/v1/admin/users/{user_id}", operation_id="updateUser",
              response_model=User, response_model_exclude_none=True)
def update_user(user_id: int, body: UserUpdateRequest, db: Database,
                user: Admin) -> User:
    return service.update_user(db, user, user_id, body)


@router.post("/api/v1/admin/users/{user_id}/reset-password",
             operation_id="resetUserPassword", response_model=ResetPasswordResponse)
def reset_user_password(user_id: int, db: Database, user: Admin,
                        body: ResetPasswordRequest | None = None) -> ResetPasswordResponse:
    return service.reset_password(db, user_id, body)


@router.get("/api/v1/admin/organizations", operation_id="listOrganizations",
            response_model=list[Organization], response_model_exclude_none=True)
def list_organizations(db: Database, user: Admin) -> list[Organization]:
    return service.list_organizations(db)


@router.post("/api/v1/admin/organizations", operation_id="createOrganization",
             status_code=201, response_model=Organization, response_model_exclude_none=True)
def create_organization(body: OrganizationCreateRequest, db: Database,
                        user: Admin) -> Organization:
    return service.create_organization(db, body)


@router.patch("/api/v1/admin/organizations/{org_id}", operation_id="updateOrganization",
              response_model=Organization, response_model_exclude_none=True)
def update_organization(org_id: int, body: OrganizationUpdateRequest, db: Database,
                        user: Admin) -> Organization:
    return service.update_organization(db, org_id, body)


@router.get("/api/v1/org", operation_id="getOrgTree",
            response_model=list[OrganizationTreeNode], response_model_exclude_none=True)
def get_org_tree(db: Database, user: Authenticated) -> list[OrganizationTreeNode]:
    return service.org_tree(db)
