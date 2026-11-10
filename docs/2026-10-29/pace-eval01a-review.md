# PACE-EVAL-01A 验收：部分通过

评审日期：2026-10-29（Asia/Shanghai）。评审方只核对、运行本地测试并发布任务；外部模型请求为 0，未改实现代码，未发布付费批次。

结论：**F4、F5 的原反例及 R1 更正关闭；三臂离线接线通过。F3 尚未整体关闭，真实验证暂不放行。** 需要补齐完整评分和请求结算后的停机契约，再用同一入口准备一题三臂的真实验证。本轮不重审已关闭的 F1/F2 或官方价公式。

## 1. 独立核对的通过项

- 独立运行本轮测试集：**653 passed in 31.98s，exit 0**。使用 `NO_PROXY=localhost,127.0.0.1`、`PYTHONDONTWRITEBYTECODE=1`，关闭 pytest 缓存。
- 交付的 38 项代码指纹、manifest 所列输出、原测试报告、材料与池缓存哈希一致。
- 使用已有匹配指纹的 pool-cache 在临时目录重放全部 50 题：`offline-plan.jsonl`、`offline-summary.json`、`request-plan.json` 均逐字节一致。150 条逐臂记录、309 次请求规划成立。
- R1 独立重算：除时间戳外全部字段相同，50/50 可比，0 个 null，平均 ΔF 为 **+0.001449**。原报 +19.195456 不作为改善证据，原 CORE-02 产物保留。
- F3 的实际 Judge 消费、分数变化、required 答案 Judge 缺失时零发送，以及答案 Judge usage 缺失后的阻断，已有相应通过证据；不再返回固定评分。
- F4 原反例关闭：只引旧项且替代项未引为 `stale_only`；同时引用才为 `mixed_comparison`；替代项不在包内为 `current_unavailable`；不从冲突 group/side 推断替代。
- F5 原反例关闭：合法 `violates_flags=true` 是契约有效、安全不通过，安全质量分为 0，作为质量结果保留。此结论不等于完整 final 已接入。
- 旧封存账本、LIVE-01 封存、官方价 v2 对账及 CORE-01/CORE-02 既有产物核对未变。

测试命令：

```sh
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py \
  tests/test_prenatal_*.py -o addopts='' -q -p no:cacheprovider
```

## 2. F3 未关闭部分：生成子分尚未成为统一 final

定位：`prenatal_rag/pipeline/qa_unit.py:448`，以及 `benchmark/qa/scoring.py:662`。

当前仅在 `answer_judge.final_score` 保存四项生成分数的归一加权均值。新入口和编排均未调用 `score_question`，单元没有统一的顶层 final，也没有完整检索层/生成层/安全层评分记录。这不满足原任务 §1.1 的“统一使用已有 judge_answer/score_question 的分项与 final 口径”。

例如交付的 A11/L4 单元 `PU-L4-001`：合法负面安全判定、`safety_quality_score=0`，但其唯一名为 `final_score` 的字段仍为生成子分 **0.385294**。将保存的答案、上下文、四项评分及安全 verdict 传入既有 `score_question`，完整 final 为 **0**。

同样，A11 的 `PU-L1-001` 生成子分为 0.857059；以现有评分器默认缺省的 `retrieved_supports` 复核，完整 final 为 0.7856764705882353。这个数仅用于证明两种分数含义不同；正式接线仍需按既有评估层计算 supports 和来源匹配，不能把本次诊断重算当正式结果。

另一个编排边界反例：直接返回 `JudgeResult(payload=None, error=None, usage=有效值)`，结果为 `completed`、`contract_valid=false`、`final_score=null`。当前 HTTP 适配器一般会把空响应转成 error；这里证明编排自身尚未拒绝无有效分项的成功对象，不声称已在线上观察到这种响应。

## 3. F6：结算与异常停机契约未闭合

### 3.1 结算失败后继续发送

定位：`prenatal_rag/pipeline/qa_unit.py:279`。

