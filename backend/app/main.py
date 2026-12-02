import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from threading import Event, Thread
from typing import Literal

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError, handle_app_error
from app.db.session import get_engine
from app.modules.academic.service import run_deadline_reminders
from app.modules.lead.service import assign_overdue


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = None
    if get_settings().db_dsn:
        scheduler = BackgroundScheduler(timezone="Asia/Shanghai", daemon=True)
        scheduler.add_job(
            audit.cleanup_expired,
            "interval",
            hours=24,
            next_run_time=datetime.now(timezone(timedelta(hours=8))) + timedelta(minutes=10),
            id="audit-retention",
            replace_existing=True,
        )
        scheduler.add_job(
            run_deadline_reminders,
            "interval",
            minutes=10,
            next_run_time=datetime.now(timezone(timedelta(hours=8))) + timedelta(minutes=1),
            id="deadline-reminders",
            replace_existing=True,
        )
        scheduler.start()

    stop = Event()
    worker = Thread(target=_dispatch_leads, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join()
        if scheduler is not None:
            scheduler.shutdown(wait=False)


def _dispatch_leads(stop: Event) -> None:
    while not stop.wait(60):
        try:
            while not stop.is_set():
                with Session(get_engine()) as db:
                    if not assign_overdue(db):
                        break
        except Exception:
            logging.getLogger(__name__).exception("Lead assignment failed; retrying next minute")


app = FastAPI(title="Lighthouse Edu", lifespan=lifespan)
app.add_exception_handler(AppError, handle_app_error)


@app.middleware("http")
async def audit_requests(request: Request, call_next):
    audit.begin_request(request)
    try:
        response = await call_next(request)
        if response.status_code >= 400:
            audit.mark_failure(f"HTTP_{response.status_code}")
        response.headers["X-Request-ID"] = audit.current_request_id() or ""
        return response
    except Exception:
        audit.mark_failure("UNHANDLED")
        raise
    finally:
        route = request.scope.get("route")
        audit.finish_request(getattr(route, "operation_id", None))


for module in sorted(Path(__file__).with_name("modules").iterdir()):
    if not module.is_dir() or module.name.startswith("_"):
        continue
    if not (module / "router.py").is_file():
        logging.getLogger(__name__).warning("Module %s has no router.py", module.name)
        continue
    app.include_router(import_module(f"app.modules.{module.name}.router").router)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


@app.get("/healthz")
def health() -> Health:
    return Health()
