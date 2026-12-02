from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.deps import require_roles
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.lead.agent import StaffActor
from app.modules.report import service
from app.modules.report.schemas import (
    AiDailyReportRequest,
    DailyReport,
    DailyReportCreateRequest,
    DailyReportHistory,
    DailyReportPage,
    DailyReportSummary,
    DailyReportUpdateRequest,
    ReportStatus,
)

router = APIRouter()
public = APIRouter(
    prefix="/api/v1/daily-reports", tags=["DailyReport"], route_class=ContractRoute,
)
Database = Annotated[Session, Depends(get_db)]
Staff = Annotated[CurrentUser, Depends(require_roles(
    "employee", "manager", "team_leader", "admin",
))]
Manager = Annotated[CurrentUser, Depends(require_roles("manager", "admin"))]


@public.post("", operation_id="createDailyReport", status_code=201,
             response_model=DailyReport, response_model_exclude_none=True)
def create_daily_report(
    body: DailyReportCreateRequest, db: Database, user: Staff, response: Response,
) -> DailyReport:
    report, created = service.create_report(db, user, body)
    if not created:
        response.status_code = 200
    return report


@public.get("", operation_id="listDailyReports", response_model=DailyReportPage,
            response_model_exclude_none=True)
def list_daily_reports(
    db: Database,
    user: Staff,
    employee_id: int | None = None,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
    status: ReportStatus | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> DailyReportPage:
    return service.list_reports(
        db, user, employee_id=employee_id, from_date=from_date, to_date=to_date,
        status=status, sort=sort, page=page, page_size=page_size,
    )


@public.get("/summary", operation_id="getDailyReportSummary",
            response_model=DailyReportSummary)
def get_daily_report_summary(
    db: Database,
    user: Manager,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    department_id: int | None = None,
) -> DailyReportSummary:
    return service.get_summary(
        db, user, from_date=from_date, to_date=to_date, department_id=department_id,
    )


@public.get("/{report_id}", operation_id="getDailyReport", response_model=DailyReport,
            response_model_exclude_none=True)
def get_daily_report(report_id: int, db: Database, user: Staff) -> DailyReport:
    return service.get_report(db, user, report_id)


@public.patch("/{report_id}", operation_id="updateDailyReport",
              response_model=DailyReport, response_model_exclude_none=True)
def update_daily_report(
    report_id: int, body: DailyReportUpdateRequest, db: Database, user: Staff,
) -> DailyReport:
    return service.update_report(db, user, report_id, body)


@public.post("/{report_id}/reopen", operation_id="reopenDailyReport",
             response_model=DailyReport, response_model_exclude_none=True)
def reopen_daily_report(report_id: int, db: Database, user: Manager) -> DailyReport:
    return service.reopen_report(db, user, report_id)


@public.get("/{report_id}/history", operation_id="listDailyReportHistory",
            response_model=DailyReportHistory)
def list_daily_report_history(
    report_id: int, db: Database, user: Staff,
) -> DailyReportHistory:
    return service.list_history(db, user, report_id)


internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)


@internal.post("/daily-reports", operation_id="aiCreateDailyReport", status_code=201,
               response_model=DailyReport, response_model_exclude_none=True)
def ai_create_daily_report(body: AiDailyReportRequest, db: Database, actor: StaffActor) -> DailyReport:
    report, _ = service.create_report(db, actor, body)
    return report


router.include_router(public)
router.include_router(internal)
