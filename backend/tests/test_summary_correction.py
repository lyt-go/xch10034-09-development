"""年度总结更正手续的领域与接口测试。

只用标准库 unittest，每个用例重建一份临时 SQLite，保证相互隔离。
覆盖题目主线：甲已签旧版、乙撤回前点击签领但应答迟到、编制人发起更正、
只撤回指定年度/单位、原凭据留痕、追回/更正归档后再签领、每家仅一份现行版本。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="workbench_test_")
os.environ.setdefault("WORKBENCH_DB", str(Path(_TMP_DIR) / "test.sqlite3"))

from app.routers import correction as correction_router  # noqa: E402
from app.routers.resource import run_action  # noqa: E402
from app.schemas import ActionPayload, SignoffPayload, WithdrawalPayload  # noqa: E402
from app.services.errors import CorrectionError  # noqa: E402
from app.services.summary_correction import correction_service as cs  # noqa: E402
from app.store import store  # noqa: E402


def reset_db() -> None:
    Path(os.environ["WORKBENCH_DB"]).unlink(missing_ok=True)
    store.__init__()
    cs.bootstrap()


class SummaryCorrectionTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_db()

    # ── 场景主线 ──────────────────────────────────────────────────────

    def test_full_correction_scenario(self) -> None:
        # 初始：甲已签领（有效），乙的签领应答在途
        a_signoff = cs.lookup_receipt("SIGN-2026-A-1")["signoff"]
        self.assertTrue(a_signoff["effective"])
        b_inflight = cs.lookup_receipt("SIGN-2026-B-1")["signoff"]
        self.assertEqual(b_inflight["status"], "stale_late")
        self.assertIsNone(b_inflight["signed_at"])

        # 编制人只撤回 2026 年度发往 B、再撤回发往 A 的发布版本
        wd_b = cs.issue_withdrawal(
            year="2026年度", receiver_code="B", reason="数据更正", operator="年总编"
        )["receipt"]
        wd_a = cs.issue_withdrawal(
            year="2026年度", receiver_code="A", reason="数据更正", operator="年总编"
        )["receipt"]
        self.assertTrue(wd_b["withdrawal_no"].startswith("WD-2026-B-"))
        self.assertEqual(cs.versions(year="2026年度", receiver_code="B")[0]["status"], "withdrawn")

        # 乙迟到的旧签领应答到达：登记为晚到失效，不产生第二份现行版本
        settled = cs.settle_late_signoff(signoff_no="SIGN-2026-B-1")["receipt"]
        self.assertEqual(settled["status"], "stale_late")
        self.assertFalse(settled["effective"])
        self.assertEqual(settled["withdrawal_no"], wd_b["withdrawal_no"])

        # 乙在信息报送的旧办理入口已被收回
        result = run_action("data_reporting", 5, ActionPayload(action="确认报送"))
        self.assertFalse(result.ok)
        self.assertIn("旧办理入口已收回", result.message)

        # 撤回后再到达的旧版签领：留痕但失效
        late = cs.record_signoff(
            year="2026年度", receiver_code="B", version_no="PUB-2026-B"
        )["receipt"]
        self.assertEqual(late["status"], "stale_late")
        self.assertFalse(late["effective"])

        # 甲已完成的签领仍可凭原编号查阅，引用与去向保留
        lookup = cs.lookup_receipt("SIGN-2026-A-1")
        self.assertEqual(lookup["signoff"]["status"], "invalidated")
        self.assertEqual(lookup["withdrawal"]["withdrawal_no"], wd_a["withdrawal_no"])
        self.assertEqual(lookup["reporting"]["id"], 4)
        self.assertEqual(lookup["version"]["version_no"], "PUB-2026-A")

        # 其他年度（2025）归档不受影响，仍可读且仍是现行
        v2025 = cs.versions(year="2025年度")[0]
        self.assertTrue(v2025["current"])
        self.assertEqual(v2025["status"], "current")

        # 撤回未办结前不允许发布更正版
        with self.assertRaises(CorrectionError):
            cs.publish_corrected_version(
                year="2026年度", receiver_code="A", summary_ref="annual_summary#1"
            )

        # 接收员凭原签领凭据办理：甲更正归档、乙追回
        resolved_a = cs.resolve_withdrawal(
            withdrawal_no=wd_a["withdrawal_no"],
            resolution="correction_filed",
            evidence_signoff="SIGN-2026-A-1",
        )["receipt"]
        resolved_b = cs.resolve_withdrawal(
            withdrawal_no=wd_b["withdrawal_no"], resolution="retrieved"
        )["receipt"]
        self.assertEqual(resolved_a["status"], "correction_filed")
        self.assertEqual(resolved_b["status"], "retrieved")
        self.assertEqual(resolved_a["evidence_signoff"], "SIGN-2026-A-1")

        # 办结后才能发布更正版，旧版转为 superseded 并保留 replaced_by 链
        new_a = cs.publish_corrected_version(
            year="2026年度", receiver_code="A", summary_ref="annual_summary#1",
            changes="修订免疫密度",
        )
        new_b = cs.publish_corrected_version(
            year="2026年度", receiver_code="B", summary_ref="annual_summary#2",
            changes="修订疫情次数",
        )
        self.assertEqual(new_a["replaces"], "PUB-2026-A")
        old_a = cs.versions(year="2026年度", receiver_code="A")
        self.assertEqual({v["status"] for v in old_a}, {"superseded", "current"})
        self.assertEqual(
            next(v for v in old_a if v["status"] == "superseded")["replaced_by"],
            new_a["version"]["version_no"],
        )

        # 接收单位签领新版；重复签领幂等沿用原号
        first = cs.record_signoff(year="2026年度", receiver_code="A")["receipt"]
        again = cs.record_signoff(year="2026年度", receiver_code="A")["receipt"]
        self.assertEqual(first["signoff_no"], again["signoff_no"])
        cs.record_signoff(year="2026年度", receiver_code="B")

        # 信息报送接收事项已随新版签领投影为已接收
        self.assertEqual(store.find("data_reporting", 5)["status"], "已接收")

        # 每家、每年度仅一份材料可作为现行版本，仅一份有效签领
        archive = cs.archive_view()
        current_pairs = [
            (it["year"], it["receiver_code"]) for it in archive["items"] if it["usable_as_current"]
        ]
        self.assertEqual(len(current_pairs), len(set(current_pairs)))
        effective = [
            (s["year"], s["receiver_code"]) for s in cs.signoffs() if s["effective"]
        ]
        self.assertEqual(len(effective), len(set(effective)))
        self.assertEqual(
            set(effective), {("2026年度", "A"), ("2026年度", "B")}
        )

        # 撤回号也能反查关联接收事项与现行去向
        back = cs.lookup_receipt(wd_b["withdrawal_no"])
        self.assertEqual(back["version"]["version_no"], "PUB-2026-B")
        self.assertEqual(back["current_version"]["version_no"], new_b["version"]["version_no"])

    # ── 交错：撤回前迟到应答先于撤回落库 ─────────────────────────────

    def test_late_reply_arriving_before_withdrawal_becomes_effective(self) -> None:
        # 撤回尚未发生时迟到应答到达：在途签领转为有效
        settled = cs.settle_late_signoff(signoff_no="SIGN-2026-B-1")["receipt"]
        self.assertEqual(settled["status"], "effective")
        self.assertTrue(settled["current_version"])

        # 之后编制人撤回：有效签领被作废，但原编号与去向保留
        wd = cs.issue_withdrawal(
            year="2026年度", receiver_code="B", reason="更正", operator="年总编"
        )["receipt"]
        signoff = cs.lookup_receipt("SIGN-2026-B-1")["signoff"]
        self.assertEqual(signoff["status"], "invalidated")
        self.assertFalse(signoff["effective"])
        self.assertEqual(signoff["withdrawal_no"], wd["withdrawal_no"])
        self._assert_unique_current_and_effective()

    def test_withdrawn_signoff_never_becomes_second_current(self) -> None:
        cs.issue_withdrawal(
            year="2026年度", receiver_code="B", reason="更正", operator="年总编"
        )
        for _ in range(3):
            receipt = cs.record_signoff(
                year="2026年度", receiver_code="B", version_no="PUB-2026-B"
            )["receipt"]
            self.assertFalse(receipt["effective"])
            self.assertFalse(receipt["current_version"])
        self._assert_unique_current_and_effective()

    # ── 撤回范围与重复撤回 ───────────────────────────────────────────

    def test_withdrawal_scoped_to_year_and_receiver(self) -> None:
        cs.issue_withdrawal(
            year="2026年度", receiver_code="A", reason="更正", operator="年总编"
        )
        # 同年度另一家单位、以及其他年度的版本都仍是现行
        self.assertTrue(cs.versions(year="2026年度", receiver_code="B")[0]["current"])
        self.assertTrue(cs.versions(year="2025年度", receiver_code="A")[0]["current"])
        self.assertFalse(cs.versions(year="2026年度", receiver_code="A")[0]["current"])

    def test_duplicate_withdrawal_rejected(self) -> None:
        cs.issue_withdrawal(
            year="2026年度", receiver_code="A", reason="更正", operator="年总编"
        )
        with self.assertRaises(CorrectionError):
            cs.issue_withdrawal(
                year="2026年度", receiver_code="A", reason="再撤", operator="年总编"
            )

    def test_evidence_must_match_withdrawal_scope(self) -> None:
        wd = cs.issue_withdrawal(
            year="2026年度", receiver_code="A", reason="更正", operator="年总编"
        )["receipt"]
        with self.assertRaises(CorrectionError):
            cs.resolve_withdrawal(
                withdrawal_no=wd["withdrawal_no"],
                resolution="retrieved",
                evidence_signoff="SIGN-2026-B-1",
            )

    # ── 路由层回执约定 ────────────────────────────────────────────────

    def test_router_returns_ok_false_for_business_guard(self) -> None:
        cs.issue_withdrawal(
            year="2026年度", receiver_code="B", reason="更正", operator="年总编"
        )
        payload = WithdrawalPayload(
            year="2026年度", receiver_code="B", reason="x", operator="y"
        )
        repeated = correction_router.issue_withdrawal(payload)
        self.assertFalse(repeated["ok"])

        signoff = correction_router.record_signoff(
            SignoffPayload(year="2026年度", receiver_code="B", version_no="PUB-2026-B")
        )
        self.assertTrue(signoff["ok"])
        self.assertFalse(signoff["data"]["receipt"]["effective"])

    def test_normal_reporting_entries_not_blocked(self) -> None:
        # 没有挂发布版本的普通报送事项不受更正规则影响
        ok = run_action("data_reporting", 1, ActionPayload(action="确认报送"))
        self.assertTrue(ok.ok)

    def test_runtime_ledger_excluded_from_overview(self) -> None:
        overview = store.overview()
        names = {module["name"] for module in overview["modules"]}
        self.assertNotIn("summary_correction", names)
        self.assertEqual(len(names), len(store.module_names()))

    # ── 工具 ──────────────────────────────────────────────────────────

    def _assert_unique_current_and_effective(self) -> None:
        currents = [
            (v["year"], v["receiver_code"]) for v in cs.versions() if v["current"]
        ]
        self.assertEqual(len(currents), len(set(currents)))
        effective = [
            (s["year"], s["receiver_code"]) for s in cs.signoffs() if s["effective"]
        ]
        self.assertEqual(len(effective), len(set(effective)))


if __name__ == "__main__":
    unittest.main()
