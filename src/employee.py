"""数字员工门面：把技能、SOP、知识、记忆、审批与审计组装成一个员工。"""

from __future__ import annotations

from dataclasses import dataclass, field

from .approval import ApprovalGate
from .audit import AuditTrail
from .knowledge import KnowledgeStore
from .memory import MemoryStore
from .skills import SkillRegistry
from .workflow import Step, WorkflowEngine, WorkflowRun


@dataclass
class DigitalEmployee:
    """一个数字员工实例。"""

    employee_id: str
    name: str
    role: str
    skills: SkillRegistry = field(default_factory=SkillRegistry)
    knowledge: KnowledgeStore = field(default_factory=KnowledgeStore)
    memory: MemoryStore = field(default_factory=MemoryStore)
    audit: AuditTrail = field(default_factory=AuditTrail)
    approval: ApprovalGate = field(default_factory=lambda: ApprovalGate(audit=None))
    engine: WorkflowEngine | None = None

    def __post_init__(self) -> None:
        # 门禁必须共享同一条审计链，否则审批决策无法追溯。
        self.approval.audit = self.audit
        self.engine = WorkflowEngine(self.skills, self.approval, self.audit)
        self.audit.append(self.employee_id, "employee_created", f"{self.name}（{self.role}）上岗")

    def define_sop(self, name: str, steps: list[Step], description: str = "") -> None:
        self.engine.define(name, steps, description)

    def handle(self, sop_name: str, query: str) -> WorkflowRun:
        """处理一次请求：记审计、写短期记忆、运行 SOP。"""
        self.memory.remember(self.employee_id, "last_query", query)
        self.audit.append(self.employee_id, "request", f"收到请求: {query}")
        return self.engine.start(sop_name, self.employee_id, {"query": query})

    def approve(self, run: WorkflowRun, approver: str) -> WorkflowRun:
        self.approval.approve(run.waiting_approval, approver)
        return self.engine.resume(run, approver)

    def reject(self, run: WorkflowRun, approver: str, reason: str = "") -> WorkflowRun:
        return self.engine.reject(run, approver, reason)

    def snapshot(self) -> dict:
        valid, broken = self.audit.verify()
        return dict(
            employee=dict(id=self.employee_id, name=self.name, role=self.role),
            skills=self.skills.stats(), knowledge_docs=self.knowledge.size(),
            memory=self.memory.stats(), approvals=self.approval.stats(),
            audit=dict(entries=len(self.audit), chain_valid=valid, broken_at=broken),
        )
