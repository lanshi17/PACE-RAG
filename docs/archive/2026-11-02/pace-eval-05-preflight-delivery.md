# PACE-EVAL-05-PREFLIGHT 交付说明

状态：**离线前置材料已生成并自测通过，等待 Codex 独立验收。** 本轮**不授权** US$20 支出，不创建生产批次/验收/账本，不发送 PACE 请求。

## 1. 固定执行包草案

- 冻结 candidate `4f54c76a…`：50 题、3 臂、repeat=1、150 单元、309 步骤、5 块 60/60/60/60/69。
- 总规格与 5 份块规格：`batch_id=null`、`executed=false`、`production_authorized=false`，只有 `proposal_id`；`api_base` 保持待审字符串 `https://linxi.chat/v1`。
- 额度：全局 20 USD 候选，块 3.883495×4 + 4.466019 = **19.999999**，1 微美元舍入余量；`cost_cap_is_authorization=false`。
- 全部金额用有限非负 Decimal 校验；NaN/Inf/bool/负数/错算术/错块序/错安全身份/重复题等均拒绝。

## 2. 150 单元 / 309 步骤

- 题→repeat→P/A11/S_mmr 串行，块 B1…B5；每步唯一逻辑键、类型、前置、块/题/臂/repeat。
- 生成→Judge→（安全题）Safety Judge；Judge 预留时点标注为“生成完成后、发送前”。
- 块步骤 60/60/60/60/69，安全 Judge 9；无重复、无跨块重叠。

## 3. 50 题离线重建与等价

用 v3 元数据与现有选择/装包重建 **150 条上下文**，与冻结 `pace-eval04-preflight-20261030-v1/offline` 对比：

- `per_question.jsonl` **逐字节一致**（sha256 `5a24a0f925e1…`，重建与冻结相同）；
- `summary.json` 一致；版本计数 886 unknown + 76 superseded = 962，最大 evidence tokens 8173，全部 within_budget。
- 150 个单元另存 canonical 四哈希绑定；答案/安全 Judge 输入未知，标 `runtime_required`，不用空答案估算。

## 4. 跨块预算/停机模拟（纯离线）

四个场景全部成立：B1 正常关闭后 B2 可单独发布；B1 未知结算后未知预留全局占用、B2–B5 全部停止、总费用 null；预算不足在 reserve 前拒绝且 0 条 reserve；已关闭块不可重开、旧单元不可重试、未知预留不可回收/清零。

**这是模拟器，不是生产 runner 能力。**

## 5. 生产能力审计（诚实缺口）

- `EvidenceStore.__init__` 读写连接并执行 `CREATE TABLE IF NOT EXISTS`；`run_gated` 在创建账本前构造它，无只读/注入接缝。
- `BudgetLedger` 以单一 `out_dir/ledger.jsonl` + `batch_id` 为作用域；`closed.json` 可阻止同批重开，但**没有**跨块全局账本、块注册表、未知预留携带与停机传播。
- 结论：`production_readonly_ready=false`、`cross_block_coordination_ready=false`、`local_runner_ready=false`；`required_before_release` 列 5 项（只读 store、外层协调器、块级停止、动态预留、批号/门禁）。
- 本地 15 请求验证标 **blocked**：未获准修改冻结生产代码插入只读/隔离接缝，也未构造会写原库的 store；未运行不等于通过。

## 6. 16-token 历史余量审计（只读）

- EVAL04：64 reserve（63 有 usage、1 缺 usage）；LIVE02：6 reserve，全部有 usage。
- 69 对可对齐样本：差值一律 **−6 tokens**（reserve 输入比实际 prompt 多 6），范围/分位均为 −6。
- 消息仅保存哈希，未保存逐字消息 → `reconstructable_from_messages=false`；不把本地 stub 当标定。
- 16-token **仍为估算**，不调参、不声称充分上界。

## 7. 冻结与只读

- 1828 冻结输入、54 生产文件、127 探针全部匹配；DB 仅 `mode=ro`、quick_check=ok、journal_mode=delete、sha256 未变、无旁文件；未改权限/锁。
- 入口硬网络 guard、无 sender、无生产凭据、无账本创建；非法协议/目录冲突/校验失败均非零退出且零有效输出。

## 8. 验证

- 最终代码状态完整回归：**791 passed / 0 failed，退出码 0**。
- 首次回归 790 passed / 1 failed（guard 测试被同进程更早安装的外层 audit hook 抢先），失败报告另存 `.attempt1-failed.txt`，未覆盖；修正为独立子进程后通过。
- 开发阶段 2 次失败/返工另存 `metering/development-attempts.json`。

## 9. 产物

`benchmark/results/pace_research/eval/pace-eval05-preflight-20261102-v1/`：`spec-total.json`、`spec-B1..B5.json`、`spec-totals.json`、`spec-validation.json`、`schedule-150-units.jsonl`、`plan-309-steps.jsonl`、`schedule-validation.json`、`analysis-protocol.json`、`fingerprints.json`、`offline/`（per_question、summary、comparison、unit-message-hashes）、`budget-stop-matrix.json`、`production-capability-audit.json`、`margin-history-audit.json`、`local-validation.json`、`freeze-check.json`、`release-readiness.json`、`run-summary.json`、`metering/`、`manifest.json`。

代码：`benchmark/pace_research/eval05_preflight.py`、`tests/test_pace_eval05_preflight.py`。

## 10. 局限

未自称验收通过；`production_ready=false`。专家、中国原文、50 题完整真实评估、16-token 标定继续未完成；B/c/S 不冻结；未提交推送。
