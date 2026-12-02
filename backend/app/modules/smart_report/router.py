from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import require_roles
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.smart_report import service
from app.modules.smart_report.schemas import (
    ReportGenerateRequest,
    ReportType,
    SmartReport,
    SmartReportPage,
)

router = APIRouter()
public = APIRouter(prefix="/api/v1/reports", tags=["SmartReport"], route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Manager = Annotated[CurrentUser, Depends(require_roles("manager", "admin"))]


@public.post("", operation_id="generateReport", status_code=201,
             response_model=SmartReport, response_model_exclude_none=True)
def generate_report(
    body: ReportGenerateRequest, db: Database, user: Manager,
) -> SmartReport:
    return service.generate(db, user, body)


@public.get("", operation_id="listReports", response_model=SmartReportPage,
            response_model_exclude_none=True)
def list_reports(
    db: Database,
    user: Manager,
    report_type: Annotated[ReportType | None, Query(alias="type")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> SmartReportPage:
    return service.list_reports(db, report_type, page, page_size)


@public.get("/{report_id}", operation_id="getReport", response_model=SmartReport,
            response_model_exclude_none=True)
def get_report(report_id: int, db: Database, user: Manager) -> SmartReport:
    return service.get_report(db, report_id)


router.include_router(public)
