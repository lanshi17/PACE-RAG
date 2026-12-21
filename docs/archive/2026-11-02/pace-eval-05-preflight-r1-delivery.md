# PACE-EVAL-05-PREFLIGHT-R1 交付说明

状态：**R1 限定返修已实现并自测通过，等待 Codex 独立验收。** 离线/本地，零付费额度；不创建生产批次/验收/账本，不发送 PACE 请求。旧 27 文件、说明、791 报告、反例与初次源码保持原样。

## 1. 草案按真实门禁结构

- 总/块 spec 采用 EVAL04 `run_gate` 结构：`endpoints.generate/judge` 均为 `POST /v1/responses`；`safety_judge=true` + 顶层 `safety_question_ids`；每块有独立 `cost_cap_usd`；`metadata` 含 8 个文件哈希与**完整 source_text_sha256**；`credential_env`、`pool_policy`、`analysis_protocol`、`price_source` 与 EVAL04 参考一致。
- 仍 `batch_id=null`、`executed=false`、`production_authorized=false`，只有 `proposal_id`；不生成生产 acceptance/ledger。
- 校验拒绝：总臂 `EXTRA`、假模型、块 `production_authorized=true`、伪余量 0、错 endpoint、错安全清单、缺 metadata 文件、块额度改动、块 repeats/arms 改动；舍入余量要求**精确等于** `cap − sum`（0.000001），不是仅 ≤ 上限。

## 2. 计划完整身份/顺序/依赖

- 以冻结 protocol 重建 150 单元与 309 步骤的**期望序列**，逐项比较 logical_key/块/题/臂/repeat/kind；单元序列同样逐项比较。
- 拒绝：kind 与 key 不符、Judge 先于生成、错题整体重命名、B2 先于 B1、重复/缺失、块计数错误。
- 生成步骤绑定当前 canonical 消息哈希、`input_tokens = evidence_block_tokens + 16` 与 4096 cap 的发送前估算金额，标 `pre_send_estimate_not_reservation`；Judge/Safety 标 `runtime_required`，不填答案估算真实预留。

## 3. 预算/停机状态机

追踪唯一 reserve handle、pending、known、unknown；`occupied = pending + known + unknown`，reserve 即占用。双层 cap（全局 + 块）、严格 Decimal（拒绝负/NaN/Inf/bool）、同单元不可重试、结算一次、超预留硬停、未知不回收、闭块需无 pending。

首异常 `halt` 后**当前已开始块也停止**，无需先 `close`；所有未开始块禁止继续。10 个场景全部成立：两笔 0.8 在 1 USD 下第二笔拒绝、负数拒绝、halt 后同块下一步拒绝、重复结算拒绝、超预留 halt、pending 未清不能 close、同单元重试拒绝、块 cap 超限拒绝、未知不可回收、B1 正常关闭仅表示 B2 具备被另行发布条件。

## 4. 历史逐笔消息重建

- EVAL04 64 + LIVE02 6 = **70/70 逐笔重建成功**（hash 与 token 均匹配，0 mismatch）：生成消息按保存 `package.items` 的 `render_candidate_line` 格式 + `PACE_SYSTEM_PROMPT` 重建；Judge 消息按原答案、包内全文、冻结 gold 重建。
- 口径：`sha256('\n'.join((system,user)))` 与 ledger reserve 一致；`tokens = 逐段计数 + 16`。**69 对 usage 差值全部为 −6**（actual − reserved），1 笔 usage 未知保持 null。
- 安全 Judge 历史样本 **0**，分母 0 明示；16-token 仍估算，不标定、不建立未来上界。

## 5. 原库保护与测试边界

- 本轮未在原工作区运行含旧 `EvidenceStore(original-root)` fixture 的 791 全套；只运行受影响的新模块测试 **14 passed**。旧 791 报告保留，不重写为隔离运行。
- 原库只以 `mode=ro` 核查；1828→1884 冻结输入、54 生产文件、127 探针全部匹配；DB quick_check=ok、journal_mode=delete、sha 未变、无旁文件；未改权限/锁。
- 若后续需要重跑旧套件，必须使用隔离 DB 副本或只读注入接缝；本轮未做，也不据此声称生产只读就绪。

## 6. 就绪状态

`production_readonly_ready=false`、`cross_block_coordination_ready=false`、本地 15 请求验证 **blocked**：`run_gated` 仍构造会读写并执行 DDL 的 EvidenceStore，且无只读/隔离接缝。`required_before_release` 5 项不变。本任务不改生产 runner。

## 7. 验证

- 新模块测试 **14 passed / 0 failed，退出码 0**（`metering/pytest-report-20261102-eval05-preflight-r1.txt`）。
- 实现阶段 4 次失败/返工另存 `metering/development-attempts.json`，未覆盖旧报告。

## 8. 产物

`benchmark/results/pace_research/eval/pace-eval05-preflight-r1-20261102-v1/`：spec-total/B1–B5、spec-totals、spec-validation、schedule-150-units（含生成绑定）、plan-309-steps、schedule-validation、analysis-protocol、fingerprints、offline/、budget-stop-matrix、production-capability-audit、margin-history-audit、history-reconstruction、local-validation、freeze-check、release-readiness、run-summary、metering/、manifest.json。

代码：`benchmark/pace_research/eval05_preflight.py`、`tests/test_pace_eval05_preflight.py`。

## 9. 局限

未自称验收通过；生产只读/跨块协调/local 15 仍 blocked。50 题完整真实评估、专家、中国原文、16-token 标定未完成；B/c/S 不冻结；未提交推送。
