from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import require_roles
from app.core.errors import AppError, ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.chat.router import require_service_token
from app.modules.profile import service
from app.modules.profile.schemas import Evaluate, ExtractedRequest, Match, Profile, ProfilePage

router = APIRouter(prefix="/api/v1", route_class=ContractRoute)
DB = Annotated[Session, Depends(get_db)]
Staff = Annotated[CurrentUser, Depends(require_roles(*service.STAFF))]


@router.post("/profiles/evaluate", tags=["Profile"], operation_id="evaluateProfile", response_model=Profile)
def evaluate(body: Evaluate, db: DB, user: Staff):
    if body.source_type == 'file' and not body.file_id:
        raise AppError("INVALID_REQUEST", 400, "文件研判需要 file_id")
    return service.evaluate(db, user, product_line=body.product_line, raw=body.content,
                            file_id=body.file_id if body.source_type == 'file' else None,
                            lead_id=body.lead_id)


@router.post("/internal/ai/profiles/evaluate", tags=["Internal"], operation_id="aiEvaluateProfile",
             dependencies=[Depends(require_service_token)], response_model=Profile)
def ai_evaluate(body: ExtractedRequest, db: DB, x_acting_user_id: Annotated[int, Header()]):
    user = service.acting_user(db, x_acting_user_id)
    audit.set_actor(user, "ai")
    return service.evaluate(db, user, product_line=body.product_line, raw=body.raw_text, extracted=body.extracted)


@router.get("/leads/{lead_id}/profile", tags=["Profile"], operation_id="getLeadProfile", response_model=Profile)
def lead_profile(lead_id: int, db: DB, user: Staff):
    profile = service.detail_for_lead(db, user, lead_id)
    audit.record_read("customer_profile", profile.id)
    return profile


@router.get("/profiles", tags=["Profile"], operation_id="listProfiles", response_model=ProfilePage)
def listing(db: DB, user: Staff, match_result: Match | None = None, matched_product: str | None = None,
            page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200)):
    audit.record_read("customer_profile_list")
    return service.listing(db, user, match_result, matched_product, page, page_size)


@router.get("/profiles/{profile_id}", tags=["Profile"], operation_id="getProfile", response_model=Profile)
def detail(profile_id: int, db: DB, user: Staff):
    audit.record_read("customer_profile", profile_id)
    return service.detail(db, user, profile_id)
