"""年度总结更正手续接口。

固定路径统一挂在 /api/summary-correction/* 下，和通用资源路由分开：
通用 /{module} 动态路由不认识 summary_correction 台账，更正状态机由本路由直连领域服务。
业务规则不满足时返回 200 + ok=False，与系统其它动作接口的回执约定保持一致。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import (
    CorrectedVersionPayload,
    LateSignoffPayload,
    LookupPayload,
    ResolveWithdrawalPayload,
    SignoffPayload,
    WithdrawalPayload,
)
from app.services.errors import CorrectionError
from app.services.summary_correction import correction_service

router = APIRouter(prefix="/api/summary-correction", tags=["年度总结更正"])


def _ok(data: dict[str, Any] | None = None, message: str = "办理成功") -> dict[str, Any]:
    return {"ok": True, "message": message, "data": data or {}}


def _fail(message: str) -> dict[str, Any]:
    return {"ok": False, "message": message, "data": {}}


# ── 台账总览与三类凭据查询 ───────────────────────────────────────────

@router.get("/overview")
def overview() -> dict[str, Any]:
    correction_service.bootstrap()
    return _ok(
        {
            "versions": correction_service.versions(),
            "signoffs": correction_service.signoffs(),
            "withdrawals": correction_service.withdrawals(),
        }
    )


@router.get("/versions")
def list_versions(
    year: str | None = Query(default=None),
    receiver: str | None = Query(default=None),
) -> dict[str, Any]:
    correction_service.bootstrap()
    return _ok({"items": correction_service.versions(year=year, receiver_code=receiver)})


@router.get("/signoffs")
def list_signoffs(
    year: str | None = Query(default=None),
    receiver: str | None = Query(default=None),
) -> dict[str, Any]:
    correction_service.bootstrap()
    return _ok({"items": correction_service.signoffs(year=year, receiver_code=receiver)})


@router.get("/withdrawals")
def list_withdrawals(
    year: str | None = Query(default=None),
    receiver: str | None = Query(default=None),
) -> dict[str, Any]:
    correction_service.bootstrap()
    return _ok({"items": correction_service.withdrawals(year=year, receiver_code=receiver)})


@router.get("/archive")
def archive(
    year: str | None = Query(default=None),
    receiver: str | None = Query(default=None),
) -> dict[str, Any]:
    correction_service.bootstrap()
    return _ok(correction_service.archive_view(year=year, receiver_code=receiver))


# ── 编制人：撤回签领回执 ─────────────────────────────────────────────

@router.post("/withdrawals")
def issue_withdrawal(payload: WithdrawalPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.issue_withdrawal(
            year=payload.year,
            receiver_code=payload.receiver_code,
            reason=payload.reason or "",
            operator=payload.operator or "",
        )
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, f"撤回签领回执{data['receipt']['withdrawal_no']}已签发，旧版办理入口已收回")


# ── 接收方：签领与晚到回执处理 ───────────────────────────────────────

@router.post("/signoffs")
def record_signoff(payload: SignoffPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.record_signoff(
            year=payload.year,
            receiver_code=payload.receiver_code,
            version_no=payload.version_no,
            credential_no=payload.credential_no,
        )
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, data.get("message", "签领完成"))


@router.post("/signoffs/settle-late")
def settle_late_signoff(payload: LateSignoffPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.settle_late_signoff(signoff_no=payload.signoff_no)
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, data.get("message", "迟到签领已定性"))


# ── 接收员：追回 / 更正归档 ──────────────────────────────────────────

@router.post("/withdrawals/resolve")
def resolve_withdrawal(payload: ResolveWithdrawalPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.resolve_withdrawal(
            withdrawal_no=payload.withdrawal_no,
            resolution=payload.resolution,
            evidence_signoff=payload.evidence_signoff,
            operator=payload.operator,
        )
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, f"撤回回执{payload.withdrawal_no}已{data['receipt']['resolution']}办结")


# ── 编制人：发布更正版 ───────────────────────────────────────────────

@router.post("/corrected-versions")
def publish_corrected(payload: CorrectedVersionPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.publish_corrected_version(
            year=payload.year,
            receiver_code=payload.receiver_code,
            summary_ref=payload.summary_ref,
            reporting_ref=payload.reporting_ref,
            changes=payload.changes,
        )
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, f"更正版本{data['version']['version_no']}已发布，等待接收单位签领")


# ── 原号查询与归档核对 ───────────────────────────────────────────────

@router.post("/lookup")
def lookup(payload: LookupPayload) -> dict[str, Any]:
    correction_service.bootstrap()
    try:
        data = correction_service.lookup_receipt(payload.receipt_no)
    except CorrectionError as exc:
        return _fail(str(exc))
    return _ok(data, "已关联到接收事项、撤回回执与现行版本去向")
