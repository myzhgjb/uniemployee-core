"""UniEmployee 单元测试：技能注册、SOP 执行、重试、知识检索、记忆隔离、审批门禁、审计完整性。

运行：python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.approval import ApprovalGate  # noqa: E402
from src.audit import AuditTrail  # noqa: E402
from src.cli import build_employee  # noqa: E402
from src.employee import DigitalEmployee  # noqa: E402
from src.knowledge import KnowledgeStore  # noqa: E402
from src.memory import MemoryStore  # noqa: E402
from src.skills import SkillRegistry  # noqa: E402
from src.workflow import Step, WorkflowEngine  # noqa: E402


class TestSkillRegistry(unittest.TestCase):
    def test_register_and_latest_version(self):
        registry = SkillRegistry()
        registry.register("greet", "1.0.0", "旧版", lambda name: f"旧 {name}")
        registry.register("greet", "2.1.0", "新版", lambda name: f"新 {name}")
        self.assertEqual(registry.versions("greet"), ["1.0.0", "2.1.0"])
        self.assertIn("新", registry.invoke("greet", name="A"))
        self.assertIn("旧", registry.invoke("greet", version="1.0.0", name="A"))

    def test_invalid_and_duplicate_version(self):
        registry = SkillRegistry()
        registry.register("s", "1.0.0", "d", lambda: "ok")
        with self.assertRaises(ValueError):
            registry.register("s", "1.0.0", "d", lambda: "ok")
        with self.assertRaises(ValueError):
            registry.register("bad", "v1", "d", lambda: "ok")

    def test_unknown_skill(self):
        with self.assertRaises(KeyError):
            SkillRegistry().invoke("missing")


class TestKnowledgeAndMemory(unittest.TestCase):
    def test_knowledge_search(self):
        store = KnowledgeStore()
        store.add("k1", "退款政策", "签收后七天内可退款", {"退款"})
        store.add("k2", "配送时效", "同城次日达", {"配送"})
        hits = store.search("退款 政策")
        self.assertEqual(hits[0]["doc_id"], "k1")
        self.assertGreater(hits[0]["score"], 0)
        self.assertEqual(store.size(), 2)

    def test_knowledge_miss(self):
        self.assertEqual(KnowledgeStore().search("退款"), [])

    def test_memory_isolation(self):
        memory = MemoryStore()
        memory.remember("emp-1", "color", "蓝色")
        memory.remember("emp-2", "color", "红色")
        self.assertEqual(memory.recall("emp-1", "color"), "蓝色")
        self.assertEqual(memory.recall("emp-2", "color"), "红色")
        self.assertEqual(memory.namespace("emp-3"), {})

    def test_memory_forget_and_copy(self):
        memory = MemoryStore()
        memory.remember("e", "k", "v")
        ns = memory.namespace("e")
        ns["k"] = "changed"
        self.assertEqual(memory.recall("e", "k"), "v")  # 副本不影响内部
        self.assertTrue(memory.forget("e", "k"))
        self.assertFalse(memory.forget("e", "k"))


class TestAuditTrail(unittest.TestCase):
    def test_chain_integrity(self):
        trail = AuditTrail()
        trail.append("e", "start", "开始")
        trail.append("e", "step", "处理")
        self.assertEqual(trail.verify(), (True, 0))
        self.assertEqual(len(list(trail.query(employee="e", action="step"))), 1)

    def test_tamper_detection(self):
        trail = AuditTrail()
        trail.append("e", "start", "开始")
        trail.append("e", "step", "处理")
        trail.records[0].detail = "被篡改"
        valid, broken = trail.verify()
        self.assertFalse(valid)
        self.assertEqual(broken, 1)


class TestApprovalGate(unittest.TestCase):
    def test_auto_action_executes(self):
        gate = ApprovalGate()
        decision = gate.guard("e", "search_kb", {}, lambda: "自动结果")
        self.assertEqual(decision.mode, "auto")
        self.assertEqual(decision.result, "自动结果")

    def test_sensitive_action_pending_then_approved(self):
        audit = AuditTrail()
        gate = ApprovalGate(audit=audit)
        decision = gate.guard("e", "issue_refund", {}, lambda: "已退款", "退款需审批")
        self.assertEqual(decision.mode, "pending")
        gate.approve(decision.request_id, "管理员")
        self.assertEqual(gate.get(decision.request_id).status, "executed")
        self.assertEqual(gate.get(decision.request_id).result, "已退款")

    def test_reject_and_double_decision(self):
        gate = ApprovalGate()
        req_id = gate.guard("e", "pay", {}, lambda: "付款").request_id
        gate.reject(req_id, "管理员", "超预算")
        self.assertEqual(gate.get(req_id).status, "rejected")
        with self.assertRaises(ValueError):
            gate.approve(req_id, "管理员")
        with self.assertRaises(KeyError):
            gate.get("missing")


class TestWorkflowEngine(unittest.TestCase):
    def build_engine(self):
        skills = SkillRegistry()
        skills.register("ok", "1.0.0", "正常技能", lambda value: f"处理:{value}")
        audit = AuditTrail()
        gate = ApprovalGate(auto_actions={"ok"}, audit=audit)
        return WorkflowEngine(skills, gate, audit)

    def test_sequential_sop(self):
        engine = self.build_engine()
        engine.define("sop", [
            Step("第一步", "ok", {"value": "{query}"}),
            Step("第二步", "ok", {"value": "{第一步}"}),
        ])
        run = engine.start("sop", "e", {"query": "hello"})
        self.assertEqual(run.status, "done")
        self.assertEqual(run.step_results["第二步"], "处理:处理:hello")
        self.assertEqual(run.completed_steps, 2)

    def test_retry_then_success(self):
        engine = self.build_engine()
        attempts = {"n": 0}

        def flaky(value: str) -> str:
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise RuntimeError("暂时失败")
            return f"第 {attempts['n']} 次成功: {value}"

        engine.skills.register("flaky", "1.0.0", "会失败两次", flaky)
        engine.define("retry-sop", [Step("重试步骤", "flaky", {"value": "x"}, retry=3)])
        run = engine.start("retry-sop", "e", {})
        self.assertEqual(run.status, "done")
        self.assertIn("第 3 次成功", run.step_results["重试步骤"])
        self.assertEqual(len(list(engine.audit.query(action="retry"))), 2)

    def test_retry_exhausted(self):
        engine = self.build_engine()
        engine.skills.register("always_fail", "1.0.0", "总失败", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        engine.define("bad", [Step("坏步骤", "always_fail", retry=1)])
        run = engine.start("bad", "e", {})
        self.assertEqual(run.status, "failed")
        self.assertIn("boom", run.error)

    def test_pause_and_resume(self):
        engine = self.build_engine()
        engine.skills.register("pay", "1.0.0", "付款", lambda amount: f"已付款 {amount}")
        engine.define("pay-sop", [
            Step("审批付款", "pay", {"amount": "100"}, sensitive=True),
            Step("收尾", "ok", {"value": "{审批付款}"}),
        ])
        run = engine.start("pay-sop", "e", {})
        self.assertEqual(run.status, "awaiting_approval")
        self.assertEqual(run.completed_steps, 0)
        engine.approval.approve(run.waiting_approval, "管理员")
        run = engine.resume(run, "管理员")
        self.assertEqual(run.status, "done")
        self.assertEqual(run.step_results["收尾"], "处理:已付款 100")

    def test_reject_workflow(self):
        engine = self.build_engine()
        engine.skills.register("pay", "1.0.0", "付款", lambda: "付款")
        engine.define("s", [Step("付款", "pay", sensitive=True)])
        run = engine.start("s", "e", {})
        run = engine.reject(run, "管理员", "超预算")
        self.assertEqual(run.status, "failed")
        self.assertIn("超预算", run.error)

    def test_invalid_workflow(self):
        engine = self.build_engine()
        with self.assertRaises(ValueError):
            engine.define("empty", [])
        with self.assertRaises(KeyError):
            engine.start("missing", "e", {})


class TestDigitalEmployee(unittest.TestCase):
    def test_full_flow(self):
        emp = build_employee()
        run = emp.handle("customer-refund", "订单 A100 想退款 299 元")
        self.assertEqual(run.status, "awaiting_approval")
        self.assertIn("起草回复", run.step_results)  # 重试后成功
        run = emp.approve(run, "管理员-李四")
        self.assertEqual(run.status, "done")
        self.assertEqual(emp.memory.recall("cs-001", "last_case"), run.step_results["起草回复"])
        valid, broken = emp.audit.verify()
        self.assertTrue(valid, f"审计链在第 {broken} 条损坏")
        self.assertGreater(len(emp.audit), 10)

    def test_snapshot(self):
        snap = build_employee().snapshot()
        self.assertEqual(snap["employee"]["id"], "cs-001")
        self.assertEqual(snap["knowledge_docs"], 2)
        self.assertTrue(snap["audit"]["chain_valid"])


if __name__ == "__main__":
    unittest.main()
