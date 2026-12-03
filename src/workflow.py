"""SOP 工作流引擎：按序执行步骤，失败重试，敏感步骤走审批并支持恢复。

状态流转：running -> awaiting_approval -> running -> done
                  \\-> failed（步骤失败或人工拒绝）
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from .approval import ApprovalGate
from .audit import AuditTrail
from .skills import SkillRegistry


@dataclass
class Step:
    """SOP 中的一个步骤。"""

    name: str
    skill: str
    inputs: dict = field(default_factory=dict)
    retry: int = 0  # 失败额外重试次数
    sensitive: bool = False  # 是否需要人工审批


@dataclass
class Workflow:
    """一条 SOP：有名字和有序步骤列表。"""

    name: str
    steps: list[Step]
    description: str = ""


@dataclass
class WorkflowRun:
    """一次工作流执行的完整状态。"""

    run_id: str
    workflow_name: str
    employee_id: str
    status: str = "running"
    step_results: dict[str, str] = field(default_factory=dict)
    completed_steps: int = 0
    waiting_approval: str = ""
    waiting_step: str = ""
    context: dict[str, str] = field(default_factory=dict)
    error: str = ""


class WorkflowEngine:
    """按序编排步骤、重试失败、敏感步骤门禁、审批后恢复。"""

    def __init__(self, skills: SkillRegistry, approval: ApprovalGate, audit: AuditTrail) -> None:
        self.skills = skills
        self.approval = approval
        self.audit = audit
        self.workflows: dict[str, Workflow] = {}

    def define(self, name: str, steps: list[Step], description: str = "") -> Workflow:
        if name in self.workflows:
            raise ValueError(f"SOP 已存在: {name}")
        if not steps:
            raise ValueError("SOP 至少需要一个步骤")
        wf = Workflow(name=name, steps=steps, description=description)
        self.workflows[name] = wf
        self.audit.append("system", "workflow_defined", f"定义 SOP「{name}」，{len(steps)} 步")
        return wf

    def start(self, name: str, employee_id: str, context: dict[str, str]) -> WorkflowRun:
        wf = self.workflows.get(name)
        if wf is None:
            raise KeyError(f"SOP 不存在: {name}")
        run = WorkflowRun(
            run_id=str(uuid.uuid4())[:8], workflow_name=name,
            employee_id=employee_id, context=dict(context),
        )
        self.audit.append(employee_id, "workflow_started", f"运行 SOP「{name}」run={run.run_id}")
        return self._continue(run, wf)

    def resume(self, run: WorkflowRun, approver: str) -> WorkflowRun:
        """审批通过后从挂起点继续往下跑。"""
        if run.status != "awaiting_approval":
            raise ValueError(f"运行 {run.run_id} 未处于等待审批状态")
        req = self.approval.get(run.waiting_approval)
        if req.status != "executed":
            raise ValueError(f"审批单 {req.request_id} 尚未执行完成")
        run.step_results[run.waiting_step] = req.result
        run.context[run.waiting_step] = req.result
        run.completed_steps += 1
        run.waiting_approval = ""
        run.waiting_step = ""
        run.status = "running"
        self.audit.append(run.employee_id, "workflow_resumed", f"{approver} 批准后恢复 {run.run_id}")
        return self._continue(run, self.workflows[run.workflow_name])

    def reject(self, run: WorkflowRun, approver: str, reason: str = "") -> WorkflowRun:
        """人工拒绝：工作流终结，不执行后续步骤。"""
        if run.status != "awaiting_approval":
            raise ValueError(f"运行 {run.run_id} 未处于等待审批状态")
        self.approval.reject(run.waiting_approval, approver, reason)
        run.status = "failed"
        run.error = f"人工拒绝: {reason or '无理由'}"
        run.waiting_step, run.waiting_approval = "", ""
        return run

    def _continue(self, run: WorkflowRun, wf: Workflow) -> WorkflowRun:
        """从 run.completed_steps 开始顺序执行剩余步骤。"""
        for step in wf.steps[run.completed_steps:]:
            inputs = self._resolve(step.inputs, run.context)
            if step.sensitive:
                decision = self.approval.guard(
                    employee=run.employee_id,
                    action=step.skill,
                    payload=inputs,
                    reason=f"SOP「{wf.name}」步骤「{step.name}」需人工审批",
                    executor=lambda s=step, i=inputs, r=run: self._call_skill(r, s, i),
                )
                if decision.mode == "pending":
                    run.status = "awaiting_approval"
                    run.waiting_approval = decision.request_id
                    run.waiting_step = step.name
                    self.audit.append(
                        run.employee_id, "workflow_paused",
                        f"{run.run_id} 在步骤「{step.name}」挂起，审批单 {decision.request_id}",
                    )
                    return run
                result = decision.result
            else:
                try:
                    result = self._call_skill(run, step, inputs)
                except Exception as exc:
                    run.status = "failed"
                    run.error = f"步骤「{step.name}」失败: {exc}"
                    self.audit.append(run.employee_id, "workflow_failed", run.error, False)
                    return run

            run.step_results[step.name] = result
            run.context[step.name] = result
            run.completed_steps += 1
            self.audit.append(run.employee_id, "step_done", f"{run.run_id} 步骤「{step.name}」完成: {result}")
        run.status = "done"
        self.audit.append(run.employee_id, "workflow_done", f"{run.run_id} 全部步骤完成")
        return run

    def _call_skill(self, run: WorkflowRun, step: Step, inputs: dict) -> str:
        """调用技能并按 step.retry 重试；每次失败写审计。"""
        last_error = ""
        for attempt in range(step.retry + 1):
            try:
                return self.skills.invoke(step.skill, **inputs)
            except Exception as exc:
                last_error = str(exc)
                self.audit.append(
                    run.employee_id, "retry" if attempt < step.retry else "skill_failed",
                    f"步骤「{step.name}」第 {attempt + 1} 次调用失败: {exc}",
                    attempt < step.retry,
                )
        raise RuntimeError(f"技能 {step.skill} 连续失败 {step.retry + 1} 次: {last_error}")

    @staticmethod
    def _resolve(inputs: dict, context: dict[str, str]) -> dict:
        """把形如 '{query}' 的输入替换为运行时上下文值。"""
        resolved = {}
        for key, value in inputs.items():
            if isinstance(value, str) and "{" in value:
                try:
                    value = value.format(**context)
                except KeyError:
                    pass  # 未知占位符保持原样，便于调试
            resolved[key] = value
        return resolved
