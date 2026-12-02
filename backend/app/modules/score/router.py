from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.score import service
from app.modules.score.schemas import Score, ScoreCreateRequest, ScoreList, ScoreUpdateRequest
from app.modules.student_service.agent import require_agent

router = APIRouter()
public = APIRouter(prefix="/api/v1", tags=["Student"], route_class=ContractRoute)
internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]
AgentUser = Annotated[CurrentUser, Depends(require_agent)]


@public.get("/students/me/scores", operation_id="listMyScores",
            response_model=ScoreList, response_model_exclude_none=True)
def list_my_scores(db: Database, user: Authenticated) -> ScoreList:
    return service.list_my_scores(db, user, None)


@public.get("/students/{student_id}/scores", operation_id="listStudentScores",
            response_model=ScoreList, response_model_exclude_none=True)
def list_student_scores(
    student_id: int, db: Database, user: Authenticated, semester: str | None = None,
) -> ScoreList:
    return service.list_student_scores(db, user, student_id, semester)


@public.post("/students/{student_id}/scores", operation_id="createStudentScore",
             status_code=201, response_model=Score, response_model_exclude_none=True)
def create_student_score(
    student_id: int, body: ScoreCreateRequest, db: Database, user: Authenticated,
) -> Score:
    return service.create_score(db, user, student_id, body)


@public.patch("/scores/{score_id}", operation_id="updateStudentScore",
              response_model=Score, response_model_exclude_none=True)
def update_student_score(
    score_id: int, body: ScoreUpdateRequest, db: Database, user: Authenticated,
) -> Score:
    return service.update_score(db, user, score_id, body)


@internal.get("/scores", operation_id="aiListScores",
              response_model=ScoreList, response_model_exclude_none=True)
def ai_list_scores(
    db: Database, user: AgentUser, student_id: int | None = None,
    semester: str | None = None,
) -> ScoreList:
    return service.internal_list_scores(db, user, student_id, semester)


@internal.post("/scores", operation_id="aiCreateScore", status_code=201,
               response_model=Score, response_model_exclude_none=True)
def ai_create_score(
    student_id: int, body: ScoreCreateRequest, db: Database, user: AgentUser,
) -> Score:
    return service.create_score(db, user, student_id, body)


router.include_router(public)
router.include_router(internal)
