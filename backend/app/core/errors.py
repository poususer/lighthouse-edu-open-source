# 404 NOT_FOUND / LEAD_NOT_FOUND / USER_NOT_FOUND / ORG_NOT_FOUND / REPORT_NOT_FOUND / STUDENT_NOT_FOUND
# 409 DUPLICATE_LEAD / USERNAME_TAKEN / ORG_NAME_TAKEN / LEAD_NOT_SIGNED / STUDENT_ALREADY_CREATED / STUDENT_ACCOUNT_EXISTS / REPORT_SUBMITTED / REPORT_REVISION_EXPIRED / REPORT_NOT_SUBMITTED / REPORT_REVISION_ACTIVE
# 400 INVALID_REQUEST / INVALID_OLD_PASSWORD / INVALID_STATUS_TRANSITION / SELF_LOCKOUT / ROLE_TYPE_MISMATCH / INVALID_REPORT_DATE / INVALID_SORT / ORG_HAS_EMPLOYEES
# 401 INVALID_CREDENTIALS / UNAUTHORIZED / TOKEN_EXPIRED
# 403 ACCOUNT_DISABLED / FORBIDDEN / CHECKIN_CLOSED
# 429 RATE_LIMITED
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.core import audit


class AppError(Exception):
    def __init__(self, code: str, http_status: int, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message
        self.details = details or {}


async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    audit.mark_failure(exc.code)
    return JSONResponse(
        status_code=exc.http_status,
        content={"code": exc.code, "message": exc.message, "details": exc.details},
    )


class ContractRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validated(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise AppError("INVALID_REQUEST", 400, "请求参数不符合要求") from None

        return validated
