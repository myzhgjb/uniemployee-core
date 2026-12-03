"""人工审批门禁：读操作自动放行，敏感操作挂起等待人工决定。"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from .audit import AuditTrail


@dataclass
class ApprovalDecision:
    """门禁判断结果：auto=自动执行完毕；pending=已挂起等审批。"""

    mode: str
    result: str
    request_id: str = ""


@dataclass
class ApprovalRequest:
    """一条审批单。"""

    request_id: str
    employee: str
    action: str
    payload: dict
    reason: str
    status: str = "pending"
    approver: str = ""
    result: str = ""
    created_at: float = 0.0
    decided_at: float = 0.0


class ApprovalGate:
    """审批门禁：与审计链联动，所有决策留痕。"""

    def __init__(self, auto_actions: set[str] | None = None, audit: AuditTrail | None = None) -> None:
        # 默认只读类动作自动执行；写/对外动作必须审批。
        self.auto_actions = auto_actions or {"search_kb", "draft_reply", "archive_memory"}
        self.audit = audit
        self.requests: dict[str, ApprovalRequest] = {}
        self._executors: dict[str, Callable[[], str]] = {}

    def guard(self, employee: str, action: str, payload: dict,
              executor: Callable[[], str], reason: str = "") -> ApprovalDecision:
        """判断是否放行：自动类立即执行，敏感类生成审批单。"""
        if action in self.auto_actions:
            result = executor()
            if self.audit:
                self.audit.append(employee, "auto_gate", f"{action} 自动放行: {result}")
            return ApprovalDecision("auto", result)

        req = ApprovalRequest(
            request_id=str(uuid.uuid4())[:8], employee=employee, action=action,
            payload=dict(payload), reason=reason or f"{action} 属于敏感操作",
            created_at=time.time(),
        )
        self.requests[req.request_id] = req
        self._executors[req.request_id] = executor
        if self.audit:
            self.audit.append(employee, "approval_request", f"审批单 {req.request_id}: {req.reason}")
        return ApprovalDecision("pending", f"已挂起，等待人工审批（{req.request_id}）", req.request_id)

    def approve(self, request_id: str, approver: str) -> ApprovalRequest:
        req = self.get(request_id)
        if req.status != "pending":
            raise ValueError(f"审批单 {request_id} 状态为 {req.status}，不能重复批准")
        req.status = "approved"
        req.approver = approver
        req.decided_at = time.time()
        if self.audit:
            self.audit.append(req.employee, "approved", f"{approver} 批准 {request_id}")
        try:
            req.result = self._executors[request_id]()
        except Exception as exc:
            req.status = "execution_failed"
            req.result = f"执行失败: {exc}"
            if self.audit:
                self.audit.append(req.employee, "execution_failed", f"{request_id}: {exc}", False)
            return req
        req.status = "executed"
        if self.audit:
            self.audit.append(req.employee, "executed", f"{request_id} 执行完成: {req.result}")
        return req

    def reject(self, request_id: str, approver: str, reason: str = "") -> ApprovalRequest:
        req = self.get(request_id)
        if req.status != "pending":
            raise ValueError(f"审批单 {request_id} 状态为 {req.status}，不能重复拒绝")
        req.status = "rejected"
        req.approver = approver
        req.result = reason or "人工拒绝"
        req.decided_at = time.time()
        if self.audit:
            self.audit.append(req.employee, "rejected", f"{approver} 拒绝 {request_id}: {req.result}", False)
        return req

    def get(self, request_id: str) -> ApprovalRequest:
        if request_id not in self.requests:
            raise KeyError(f"审批单不存在: {request_id}")
        return self.requests[request_id]

    def stats(self) -> dict:
        counts: dict[str, int] = {}
        for req in self.requests.values():
            counts[req.status] = counts.get(req.status, 0) + 1
        return {"total": len(self.requests), "by_status": counts}
