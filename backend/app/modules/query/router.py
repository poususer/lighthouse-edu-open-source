from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import require_roles
from app.core.errors import AppError, ContractRoute
from app.db.session import get_db
from app.modules.auth import repository as accounts
from app.modules.auth.schemas import CurrentUser
from app.modules.auth.service import identity
from app.modules.chat.router import require_service_token
from app.modules.query import service, templates
from app.modules.query.schemas import QueryResult, QueryRunRequest, QueryTemplate

router = APIRouter(prefix='/api/v1', route_class=ContractRoute)
DB = Annotated[Session, Depends(get_db)]
Staff = Annotated[CurrentUser, Depends(require_roles(*templates.STAFF))]


@router.get('/query/templates', operation_id='listQueryTemplates', tags=['Query'], response_model=list[QueryTemplate])
def list_templates(user: Staff):
    return [schema for key, (schema, _) in templates.TEMPLATES.items() if templates.available(key, user)]


@router.post('/query/run', operation_id='runQuery', tags=['Query'], response_model=QueryResult)
def run(body: QueryRunRequest, db: DB, user: Staff):
    return service.execute(db, user, body)


@router.post('/internal/ai/query/run', operation_id='aiRunQuery', tags=['Internal'], response_model=QueryResult,
             dependencies=[Depends(require_service_token)])
def ai_run(body: QueryRunRequest, db: DB, x_acting_user_id: Annotated[int, Header()]):
    row = accounts.by_id(db, x_acting_user_id)
    if not row or row['status'] != 'normal':
        raise AppError('FORBIDDEN', 403, '操作人无效')
    user = identity(row)
    if user.role_code not in templates.STAFF:
        raise AppError('FORBIDDEN', 403, '仅限员工使用业务查询')
    audit.set_actor(user, "ai")
    return service.execute(db, user, body)
