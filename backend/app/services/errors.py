"""年度总结更正子域抛出的可预期业务异常，路由层统一转成 ok=False 回执。"""
from __future__ import annotations


class CorrectionError(Exception):
    """状态机或更正规则不满足时抛出，消息直接面向办理人员。"""
