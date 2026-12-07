"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class WithdrawalPayload(BaseModel):
    year: str
    receiver_code: str
    reason: str | None = None
    operator: str | None = None


class SignoffPayload(BaseModel):
    year: str
    receiver_code: str
    version_no: str | None = None
    credential_no: str | None = None


class LateSignoffPayload(BaseModel):
    signoff_no: str


class ResolveWithdrawalPayload(BaseModel):
    withdrawal_no: str
    resolution: str
    evidence_signoff: str | None = None
    operator: str | None = None


class CorrectedVersionPayload(BaseModel):
    year: str
    receiver_code: str
    summary_ref: str
    reporting_ref: str | None = None
    changes: str | None = None


class LookupPayload(BaseModel):
    receipt_no: str
