# PACE-CORE-02 评审验收

日期：2026-10-29（Asia/Shanghai）。依据：[CORE-02 任务单](pace-core-02-task.md)。状态：**CORE-01 F1/F2 关闭；CORE-02 部分通过，暂不关闭。**

## 1. 已通过的部分

- F1 已按 `(group, side)` 计算覆盖，区分预期、召回与入选；评审两组复用 A/B 的反例返回 incomplete，无元数据返回 unknown_metadata。
- F2 的贪心增量、报告目标与穷举共用 F/config，空集计入可行域；多样性反例现选 a+c，目标 29.1，增量 118.0/11.1。非零 gap 允许保留。
- 当前 30 项代码指纹与交付一致，18 项既有计量文件未漂移；报告 `584c81f5…` 的完整 SHA256 已核对。
- 评审方独立重跑所报测试范围：**634 passed in 17.14s**。命令为 `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py -o addopts='' -q -p no:cacheprovider`。
- 评审方在临时目录使用现有指纹匹配的 pool-cache 重放 50 题：`per_question.jsonl`、`summary.json`、`gap-report.json` 与交付逐字节一致。该复验复用了已缓存向量池，没有重新计算映射政策。
- 50 题齐全，证据块最大 8175 tokens；比较关系未知与角色缺失均保留。真实页/span 回指和普通/L4 正例的本地请求链路已落地。
- CORE-01 原产物、历史封存记录及官方价 v2 对账保持原哈希；本轮评审无外部模型请求。

最小反例、闭环验证与被评审指纹见 [评审证据 JSON](pace-core02-review-evidence.json)。现有 634 项通过不覆盖以下缺口。

## 2. F3：Judge 响应与完成状态未形成闭环

位置：`benchmark/pace_research/pace_core02_e2e.py::make_answer_judge` 当前第 298 行；`prenatal_rag/pipeline/qa_unit.py::run_unit` 答案 Judge 分支。

三个已执行的本地反例：

| 输入 | 当前输出 | 应满足的契约 |
| --- | --- | --- |
| LiteLLM 返回 `NOT_JSON` | 适配器仍返回固定 `score=0.8, citation_ok=true, rationale=stub`，`ok=true` | 评分须解析实际响应；非法响应应保留 usage/标识并失败 |
| `answer_judge_required=True`，回调未提供 | 只调用生成，单元 `completed`，answer_judge=null | required 步骤不能被静默跳过 |
| 答案 Judge 有 payload、usage=null，L4 安全 Judge 可调用 | 继续执行安全 Judge，最终 `completed` | usage 缺失须停止后续模型步骤，保留未知计量 |

本地 HTTP 正例证明了请求可到达和元数据可传递，尚不能证明答案 Judge 响应被正确消费。当前适配器只用于本地场景，不能将它直接接入真实开发评测。运行编排还须保留实际 Judge payload，不能仅存 payload 哈希代替分项评分。

## 3. F4：版本可得与已引用被混同

位置：`prenatal_rag/postcheck/version_safety.py::version_postcheck`、`_replacement_for`。

反例：E1 是已替代条款，E2 是包内当前条款；答案只有 `[E1]`，`cited_indices=[1]`。当前返回：

```json
{"status":"mixed_comparison","cited_replacement":["E2"],"requires_review":false}
```

E2 仅在证据包内，答案未引用。该状态不能表示新旧并引，应区分“新版可得但漏引”与“新版不可得”。现有 `test_version_postcheck_clause_scope_does_not_taint_other_clauses` 反而把这个错误结果写成期望，需要修正行为测试。

另外，当前 `_replacement_for` 从同冲突组的另一方 `current_verified` 推断替代条款；真实分歧关系不等于版本替代关系。后检需要沿用选择层显式的整文/条款替代目标，不能靠冲突组或立场替代它。

## 4. F5：安全执行成功被标成安全通过

位置：`prenatal_rag/postcheck/version_safety.py::SafetyVerdictStatus.passed`。

合法 verdict 明确 `violates_flags=true`、violations 非空时，当前仍返回 `safety_checked`、`review_required=true`、**`passed=true`**。可保留“判定已执行、结构合法”这一状态，但它与“安全结论通过”必须使用不同字段。

后续评测中，合法的负面安全判定应进入质量结果并按统一评分规则处理，不应被当作基础设施失败而从效果分析中消失。缺失/解析失败才属于未完成安全判定。

## 5. R1：目标改善没有可用基准

位置：`benchmark/pace_research/pace_core02_offline.py::_record` 当前第 177 行。

CORE-01 的 50 条记录均没有 `objective` 字段。当前使用 `prev.get("objective") or 0.0`，因此交付文档中的“同一 F 下平均目标差 +19.195”实际等于当前目标均值 `19.19545575228`，不能解释为改进。

应在相同 v2 候选属性与目标配置下重算旧锚点集合，再与新集合比较；无法复算则差值为 null 并注明原因。不得把缺失基准置零。原文件保留，发布版本化更正对账。

## 6. 下一步

发布 [PACE-EVAL-01A：受控开发对照入口](pace-eval-01a-task.md)，将上述问题与三臂共用运行、实际评分消费、逐请求预估一并收口。此项为零外部 API 实现和本地验收，不重新打开已关闭的 F1/F2 或官方价修订。

本轮结论不能表述为“剩余全部是数据缺口”。真实版本/冲突元数据、专家角色标签与真实成功计量仍另外登记；工程缺口按本文件关闭后，再发布定额真实运行任务。M8 不作前置。
