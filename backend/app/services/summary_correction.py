"""年度总结更正领域服务。

管理年度总结"按接收单位发布"之后的更正手续，持久化三类凭据并维护它们之间的引用：

1. published_versions 发布版本：同一「年度 + 接收单位」最多一份 current 版本；
2. signoff_receipts 签领回执：接收方的签领凭据，撤回后原编号仍可查阅，
   但 effective 失效，不能再作为现行版本的凭据；
3. withdrawal_receipts 撤回签领回执：编制人发起更正时签发给接收单位的可办理凭据，
   接收员凭原签领凭据办理追回或更正归档，办结后才能签领新版。

并发约定：所有写操作都在 store.edit 的单个 BEGIN IMMEDIATE 事务内完成校验与落库，
"撤回与晚到旧签领交错"时由事务顺序裁决，保证同一家单位不会有两份现行版本。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.errors import CorrectionError
from app.store import store

MODULE = "summary_correction"

VERSION_STATUSES = ["current", "withdrawn", "superseded"]
SIGNOFF_STATUSES = ["effective", "invalidated", "stale_late", "effective_new"]
WITHDRAWAL_STATUSES = ["issued", "retrieved", "correction_filed"]


def _today() -> str:
    return date.today().isoformat()


class SummaryCorrectionService:
    """年度总结更正台账：不继承通用资源骨架，凭据编号与状态机在此独立维护。"""

    # ── 台账装载与初始化 ──────────────────────────────────────────────

    def bootstrap(self) -> None:
        """幂等准备更正台账与题目场景的初始数据（单位甲已签领、单位乙回执在途）。"""
        store.ensure_module(MODULE, [self._initial_ledger()])

    def _container(self) -> list[dict[str, Any]]:
        rows = store.rows(MODULE)
        if not rows:
            rows = [self._initial_ledger()]
        return rows  # type: ignore[return-value]

    def _ledger(self) -> dict[str, Any]:
        return self._container()[0]

    @staticmethod
    def _initial_ledger() -> dict[str, Any]:
        return {
            "counters": {"version": 2, "signoff": 2, "withdrawal": 0},
            "published_versions": [
                {
                    "version_no": "PUB-2025-A",
                    "year": "2025年度",
                    "receiver_code": "A",
                    "receiver": "华东区A县畜牧兽医局",
                    "issuer": "省动物疫病预防控制中心",
                    "summary_ref": "annual_summary#4",
                    "reporting_ref": None,
                    "status": "current",
                    "current": True,
                    "published_at": "2026-01-22",
                    "withdrawal_no": None,
                    "replaced_by": None,
                },
                {
                    "version_no": "PUB-2026-A",
                    "year": "2026年度",
                    "receiver_code": "A",
                    "receiver": "华东区A县畜牧兽医局",
                    "issuer": "省动物疫病预防控制中心",
                    "summary_ref": "annual_summary#1",
                    "reporting_ref": "data_reporting#4",
                    "status": "current",
                    "current": True,
                    "published_at": "2026-11-05",
                    "withdrawal_no": None,
                    "replaced_by": None,
                },
                {
                    "version_no": "PUB-2026-B",
                    "year": "2026年度",
                    "receiver_code": "B",
                    "receiver": "华东区B县畜牧兽医局",
                    "issuer": "省动物疫病预防控制中心",
                    "summary_ref": "annual_summary#2",
                    "reporting_ref": "data_reporting#5",
                    "status": "current",
                    "current": True,
                    "published_at": "2026-11-05",
                    "withdrawal_no": None,
                    "replaced_by": None,
                },
            ],
            "signoff_receipts": [
                {
                    "signoff_no": "SIGN-2026-A-1",
                    "version_no": "PUB-2026-A",
                    "year": "2026年度",
                    "receiver_code": "A",
                    "receiver": "华东区A县畜牧兽医局",
                    "reporting_ref": "data_reporting#4",
                    "status": "effective",
                    "effective": True,
                    "current_version": True,
                    "signed_at": "2026-11-06",
                    "withdrawal_no": None,
                    "invalid_reason": None,
                },
                {
                    "signoff_no": "SIGN-2026-B-1",
                    "version_no": "PUB-2026-B",
                    "year": "2026年度",
                    "receiver_code": "B",
                    "receiver": "华东区B县畜牧兽医局",
                    "reporting_ref": "data_reporting#5",
                    "status": "stale_late",
                    "effective": False,
                    "current_version": False,
                    "signed_at": None,
                    "withdrawal_no": None,
                    "invalid_reason": "签领请求已发出、接口应答迟到，待撤回裁决后再定性",
                },
            ],
            "withdrawal_receipts": [],
        }

    # ── 编制人：发起更正，签发撤回签领回执 ────────────────────────────

    def issue_withdrawal(
        self, *, year: str, receiver_code: str, reason: str, operator: str
    ) -> dict[str, Any]:
        year = (year or "").strip()
        receiver_code = (receiver_code or "").strip()
        if not year or not receiver_code:
            raise CorrectionError("年度和接收单位是撤回的必填条件")
        with store.edit(MODULE):
            ledger = self._ledger()
            pending = next(
                (
                    w
                    for w in ledger["withdrawal_receipts"]
                    if w["year"] == year
                    and w["receiver_code"] == receiver_code
                    and w["status"] == "issued"
                ),
                None,
            )
            if pending is not None:
                raise CorrectionError(
                    f"该发布版本已签发撤回回执{pending['withdrawal_no']}，待接收单位办结，不能重复撤回"
                )
            version = self._find_current(ledger, year, receiver_code)
            if version is None:
                raise CorrectionError(
                    f"没有找到{year}发往接收单位{receiver_code}的现行发布版本，无需撤回"
                )

            ledger["counters"]["withdrawal"] += 1
            withdrawal_no = (
                f"WD-{year.replace('年度', '')}-{receiver_code}-"
                f"{ledger['counters']['withdrawal']:03d}"
            )
            receipt = {
                "withdrawal_no": withdrawal_no,
                "version_no": version["version_no"],
                "year": year,
                "receiver_code": receiver_code,
                "receiver": version["receiver"],
                "reason": reason.strip() or "年度总结更正",
                "operator": operator.strip() or "年总编",
                "issued_at": _today(),
                "status": "issued",
                "resolved_at": None,
                "resolution": None,
                "evidence_signoff": None,
                "new_version_no": None,
            }
            ledger["withdrawal_receipts"].append(receipt)

            # 只撤回指定年度 + 指定接收单位的这一份发布版本。
            version["status"] = "withdrawn"
            version["current"] = False
            version["withdrawal_no"] = withdrawal_no

            # 已完成的签领保留原编号与去向，仅作废其现行效力；在途/晚到签领同样挂接撤回号。
            for signoff in ledger["signoff_receipts"]:
                if (
                    signoff["version_no"] == version["version_no"]
                    and signoff["status"] != "stale_late"
                ):
                    signoff["status"] = "invalidated"
                    signoff["effective"] = False
                    signoff["current_version"] = False
                    signoff["withdrawal_no"] = withdrawal_no
                    signoff["invalid_reason"] = f"发布版本已被{withdrawal_no}撤回"
                elif signoff["version_no"] == version["version_no"]:
                    signoff["withdrawal_no"] = withdrawal_no
            self._assert_single_current(ledger)
            return {"receipt": receipt, "version": version}

    # ── 接收方：签领（含与撤回交错的晚到旧签领）──────────────────────

    def record_signoff(
        self,
        *,
        year: str,
        receiver_code: str,
        version_no: str | None = None,
        credential_no: str | None = None,
    ) -> dict[str, Any]:
        year = (year or "").strip()
        receiver_code = (receiver_code or "").strip()
        pending_sync = None
        with store.edit(MODULE):
            ledger = self._ledger()
            target = self._resolve_signoff_target(
                ledger, year, receiver_code, (version_no or "").strip()
            )
            version = target["version"]
            late = target["late"]

            # 幂等：同一凭据/同一单位同一版本的有效签领不重复建号。
            existing_effective = next(
                (
                    s
                    for s in ledger["signoff_receipts"]
                    if s["version_no"] == version["version_no"]
                    and s["receiver_code"] == receiver_code
                    and s["effective"]
                ),
                None,
            )
            if existing_effective is not None and not late:
                return {
                    "receipt": existing_effective,
                    "version": version,
                    "message": "该单位已完成现行版本签领，沿用原签领编号",
                }
            if credential_no:
                prior = self._find_signoff(ledger, credential_no.strip())
                if prior is not None and prior["effective"] and not late:
                    return {
                        "receipt": prior,
                        "version": version,
                        "message": "原签领凭据仍然有效，沿用原编号",
                    }

            ledger["counters"]["signoff"] += 1
            seq = ledger["counters"]["signoff"]
            signoff_no = f"SIGN-{year.replace('年度', '')}-{receiver_code}-{seq}"
            receipt = {
                "signoff_no": signoff_no,
                "version_no": version["version_no"],
                "year": year,
                "receiver_code": receiver_code,
                "receiver": version["receiver"],
                "reporting_ref": version.get("reporting_ref"),
                "status": "stale_late" if late else "effective",
                "effective": not late,
                "current_version": not late,
                "signed_at": _today(),
                "withdrawal_no": version.get("withdrawal_no"),
                "invalid_reason": (
                    f"旧版签领晚到，发布版本已被{version['withdrawal_no']}撤回；"
                    "不能作为现行版本，请凭撤回回执办理追回/更正后签领新版"
                    if late
                    else None
                ),
            }
            ledger["signoff_receipts"].append(receipt)
            self._assert_single_current(ledger)
            if not late:
                pending_sync = version
            else:
                pending_sync = None
        # 信息报送投影在台账事务提交之后再写，避免同一连接上嵌套 BEGIN 自锁。
        if pending_sync is not None:
            self._sync_reporting_status(pending_sync, "已接收")
        return {
            "receipt": receipt,
            "version": version,
            "message": (
                "旧版签领回执已登记但标记为晚到失效，未产生第二份现行版本"
                if late
                else "现行版本签领成功"
            ),
        }

    def settle_late_signoff(self, *, signoff_no: str) -> dict[str, Any]:
        """把撤回前已点击、应答迟到的在途签领按当前事务状态正式定性。"""
        pending_sync = None
        with store.edit(MODULE):
            ledger = self._ledger()
            signoff = self._find_signoff(ledger, signoff_no.strip())
            if signoff is None:
                raise CorrectionError(f"签领回执{signoff_no}不存在")
            if signoff["status"] != "stale_late":
                return {"receipt": signoff, "message": "该回执已定性，无需重复处理"}
            version = self._find_version(ledger, signoff["version_no"])
            if version is not None and version["status"] == "withdrawn":
                signoff["withdrawal_no"] = version.get("withdrawal_no")
                signoff["signed_at"] = _today()
                signoff["invalid_reason"] = (
                    f"签领应答迟到，发布版本已被{signoff['withdrawal_no']}撤回，"
                    "旧签领仅留存不作现行"
                )
                message = "迟到应答到达：旧版已撤回，该签领登记为晚到失效，未产生第二份现行版本"
            else:
                signoff["status"] = "effective"
                signoff["effective"] = True
                signoff["current_version"] = True
                signoff["signed_at"] = _today()
                signoff["invalid_reason"] = None
                if version is not None:
                    pending_sync = version
                message = "迟到应答到达：撤回尚未发生，签领转为有效"
            self._assert_single_current(ledger)
        if pending_sync is not None:
            self._sync_reporting_status(pending_sync, "已接收")
        return {"receipt": signoff, "message": message}

    # ── 接收员：凭原签领凭据办理追回 / 更正归档 ──────────────────────

    def resolve_withdrawal(
        self,
        *,
        withdrawal_no: str,
        resolution: str,
        evidence_signoff: str | None = None,
        operator: str | None = None,
    ) -> dict[str, Any]:
        withdrawal_no = (withdrawal_no or "").strip()
        resolution = (resolution or "").strip()
        if resolution not in ("retrieved", "correction_filed"):
            raise CorrectionError("办理结果只能是 retrieved（追回）或 correction_filed（更正归档）")
        with store.edit(MODULE):
            ledger = self._ledger()
            withdrawal = self._find_withdrawal(ledger, withdrawal_no)
            if withdrawal is None:
                raise CorrectionError(f"撤回签领回执{withdrawal_no}不存在")
            if withdrawal["status"] != "issued":
                raise CorrectionError(
                    f"撤回回执{withdrawal_no}已办结（{withdrawal['status']}），不能重复办理"
                )
            evidence = None
            if evidence_signoff:
                evidence = self._find_signoff(ledger, evidence_signoff.strip())
                if evidence is None:
                    raise CorrectionError(f"原签领凭据{evidence_signoff}查不到，无法据此办理")
                if (
                    evidence["year"] != withdrawal["year"]
                    or evidence["receiver_code"] != withdrawal["receiver_code"]
                ):
                    raise CorrectionError("原签领凭据与撤回回执的年度或接收单位不一致")
            else:
                evidence = next(
                    (
                        s
                        for s in ledger["signoff_receipts"]
                        if s["year"] == withdrawal["year"]
                        and s["receiver_code"] == withdrawal["receiver_code"]
                        and s["withdrawal_no"] == withdrawal_no
                    ),
                    None,
                )
            withdrawal["status"] = resolution
            withdrawal["resolved_at"] = _today()
            withdrawal["resolution"] = "追回旧版" if resolution == "retrieved" else "更正归档"
            withdrawal["evidence_signoff"] = evidence["signoff_no"] if evidence else None
            withdrawal["handler"] = (operator or "").strip() or withdrawal["receiver"]
            return {"receipt": withdrawal, "evidence": evidence}

    # ── 编制人：发布更正后的新版（办结撤回后才能签领）────────────────

    def publish_corrected_version(
        self,
        *,
        year: str,
        receiver_code: str,
        summary_ref: str,
        reporting_ref: str | None = None,
        changes: str | None = None,
    ) -> dict[str, Any]:
        year = (year or "").strip()
        receiver_code = (receiver_code or "").strip()
        with store.edit(MODULE):
            ledger = self._ledger()
            if self._find_current(ledger, year, receiver_code) is not None:
                raise CorrectionError("现行版本仍有效，必须先撤回旧版才能发布更正版")
            withdrawn = next(
                (
                    v
                    for v in ledger["published_versions"]
                    if v["year"] == year
                    and v["receiver_code"] == receiver_code
                    and v["status"] == "withdrawn"
                ),
                None,
            )
            if withdrawn is None:
                raise CorrectionError("缺少已撤回的旧版，无法建立更正版本链")
            open_withdrawal = next(
                (
                    w
                    for w in ledger["withdrawal_receipts"]
                    if w["version_no"] == withdrawn["version_no"]
                    and w["status"] == "issued"
                ),
                None,
            )
            if open_withdrawal is not None:
                raise CorrectionError(
                    f"撤回回执{open_withdrawal['withdrawal_no']}尚未办结，"
                    "接收单位完成追回或更正归档后才能发布新版"
                )
            ledger["counters"]["version"] += 1
            new_no = (
                f"PUB-{year.replace('年度', '')}-{receiver_code}"
                f"-R{ledger['counters']['version']}"
            )
            new_version = {
                "version_no": new_no,
                "year": year,
                "receiver_code": receiver_code,
                "receiver": withdrawn["receiver"],
                "issuer": withdrawn["issuer"],
                "summary_ref": summary_ref.strip(),
                "reporting_ref": (reporting_ref or withdrawn.get("reporting_ref") or "").strip()
                or None,
                "status": "current",
                "current": True,
                "published_at": _today(),
                "withdrawal_no": None,
                "replaced_by": None,
                "changes": (changes or "").strip() or "年度总结更正后重新发布",
            }
            ledger["published_versions"].append(new_version)
            withdrawn["status"] = "superseded"
            withdrawn["replaced_by"] = new_no
            for w in ledger["withdrawal_receipts"]:
                if w["version_no"] == withdrawn["version_no"] and w["new_version_no"] is None:
                    w["new_version_no"] = new_no
            self._assert_single_current(ledger)
            return {"version": new_version, "replaces": withdrawn["version_no"]}

    # ── 查询：原号查撤回关联、归档核对、现行版本 ─────────────────────

    def lookup_receipt(self, receipt_no: str) -> dict[str, Any]:
        """凭原签领/撤回编号查阅关联的接收事项与归档去向。"""
        receipt_no = (receipt_no or "").strip()
        with store.edit(MODULE):
            ledger = self._ledger()
            signoff = self._find_signoff(ledger, receipt_no)
            withdrawal = self._find_withdrawal(ledger, receipt_no)
            if signoff is None and withdrawal is None:
                raise CorrectionError(f"编号{receipt_no}查不到任何签领或撤回凭据")
            result: dict[str, Any] = {"query": receipt_no}
            if signoff is not None:
                version = self._find_version(ledger, signoff["version_no"])
                result["signoff"] = signoff
                result["version"] = version
                result["reporting"] = self._read_reporting(signoff.get("reporting_ref"))
                result["withdrawal"] = (
                    self._find_withdrawal(ledger, signoff["withdrawal_no"])
                    if signoff.get("withdrawal_no")
                    else None
                )
                result["current_version"] = self._current_of(
                    ledger, signoff["year"], signoff["receiver_code"]
                )
            if withdrawal is not None:
                result["withdrawal"] = withdrawal
                result["version"] = self._find_version(ledger, withdrawal["version_no"])
                result["current_version"] = self._current_of(
                    ledger, withdrawal["year"], withdrawal["receiver_code"]
                )
            return result

    def archive_view(self, *, year: str | None = None, receiver_code: str | None = None) -> dict[str, Any]:
        """接收单位打开已完成归档核对：每家仅一份材料可作为现行版本。"""
        with store.edit(MODULE):
            ledger = self._ledger()
            versions = [
                v
                for v in ledger["published_versions"]
                if (not year or v["year"] == year.strip())
                and (not receiver_code or v["receiver_code"] == receiver_code.strip())
            ]
            items = []
            for v in versions:
                items.append(
                    {
                        "version_no": v["version_no"],
                        "year": v["year"],
                        "receiver_code": v["receiver_code"],
                        "receiver": v["receiver"],
                        "status": v["status"],
                        "current": v["current"],
                        "usable_as_current": bool(v["current"]),
                        "summary_ref": v["summary_ref"],
                        "reporting_ref": v.get("reporting_ref"),
                        "withdrawal_no": v.get("withdrawal_no"),
                        "replaced_by": v.get("replaced_by"),
                        "signoffs": [
                            s["signoff_no"]
                            for s in ledger["signoff_receipts"]
                            if s["version_no"] == v["version_no"]
                        ],
                    }
                )
            current_pairs = {
                (v["year"], v["receiver_code"])
                for v in ledger["published_versions"]
                if v["current"]
            }
            return {
                "items": items,
                "current_count": len(current_pairs),
                "rule": "同一接收单位同一年度仅一份 current 材料可作为现行版本，其余版本留痕只读",
            }

    def versions(self, *, year: str | None = None, receiver_code: str | None = None) -> list[dict[str, Any]]:
        with store.edit(MODULE):
            ledger = self._ledger()
            return [
                v
                for v in ledger["published_versions"]
                if (not year or v["year"] == year.strip())
                and (not receiver_code or v["receiver_code"] == receiver_code.strip())
            ]

    def signoffs(self, *, year: str | None = None, receiver_code: str | None = None) -> list[dict[str, Any]]:
        with store.edit(MODULE):
            ledger = self._ledger()
            return [
                s
                for s in ledger["signoff_receipts"]
                if (not year or s["year"] == year.strip())
                and (not receiver_code or s["receiver_code"] == receiver_code.strip())
            ]

    def withdrawals(self, *, year: str | None = None, receiver_code: str | None = None) -> list[dict[str, Any]]:
        with store.edit(MODULE):
            ledger = self._ledger()
            return [
                w
                for w in ledger["withdrawal_receipts"]
                if (not year or w["year"] == year.strip())
                and (not receiver_code or w["receiver_code"] == receiver_code.strip())
            ]

    # ── 信息报送旧入口拦截：撤回后旧办理入口必须收回 ─────────────────

    def guard_reporting_action(self, reporting_id: int, action: str) -> None:
        """信息报送动作前的跨模块校验，只拦截指向已撤回版本的旧签领入口。"""
        if action != "确认报送":
            return
        entry = store.find("data_reporting", reporting_id)
        if entry is None:
            return
        version_no = entry.get("关联发布版本")
        if not version_no:
            return
        ledger = self._ledger()
        version = self._find_version(ledger, version_no)
        if version is None:
            return
        if version["status"] == "withdrawn":
            raise CorrectionError(
                f"该签领事项对应版本{version_no}已被撤回回执{version['withdrawal_no']}撤回，"
                "旧办理入口已收回；请到「年度总结更正」凭撤回回执办理追回/更正后再签领新版"
            )
        if version["status"] == "superseded":
            current = self._current_of(ledger, version["year"], version["receiver_code"])
            current_no = current["version_no"] if current else "更正版"
            raise CorrectionError(
                f"该签领事项对应版本{version_no}已被{current_no}替代，旧入口关闭，请签领现行版本"
            )

    # ── 内部工具 ──────────────────────────────────────────────────────

    def _resolve_signoff_target(
        self,
        ledger: dict[str, Any],
        year: str,
        receiver_code: str,
        version_no: str,
    ) -> dict[str, Any]:
        if version_no:
            version = self._find_version(ledger, version_no)
            if version is None:
                raise CorrectionError(f"发布版本{version_no}不存在")
            if version["year"] != year or version["receiver_code"] != receiver_code:
                raise CorrectionError("指定版本与年度或接收单位不匹配")
        else:
            version = self._find_current(ledger, year, receiver_code)
            if version is None:
                raise CorrectionError(
                    f"{year}接收单位{receiver_code}当前没有可签领的现行版本"
                )
        late = version["status"] == "withdrawn"
        if version["status"] == "superseded":
            current = self._current_of(ledger, year, receiver_code)
            raise CorrectionError(
                f"版本{version['version_no']}已被替代，"
                f"请签领现行版本{current['version_no'] if current else ''}"
            )
        return {"version": version, "late": late}

    @staticmethod
    def _find_current(ledger: dict[str, Any], year: str, receiver_code: str):
        return next(
            (
                v
                for v in ledger["published_versions"]
                if v["year"] == year
                and v["receiver_code"] == receiver_code
                and v["current"]
            ),
            None,
        )

    @staticmethod
    def _current_of(ledger: dict[str, Any], year: str, receiver_code: str):
        return next(
            (
                v
                for v in ledger["published_versions"]
                if v["year"] == year
                and v["receiver_code"] == receiver_code
                and v["current"]
            ),
            None,
        )

    @staticmethod
    def _find_version(ledger: dict[str, Any], version_no: str):
        return next(
            (v for v in ledger["published_versions"] if v["version_no"] == version_no),
            None,
        )

    @staticmethod
    def _find_signoff(ledger: dict[str, Any], signoff_no: str):
        return next(
            (s for s in ledger["signoff_receipts"] if s["signoff_no"] == signoff_no),
            None,
        )

    @staticmethod
    def _find_withdrawal(ledger: dict[str, Any], withdrawal_no: str):
        return next(
            (
                w
                for w in ledger["withdrawal_receipts"]
                if w["withdrawal_no"] == withdrawal_no
            ),
            None,
        )

    @staticmethod
    def _assert_single_current(ledger: dict[str, Any]) -> None:
        seen: set[tuple[str, str]] = set()
        for v in ledger["published_versions"]:
            if not v["current"]:
                continue
            key = (v["year"], v["receiver_code"])
            if key in seen:
                raise CorrectionError(
                    f"接收单位{v['receiver_code']}在{v['year']}同时存在两份现行版本，事务回滚"
                )
            seen.add(key)
        effective: set[tuple[str, str]] = set()
        for s in ledger["signoff_receipts"]:
            if not s["effective"]:
                continue
            key = (s["year"], s["receiver_code"])
            if key in effective:
                raise CorrectionError(
                    f"接收单位{s['receiver_code']}在{s['year']}存在两份有效签领，事务回滚"
                )
            effective.add(key)

    @staticmethod
    def _read_reporting(reporting_ref: str | None) -> dict[str, Any] | None:
        if not reporting_ref or "#" not in reporting_ref:
            return None
        module, raw_id = reporting_ref.split("#", 1)
        if not raw_id.isdigit():
            return None
        entry = store.find(module, int(raw_id))
        return entry

    def _sync_reporting_status(self, version: dict[str, Any], status: str) -> None:
        """签领落库后把信息报送接收事项投影到对应状态（独立事务，失败不影响台账）。"""
        ref = version.get("reporting_ref")
        if not ref or "#" not in ref:
            return
        module, raw_id = ref.split("#", 1)
        if not raw_id.isdigit() or module != "data_reporting":
            return
        with store.edit(module):
            entry = store.find(module, int(raw_id))
            if entry is not None:
                entry["status"] = status
                entry["pending"] = status != "已接收"


correction_service = SummaryCorrectionService()
