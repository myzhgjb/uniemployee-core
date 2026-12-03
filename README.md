# UniEmployee mini — 数字员工平台（核心功能精简实现）

> 用 Python 标准库实现数字员工的六大内核：**技能版本化 / SOP 工作流 / 知识库 / 长期记忆 / 人工审批 / 全链路审计**。零第三方依赖，开箱即跑。

本项目是「AI 企业提效开源项目拆解」系列中「AI 员工」主题的样板项目。只抽取最值得学习的架构内核，做成一个人人能读懂、能运行、能改的完整实现。

## 一、它解决什么问题

| 痛点 | 本项目的解法 |
| --- | --- |
| 技能升级后无法追溯与回滚 | `SkillRegistry` 按名称 + 语义化版本注册，默认调用最新版 |
| SOP 步骤失败就中断 | `WorkflowEngine` 按顺序执行，按步骤配置重试次数 |
| 知识散落、答非所问 | `KnowledgeStore` 文档入库 + 可解释的关键词打分检索 |
| 员工之间"串记忆" | `MemoryStore` 按 employee_id 命名空间完全隔离 |
| AI 擅自退款/付款风险高 | `ApprovalGate` 读操作自动放行，敏感操作挂起等人工决定 |
| 出事了查不到谁干的 | `AuditTrail` 每一步写带 SHA-256 哈希链的审计记录，可验篡改 |

## 二、核心架构

```
  请求 ──► DigitalEmployee.handle()
              │  记审计 + 写 last_query 记忆
              ▼
        WorkflowEngine（SOP 按序执行）
              │
     ┌────────┼─────────┬──────────┐
     ▼        ▼         ▼          ▼
 SkillRegistry KnowledgeStore MemoryStore ApprovalGate
  技能/版本     知识检索      按员工隔离   读:auto / 写:pending
     │                                      │
     └──────── 每次调用/决策 ────────────────┘
                       ▼
                 AuditTrail（哈希链：prev_hash → hash）
```

关键设计：

- **共享审计链**：`ApprovalGate` 与 `WorkflowEngine` 共用同一个 `AuditTrail`，审批决策与技能调用都能串成一条链。
- **审批后恢复**：工作流在敏感步骤挂起，批准后 `resume()` 从断点的下一步继续，不重跑已完成步骤。
- **哈希链防篡改**：每条记录含前一条的哈希；修改历史记录会让 `verify()` 返回 `(False, 损坏序号)`。
- **重试语义**：`retry=N` 表示最多额外重试 N 次，每次失败写 `retry` 审计，最终失败写 `skill_failed` 并让工作流进入 `failed`。

## 三、目录结构

```
uniemployee/
├── src/
│   ├── __init__.py
│   ├── skills.py     # 技能注册、语义化版本、调用统计
│   ├── knowledge.py  # 文档存取与关键词打分检索
│   ├── memory.py     # 按员工隔离的长期记忆
│   ├── audit.py      # 哈希链审计日志与篡改检测
│   ├── approval.py   # 人工审批门禁（自动放行 / 挂起）
│   ├── workflow.py   # SOP 编排、重试、挂起与恢复
│   ├── employee.py   # DigitalEmployee 门面
│   └── cli.py        # 命令行演示入口
├── tests/
│   ├── test_uniemployee.py # 20 项单元测试
│   └── make_screenshots.py # 截图生成脚本
├── screenshots/
│   ├── 01-cli-demo.png
│   └── 02-unit-tests.png
└── README.md
```

## 四、运行过程（本人实测，Windows + Python 3.13）

### 环境要求

仅 Python 3.8+，无需 pip 安装任何包。生成截图时才需要 Pillow（可选）。

### 步骤 1：运行核心能力演示

```bash
cd uniemployee
python -m src.cli demo
```

实测输出（节选）：

