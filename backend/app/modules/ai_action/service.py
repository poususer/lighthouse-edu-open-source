import hashlib
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any

import jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.ai_action import actions, repository
from app.modules.ai_action.schemas import (
    ActionExecuteResponse,
    ActionPrepareRequest,
    ActionPrepareResponse,
    MissingField,
)
from app.modules.ai_quality import repository as quality_repository
from app.modules.auth.schemas import CurrentUser

_CST = timezone(timedelta(hours=8))
_TOKEN_TTL = timedelta(minutes=30)
_LOGGER = logging.getLogger(__name__)


def _action_token(actor: CurrentUser, request: ActionPrepareRequest, parameters: dict[str, Any]) -> str:
    secret = get_settings().jwt_secret
    if not secret:
        raise AppError("ACTION_TOKEN_NOT_CONFIGURED", 500, "对话操作令牌未配置")
    now = datetime.now(_CST)
    payload = {
        "purpose": "ai_action",
        "sub": str(actor.id),
        "action": request.action,
        "parameters": parameters,
        "chat_session_id": request.chat_session_id,
        "nonce": now.strftime("%Y%m%d%H%M%S%f"),
        "iat": int(now.timestamp()),
        "exp": int((now + _TOKEN_TTL).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _decode_token(token: str, actor: CurrentUser) -> dict[str, Any]:
    secret = get_settings().jwt_secret
    if not secret:
        raise AppError("ACTION_TOKEN_NOT_CONFIGURED", 500, "对话操作令牌未配置")
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "purpose", "action", "parameters"]},
        )
    except jwt.PyJWTError:
        raise AppError("INVALID_ACTION_TOKEN", 400, "待确认操作已失效，请重新发起") from None
    if payload.get("purpose") != "ai_action" or str(payload.get("sub")) != str(actor.id):
        raise AppError("INVALID_ACTION_TOKEN", 400, "待确认操作与当前账号不匹配")
    return payload


