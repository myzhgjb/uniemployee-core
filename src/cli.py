"""UniEmployee 命令行演示入口。

用法：
  python -m src.cli demo    # 定义员工 -> 绑定技能与 SOP -> 处理请求 -> 审批 -> 审计链
  python -m src.cli audit   # 打印最近一次演示的审计链（内存态，需在同一进程内）
"""

from __future__ import annotations

import sys

from .employee import DigitalEmployee
from .workflow import Step


def build_employee() -> DigitalEmployee:
    """构造一个客服数字员工：注册技能、写入知识、绑定 SOP。"""
    emp = DigitalEmployee("cs-001", "小服", "customer-service")

    # 技能 1：检索知识库
    def search_kb(query: str) -> str:
        hits = emp.knowledge.search(query, top_k=1)
        return f"命中《{hits[0]['title']}》(score={hits[0]['score']})" if hits else "知识库未命中"

    # 技能 2：起草回复。故意前两次失败，验证 SOP 的重试能力。
    attempts = {"draft": 0}

    def draft_reply(query: str, hit: str = "") -> str:
        attempts["draft"] += 1
        if attempts["draft"] <= 2:
            raise RuntimeError("模板服务暂时不可用")
        return f"已起草回复：关于「{query}」，参考 {hit}，预计 1-3 个工作日到账"

    # 技能 3：发起退款（敏感动作，必须人工审批）
    def issue_refund(order_id: str, amount: str) -> str:
        return f"订单 {order_id} 已退款 ¥{amount}"

    # 技能 4：归档长期记忆
    def archive_memory(employee: str, key: str, value: str) -> str:
        emp.memory.remember(employee, key, value)
        return f"记忆已归档: {key}"

    emp.skills.register("search_kb", "1.0.0", "检索知识库", search_kb, {"read"})
    emp.skills.register("draft_reply", "1.0.0", "起草客户回复", draft_reply, {"write"})
    emp.skills.register("issue_refund", "2.0.0", "发起退款", issue_refund, {"payment"})
    emp.skills.register("issue_refund", "2.1.0", "发起退款（加强校验）", issue_refund, {"payment"})
    emp.skills.register("archive_memory", "1.0.0", "写入长期记忆", archive_memory, {"memory"})

    emp.knowledge.add(
        "kb-refund-01", "退款政策",
        "客户可在签收后七天内申请退款，审核通过后 1-3 个工作日到账。",
        {"退款", "售后"},
    )
    emp.knowledge.add(
        "kb-ship-01", "配送时效",
        "同城订单次日达，跨城订单 2-4 天送达。",
        {"配送"},
    )

    emp.define_sop(
        "customer-refund",
        [
            Step("检索知识库", "search_kb", {"query": "{query}"}),
            Step("起草回复", "draft_reply", {"query": "{query}", "hit": "{检索知识库}"}, retry=3),
            Step("退款审批", "issue_refund", {"order_id": "A100", "amount": "299"}, sensitive=True),
            Step("归档记忆", "archive_memory", {"employee": emp.employee_id, "key": "last_case", "value": "{起草回复}"}),
        ],
        "客服退款标准作业流程",
    )
    return emp


def demo() -> None:
    """一条命令展示数字员工平台的完整闭环。"""
    print("=" * 56 + "\nUniEmployee mini — 数字员工平台核心能力演示\n" + "=" * 56)

    emp = build_employee()

    # [1] 技能与版本
    print(f"\n[1] 定义客服员工并注册技能（含版本）\n  员工: {emp.name} ({emp.employee_id}) 角色: {emp.role}")
    for name in emp.skills.names():
        print(f"  {name:<15} 版本 {emp.skills.versions(name)}  调用 {emp.skills.stats()[name]} 次")

    # [2] 知识与 SOP
    hit = emp.knowledge.search("退款 政策", top_k=1)[0]
    print(f"\n[2] 绑定知识库与 SOP\n  知识文档 {emp.knowledge.size()} 篇"
          f"\n  检索「退款 政策」: {hit['title']} (score={hit['score']})"
          "\n  SOP customer-refund: 检索知识库 → 起草回复 → 退款审批 → 归档记忆")

    # [3] 处理请求
    query = "订单 A100 想退款 299 元"
    run = emp.handle("customer-refund", query)
    print(f"\n[3] 处理客户请求（含失败重试）\n  请求: {query}  run={run.run_id}")
    for name, result in run.step_results.items():
        print(f"  OK   {name}: {result}")
    print(f"  当前状态: {run.status}")
    if run.status == "awaiting_approval":
        print(f"  HOLD 敏感步骤「{run.waiting_step}」已挂起 -> 审批单 {run.waiting_approval}")

    # [4] 人工审批与恢复
    if run.status == "awaiting_approval":
        req = emp.approval.get(run.waiting_approval)
        run = emp.approve(run, "管理员-李四")
        print(f"\n[4] 人工审批与工作流恢复\n  审批单 {req.request_id}: {req.reason}"
              f"\n  管理员-李四 批准，审批单状态: {req.status}"
              f"\n  剩余步骤继续执行，工作流状态: {run.status}"
              f"\n  退款结果: {run.step_results['退款审批']}")

    # [5] 记忆与审计链
    print(f"\n[5] 长期记忆与全链路审计\n"
          f"  last_query: {emp.memory.recall(emp.employee_id, 'last_query')}\n"
          f"  last_case : {emp.memory.recall(emp.employee_id, 'last_case')[:40]}...\n"
          f"  审计链 {len(emp.audit)} 条，完整性校验: {emp.audit.verify()}")
    print("\n".join(f"  {line}" for line in emp.audit.render()[:12]))

    # [6] 快照
    snap = emp.snapshot()
    print(f"\n[6] 员工全景快照\n  技能调用: {snap['skills']}\n  审批单: {snap['approvals']}"
          f"\n  审计: {snap['audit']}\n"
          "\n演示结束：技能版本化 → SOP 重试 → 敏感审批 → 记忆隔离 → 审计可追溯。")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "demo"
    if cmd == "demo":
        demo()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
