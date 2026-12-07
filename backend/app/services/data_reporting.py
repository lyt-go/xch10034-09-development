"""信息报送领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

年度总结发布后，信息报送里的签领事项仍可能挂着旧版办理入口；
这里在动作执行前先问更正台账，指向已撤回/已替代版本的旧入口一律拦下，
引导办理人员到「年度总结更正」凭撤回签领回执办理后再签领新版。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.errors import CorrectionError
from app.services.summary_correction import correction_service


class DataReportingService(BaseModuleService):
    MODULE = "data_reporting"
    ENTITY = "报送档案"
    OPERATION_TERM = "编制信息"
    ACTION_HOLD = None
    LIST_FIELDS = ["报送单位", "报送内容", "报送时间", "接收单位", "是否及时", "报送人", "报送日期", "备注说明"]
    REQUIRED_FIELDS = ["报送单位", "报送内容", "报送时间"]
    STATUS_ORDER = ["待报送", "已报送", "已接收", "退回重报"]
    ACTION_RULES = {"编制信息": "已报送", "确认报送": "已接收", "接收确认": "退回重报", "退回修正": "待报送"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        correction_service.guard_reporting_action(entry_id, action)
        return super()._run_action(entry_id, action)