```text
[1] 定义客服员工并注册技能（含版本）
  员工: 小服 (cs-001) 角色: customer-service
  issue_refund    版本 ['2.0.0', '2.1.0']  调用 0 次

[2] 绑定知识库与 SOP
  知识文档 2 篇
  检索「退款 政策」: 退款政策 (score=2)
  SOP customer-refund: 检索知识库 → 起草回复 → 退款审批 → 归档记忆

[3] 处理客户请求（含失败重试）
  请求: 订单 A100 想退款 299 元  run=367c7cd7
  OK   检索知识库: 命中《退款政策》(score=1)
  OK   起草回复: 已起草回复：关于「订单 A100 想退款 299 元」，参考 命中《退款政策》(score=1)...
  当前状态: awaiting_approval
  HOLD 敏感步骤「退款审批」已挂起 -> 审批单 85ed23ae

[4] 人工审批与工作流恢复
  审批单 85ed23ae: SOP「customer-refund」步骤「退款审批」需人工审批
  管理员-李四 批准，审批单状态: executed
  剩余步骤继续执行，工作流状态: done
  退款结果: 订单 A100 已退款 ¥299

[5] 长期记忆与全链路审计
  last_query: 订单 A100 想退款 299 元
  审计链 15 条，完整性校验: (True, 0)
  #06 [retry] cs-001: 步骤「起草回复」第 1 次调用失败: 模板服务暂时不可用 (OK) hash=...
  #07 [retry] cs-001: 步骤「起草回复」第 2 次调用失败: 模板服务暂时不可用 (OK) hash=...
  #11 [approved] cs-001: 管理员-李四 批准 85ed23ae (OK) hash=...

[6] 员工全景快照
  技能调用: {'search_kb': 1, 'draft_reply': 1, 'issue_refund': 1, 'archive_memory': 1}
  审批单: {'total': 1, 'by_status': {'executed': 1}}
  审计: {'entries': 15, 'chain_valid': True, 'broken_at': 0}
```

截图见 `screenshots/01-cli-demo.png`。

![CLI 演示](screenshots/01-cli-demo.png)

### 步骤 2：运行单元测试

```bash
python -m unittest discover -s tests -v
```

实测结果：`Ran 20 tests in 0.011s` / `OK`，覆盖技能版本解析与重复注册、知识检索、记忆隔离、审计链完整性与篡改检测、审批自动放行/挂起/拒绝、SOP 顺序执行、失败重试与耗尽、审批后恢复、拒绝终结、员工全流程。

截图见 `screenshots/02-unit-tests.png`。

![单元测试](screenshots/02-unit-tests.png)

### 步骤 3：单独验证审计篡改检测

```bash
python -c "from src.audit import AuditTrail; t=AuditTrail(); t.append('e','a','x'); t.records[0].detail='y'; print(t.verify())"
```

实测输出：`(False, 1)` —— 哈希链准确指出第 1 条记录被改动。

### 步骤 4：重新生成截图（可选）

```bash
pip install pillow
python tests/make_screenshots.py
```

脚本用 `C:/Windows/Fonts/msyh.ttc` 渲染中文，并通过 `stderr=subprocess.STDOUT` 捕获真实运行输出。

## 五、截图说明

| 文件 | 内容 |
| --- | --- |
| `screenshots/01-cli-demo.png` | 完整 CLI 演示：技能与 SOP → 请求处理与重试 → 审批恢复 → 记忆与哈希链审计 → 快照 |
| `screenshots/02-unit-tests.png` | 20 项单元测试逐条通过的真实输出 |

两张截图均由脚本调用真实命令生成，非手工拼图。

## 六、和原版数字员工平台的差距

这是教学向精简实现，刻意省略了：真实 LLM 与工具调用、向量数据库、分布式工作流引擎、多租户权限、Web 控制台、消息队列与外部审批系统对接。保留的是最核心的设计思想——**技能可版本化 + SOP 可恢复 + 敏感操作有人管 + 每一步都能追溯**。核心代码约 597 行，适合作为理解数字员工平台的入口。

## 七、许可

MIT — 可自由使用、修改、商用。
