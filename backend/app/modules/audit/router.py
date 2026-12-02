from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import require_admin
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.audit import service
from app.modules.audit.schemas import AuditLogPage
from app.modules.auth.schemas import CurrentUser

router = APIRouter(route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]


@router.get(
    "/api/v1/admin/audit-logs",
    operation_id="listAuditLogs",
    response_model=AuditLogPage,
    response_model_exclude_none=True,
)
def list_audit_logs(
    db: Database,
    user: Admin,
    actor_user_id: int | None = None,
    operation_id: str | None = None,
    action: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    result: Literal["success", "failed"] | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> AuditLogPage:
    audit.record_read("audit_log_list", action="audit_query")
    return service.list_logs(
        db,
        actor_user_id=actor_user_id,
        operation_id=operation_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
        result=result,
        start_time=start_time,
        end_time=end_time,
        page=page,
        page_size=page_size,
    )