def _record_metric(
    db: Session,
    actor: CurrentUser,
    *,
    action: str,
    event: str,
    outcome: str,
    started: float,
    error_code: str | None = None,
) -> None:
    try:
        quality_repository.insert_action_metric(
            db,
            {
                "event": event,
                "action": action[:64],
                "actor_user_id": actor.id,
                "outcome": outcome,
                "duration_ms": max(0, round((time.monotonic() - started) * 1000)),
                "error_code": error_code,
                "create_time": datetime.now(_CST).replace(tzinfo=None),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        _LOGGER.exception(
            "Unable to record AI action metric: event=%s action=%s outcome=%s",
            event,
            action,
            outcome,
        )


def prepare(
    db: Session, actor: CurrentUser, request: ActionPrepareRequest,
) -> ActionPrepareResponse:
    started = time.monotonic()
    try:
        spec = actions.get_spec(request.action, actor)
        normalized, errors = actions.normalize(spec, request.parameters)
        resolved_missing = []
        if spec.resolve is not None and not errors:
            normalized, resolved_missing = spec.resolve(db, actor, normalized)
        if spec.name.endswith(".answer.feedback"):
            if request.chat_session_id:
                normalized["session_id"] = request.chat_session_id
            else:
                errors.append("session_id: 当前聊天会话缺少会话编号")
        missing = [
            MissingField(name=name, label=field.label, question=field.question)
            for name, field in spec.fields.items()
            if not actions.required(normalized.get(name))
        ] + resolved_missing
        if missing or errors:
            response = ActionPrepareResponse(
                status="needs_input",
                action=spec.name,
                missing_fields=missing,
                errors=errors,
                normalized_parameters=normalized,
            )
            _record_metric(
                db,
                actor,
                action=spec.name,
                event="prepare",
                outcome="needs_input",
                started=started,
            )
            return response

        if not spec.write:
            result = spec.executor(db, actor, normalized)
            response = ActionPrepareResponse(
                status="completed",
                action=spec.name,
                normalized_parameters=normalized,
                result=result,
            )
            _record_metric(
                db,
                actor,
                action=spec.name,
                event="prepare",
                outcome="completed",
                started=started,
            )
            return response

        token = _action_token(actor, request, normalized)
        response = ActionPrepareResponse(
            status="ready",
            action=spec.name,
            normalized_parameters=normalized,
            confirmation_text=actions.confirmation_text(spec, normalized),
            action_token=token,
        )
        _record_metric(
            db,
            actor,
            action=spec.name,
            event="prepare",
            outcome="ready",
            started=started,
        )
        return response
    except AppError as exc:
        db.rollback()
        _record_metric(
            db,
            actor,
            action=request.action,
            event="prepare",
            outcome="failed",
            started=started,
            error_code=exc.code,
        )
        raise


def _idempotency_key(token: str) -> str:
    # Retries of one prepared action must keep the same key for the token lifetime.
    raw = "ai_action:" + token
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _message(spec: actions.ActionSpec, result: dict[str, Any]) -> str:
    if spec.name.endswith(".answer.feedback"):
        return (
            f"本次回答评分已记录到反馈 #{result['feedback_id']}。"
            + ("该反馈已进入改进队列。" if result.get("queued") else "")
        )
    if spec.name == "student.leave.create":
        return f"请假申请已提交，申请编号 #{result['id']}，当前状态为待审批。"
    if spec.name == "student.feedback.create":
        return f"反馈工单已提交，工单编号 #{result['id']}。"
    if spec.name == "student.feedback.rate":
        return f"反馈 #{result['id']} 已评价为 {result['satisfaction']} 星。"
    if spec.name == "student.event.register":
        return f"活动报名成功，报名编号 #{result['id']}。"
    if spec.name == "student.event.cancel_registration":
        return f"报名 #{result['id']} 已取消。"
    if spec.name == "student.todo.update":
        return f"待办 #{result['id']} 已更新为 {result['status']}。"
    if spec.name == "student.notification.read":
        return f"通知 #{result['id']} 已标记为已读。"
    if spec.name == "student.psych.log":
        if result.get("alert_created"):
            return (
                f"情绪记录 #{result['record_id']} 已保存。"
                f"系统已生成关怀预警 #{result.get('alert_id')}，负责老师会尽快联系你。"
            )
        return f"情绪记录 #{result['record_id']} 已保存。"
    if spec.name == "employee.lead.create":
        return f"线索 #{result['id']} 已创建，并已进入负责人待办。"
    if spec.name == "employee.lead.follow_up":
        return f"线索跟进 #{result['id']} 已记录，线索最后联系时间已更新。"
    if spec.name == "employee.report.create":
        return f"日报 #{result['id']} 已提交。"
    if spec.name == "employee.report.update":
        return f"日报 #{result['id']} 已更新。"
    if spec.name == "employee.report.reopen":
        return f"日报 #{result['id']} 已退回，员工可在新的修订窗口内修改。"
    if spec.name == "employee.smart_report.generate":
        return f"智能报告 #{result['id']} 已生成：{result.get('report_title', spec.title)}。"
    if spec.name == "employee.ticket.update":
        return f"反馈工单 #{result['id']} 已更新为 {result.get('status')}。"
    if spec.name == "employee.ticket.resolve":
        return f"反馈工单 #{result['id']} 已解决。"
    if spec.name == "employee.leave.decide":
        return f"请假申请 #{result['id']} 已处理，结果为 {result.get('status')}。"
    if spec.name == "employee.score.create":
        return f"成绩 #{result['id']} 已录入。"
    if spec.name == "employee.score.update":
        return f"成绩 #{result['id']} 已更新。"
    if spec.name == "employee.psych_alert.update":
        return f"心理预警 #{result['id']} 已更新为 {result.get('status')}。"
    if spec.name == "employee.notification.read":
        return f"通知 #{result['id']} 已标记为已读。"
    if spec.name == "admin.user.create":
        user_id = result["user"]["id"]
        password = result.get("temporary_password")
        if password:
            return (
                f"用户 #{user_id} 已创建。临时密码：{password}。"
                "该密码只在本次回执中显示，请让用户登录后立即修改。"
            )
        return f"用户 #{user_id} 已创建；临时密码已在此前首次回执中显示。"
    if spec.name == "admin.user.reset_password":
        password = result.get("temporary_password")
        if password:
            return (
                f"用户 #{result['user_id']} 的密码已重置。临时密码：{password}。"
                "该密码只在本次回执中显示，请让用户登录后立即修改。"
            )
        return (
            f"用户 #{result['user_id']} 的密码已在此前完成重置；"
            "临时密码只在首次回执中显示。"
        )
    if spec.name == "admin.organization.create":
        return f"组织 #{result['id']} 已创建：{result.get('org_name')}。"
    if spec.name == "admin.organization.update":
        return f"组织 #{result['id']} 已更新。"
    if spec.name == "admin.course.create":
        return f"课程 #{result['id']} 已创建：{result.get('project_name')}。"
    if spec.name == "admin.course.update":
        return f"课程 #{result['id']} 已更新。"
    if spec.name == "admin.course.take_down":
        return f"课程 #{result['id']} 已下架。"
    if spec.name == "admin.event.create":
        return f"活动 #{result['id']} 已创建：{result.get('event_name')}。"
    if spec.name == "admin.event.update":
        return f"活动 #{result['id']} 已更新。"
    if spec.name == "admin.event.registration.update":
        return f"报名 #{result['id']} 已更新为 {result.get('status')}。"
    if spec.name == "admin.event.checkin.update":
        return "活动签到已启用。" if result.get("enabled") else "活动签到已关闭。"
    return f"「{spec.title}」已完成。"


def _result_for_storage(
    spec: actions.ActionSpec, result: dict[str, Any],
) -> dict[str, Any]:
    stored = dict(result)
    if spec.name in {"admin.user.create", "admin.user.reset_password"}:
        stored.pop("temporary_password", None)
    return stored


def execute(
    db: Session, actor: CurrentUser, token: str, *, confirmed: bool,
) -> ActionExecuteResponse:
    if not confirmed:
        raise AppError("CONFIRMATION_REQUIRED", 400, "请明确确认后再执行")
    started = time.monotonic()
    payload = _decode_token(token, actor)
    action_name = str(payload.get("action") or "unknown")
    spec = actions.get_spec(action_name, actor)
    try:
        parameters = dict(payload["parameters"])
        key = _idempotency_key(token)
        existing = repository.find_execution(db, key)
        if existing is not None:
            result = existing["result_json"]
            response = ActionExecuteResponse(
                action=spec.name,
                created=False,
                message="这项操作刚才已经完成，未重复提交。" + _message(spec, result),
                result=result,
            )
            _record_metric(
                db,
                actor,
                action=spec.name,
                event="execute",
                outcome="idempotent",
                started=started,
            )
            return response

        result = spec.executor(db, actor, parameters)
        result_dict = result if isinstance(result, dict) else dict(result)
        stored_result = _result_for_storage(spec, result_dict)
        try:
            repository.insert_execution(db, {
                "idempotency_key": key,
                "actor_user_id": actor.id,
                "chat_session_id": payload.get("chat_session_id"),
                "action": spec.name,
                "result_json": stored_result,
                "create_time": repository.next_time(),
            })
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = repository.find_execution(db, key)
            if existing is None:
                raise
            result_dict = existing["result_json"]
            response = ActionExecuteResponse(
                action=spec.name,
                created=False,
                message="这项操作刚才已经完成，未重复提交。" + _message(spec, result_dict),
                result=result_dict,
            )
            _record_metric(
                db,
                actor,
                action=spec.name,
                event="execute",
                outcome="idempotent",
                started=started,
            )
            return response

        response = ActionExecuteResponse(
            action=spec.name,
            created=True,
            message=_message(spec, result_dict),
            result=result_dict,
        )
        _record_metric(
            db,
            actor,
            action=action_name,
            event="execute",
            outcome="success",
            started=started,
        )
        return response
    except AppError as exc:
        db.rollback()
        _record_metric(
            db,
            actor,
            action=spec.name,
            event="execute",
            outcome="failed",
            started=started,
            error_code=exc.code,
        )
        raise
