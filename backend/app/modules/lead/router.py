from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import require_roles
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.lead import service
from app.modules.lead.agent import OptionalActor, StaffActor
from app.modules.lead.schemas import (
    AiFollowUpRequest,
    AiLeadUpsertRequest,
    ContractList,
    ContractReviewRequest,
    ContractSubmitRequest,
    ConvertLeadToStudentRequest,
    FollowUp,
    FollowUpCreateRequest,
    Lead,
    LeadContract,
    LeadCreateRequest,
    LeadDetail,
    LeadList,
    LeadPage,
    LeadStatus,
    LeadUpdateRequest,
    PendingContractList,
    StudentAccount,
    StudentDraft,
)

router = APIRouter()
public = APIRouter(prefix="/api/v1/leads", tags=["Lead"], route_class=ContractRoute)
contracts = APIRouter(prefix="/api/v1/contracts", tags=["Lead"], route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Staff = Annotated[CurrentUser, Depends(require_roles("employee", "manager", "team_leader", "admin"))]


@public.get("", operation_id="listLeads", response_model=LeadPage,
            response_model_exclude_none=True)
def list_leads(
    db: Database,
    user: Staff,
    status: LeadStatus | None = None,
    statuses: str | None = None,
    owner_id: int | None = None,
    keyword: str | None = None,
    source_channel: str | None = None,
    sort: str | None = None,
    pool: bool = False,
    has_pending_contract: bool | None = None,
    has_student: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> LeadPage:
    return service.list_leads(db, user, status=status, statuses=statuses, owner_id=owner_id, keyword=keyword,
                             source_channel=source_channel, sort=sort, pool=pool,
                             has_pending_contract=has_pending_contract, has_student=has_student,
                             page=page, page_size=page_size)


@public.post("", operation_id="createLead", status_code=201, response_model=Lead,
             response_model_exclude_none=True)
def create_lead(body: LeadCreateRequest, db: Database, user: Staff) -> Lead:
    return service.create_lead(db, user, body)


@public.post("/{lead_id}/claim", operation_id="claimLead", response_model=Lead,
             response_model_exclude_none=True)
def claim_lead(lead_id: int, db: Database, user: Staff) -> Lead:
    return service.claim_lead(db, user, lead_id)


@public.post("/{lead_id}/release", operation_id="releaseLead", response_model=Lead,
             response_model_exclude_none=True)
def release_lead(lead_id: int, db: Database, user: Staff) -> Lead:
    return service.release_lead(db, user, lead_id)


@public.post("/{lead_id}/convert-to-student", operation_id="convertLeadToStudent",
             status_code=201, response_model=StudentAccount,
             response_model_exclude_none=True)
def convert_lead_to_student(
    lead_id: int, body: ConvertLeadToStudentRequest, db: Database, user: Staff,
) -> StudentAccount:
    return service.convert_to_student(db, user, lead_id, body)


@public.get("/{lead_id}", operation_id="getLead", response_model=LeadDetail,
            response_model_exclude_none=True)
def get_lead(lead_id: int, db: Database, user: Staff) -> LeadDetail:
    return service.get_lead(db, user, lead_id)


@public.patch("/{lead_id}", operation_id="updateLead", response_model=Lead,
              response_model_exclude_none=True)
def update_lead(lead_id: int, body: LeadUpdateRequest, db: Database, user: Staff) -> Lead:
    return service.update_lead(db, user, lead_id, body)


@public.post("/{lead_id}/follow-ups", operation_id="addFollowUp", status_code=201,
             response_model=FollowUp, response_model_exclude_none=True)
def add_follow_up(lead_id: int, body: FollowUpCreateRequest, db: Database,
                  user: Staff) -> FollowUp:
    return service.add_follow_up(db, user, lead_id, body)


@public.post("/{lead_id}/start-communication", operation_id="startLeadCommunication",
             response_model=Lead, response_model_exclude_none=True)
def start_lead_communication(lead_id: int, db: Database, user: Staff) -> Lead:
    return service.start_communication(db, user, lead_id)


@public.get("/{lead_id}/contracts", operation_id="listLeadContracts",
            response_model=ContractList, response_model_exclude_none=True)
def list_lead_contracts(lead_id: int, db: Database, user: Staff) -> ContractList:
    return service.list_contracts(db, user, lead_id)


@public.post("/{lead_id}/contracts", operation_id="submitLeadContract", status_code=201,
             response_model=LeadContract, response_model_exclude_none=True)
def submit_lead_contract(lead_id: int, body: ContractSubmitRequest, db: Database,
                         user: Staff) -> LeadContract:
    return service.submit_contract(db, user, lead_id, body)


@public.post("/{lead_id}/contracts/{contract_id}/review", operation_id="reviewLeadContract",
             response_model=LeadContract, response_model_exclude_none=True)
def review_lead_contract(lead_id: int, contract_id: int, body: ContractReviewRequest,
                         db: Database, user: Staff) -> LeadContract:
    return service.review_contract(db, user, lead_id, contract_id, body)


@contracts.get("/pending", operation_id="listPendingContracts",
               response_model=PendingContractList, response_model_exclude_none=True)
def list_pending_contracts(db: Database, user: Staff) -> PendingContractList:
    return service.list_pending_contracts(db, user)


@public.post("/{lead_id}/student-draft", operation_id="draftLeadStudent",
             response_model=StudentDraft, response_model_exclude_none=True)
def draft_lead_student(lead_id: int, db: Database, user: Staff) -> StudentDraft:
    return service.student_draft(db, user, lead_id)


internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)


@internal.post("/leads/upsert", operation_id="aiUpsertLead", response_model=Lead,
               response_model_exclude_none=True)
def ai_upsert_lead(body: AiLeadUpsertRequest, db: Database, actor: OptionalActor) -> Lead:
    return service.upsert_lead(db, actor, body)


@internal.get("/leads/search", operation_id="aiSearchLeads", response_model=LeadList,
              response_model_exclude_none=True)
def ai_search_leads(db: Database, actor: StaffActor, keyword: str | None = None,
                    status: LeadStatus | None = None, limit: Annotated[int, Query(ge=1)] = 20) -> LeadList:
    page = service.list_leads(db, actor, keyword=keyword, status=status, statuses=None, page=1,
                              page_size=min(limit, 50), owner_id=None, source_channel=None)
    return LeadList(items=page.items, total=page.total)


@internal.post("/follow-ups", operation_id="aiAddFollowUp", status_code=201, response_model=FollowUp,
               response_model_exclude_none=True)
def ai_add_follow_up(body: AiFollowUpRequest, db: Database, actor: StaffActor) -> FollowUp:
    return service.add_follow_up(db, actor, body.lead_id, body)


router.include_router(public)
router.include_router(contracts)
router.include_router(internal)