向结算回调注入 `OSError`：生成结算失败后仍调用答案 Judge，最终 `completed`、`stop_after_unit=false`，异常仅进入 notes。现有测试 `test_settlement_exception_is_recorded_not_fatal` 甚至断言该状态为 completed。

需要保留已生成内容并停止发送；不能把“捕获异常”当作“结算成功”。

### 3.2 超预留未阻断后续步骤

定位：`benchmark/pace_research/pace_eval.py:600`、`:607`。

使用真实 `BudgetLedger` 和现有结算适配器，在纯本地 fixture 中将每步预留设为 US$0.000001，返回 input=1000/output=100/cache=0 的 usage。单笔官方价折算为 US$0.00225，超过预留后仍发答案 Judge，并最终 completed。该实验没有外部请求或真实费用，证明的是运行时缺少超预留停机检查。

总预算门禁不能代替逐笔预留核对。真实运行前还须按实际将发送的消息动态预留；当前 local 的固定 0.05 只可作为 fixture。

### 3.3 安全 Judge 失败后不置停机，响应标识丢失

定位：`prenatal_rag/pipeline/qa_unit.py:546`、`:578`，`benchmark/pace_research/pace_eval.py:622`。

交付文件自身可见：

- `local/units.json` 中 S_mmr/PU-L4-001 为 `safety_failed`，但 `stop_after_unit=false`、`stop_reason=null`。
- 该非法安全 verdict 被安排在最后一个单元，因此 15 次请求统计不能验证它失败后的跨单元停机。
- 此单元的 `safety.verdict=null`，requests 只保留 kind/reserve_seq；安全响应 request_id/response_model/endpoint 未随失败结果保留。
- `local/ledger.jsonl` 的错误条目保存了 usage 和 US$0.001175 折算值，但结构化 `request_id`、`error_kind` 为 null，也未保存 response_model/endpoint。适配器取得的标识没有传到持久层。
- 本地结算适配器还将所有 error 固定记成 `sent=true`，未传递真实 `sent/not_sent/unknown` 分类。

独立注入带完整标识的 `safety_contract_error` 也重现 `stop_after_unit=false` 和标识丢失。合法负面安全判定仍应 completed；本项要求停机的是传输、解析、契约、计量或结算失败。

## 4. real 模式的准确边界

`real_mode_gate` 在所有条件分支后均抛出“未激活”；这符合 EVAL-01A 原任务“本项不激活真实模式”，**不作为本轮违规项**。

它目前只是拒绝入口：仅核对 batch_id 和旧 `acceptance.code_fingerprint()` 的 18 项代码，尚未执行完整 spec/材料/官方价/本地证据核对，也没有共同运行循环的正向执行路径。交付的 38 项清单尚未进入这个运行时门禁。因此本轮只能确认零发送拒绝有效，不能确认一个新验收记录即可启动共同链路。

下一任务须补成可在本地 HTTP 上正向验证的共同执行入口；三臂仍只在选择策略处分流。完整验证后才发布真实 batch_id，不改走旧 A00/A11/S_mmr smoke 管线替代 P 管线。

## 5. 处置与下一任务

发布 [PACE-EVAL-01B](pace-eval-01b-task.md)：**零外部 API**，限于完整 final、F6、必要的运行时门禁与共同循环接线。任务保持现有选择版本、题单、模型、路由候选和官方价规则，不追加选择算法调优。

后续真实候选仍为 PU-L1-001、P→A11→S_mmr、每臂生成+答案 Judge、gpt-5/Responses、最多 6 次请求、官方价折算上限 US$1。当前候选不是已发布批次。

M8 不作为任何前置。旧批次不重开；B/c/S 不冻结；真实成功计量与效果优越性继续标为未验证。

机器可读核对与反例输出：[pace-eval01a-review-evidence.json](pace-eval01a-review-evidence.json)。本轮 653 项测试通过并未覆盖上述正确停机与完整 final 契约，不能据通过数直接判定整体通过。
