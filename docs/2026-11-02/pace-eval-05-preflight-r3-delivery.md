# PACE-EVAL-05-PREFLIGHT-R3 交付说明

状态：**R3 四项拒绝契约已修复并自测通过，等待 Codex 独立验收。** 离线/本地，零付费额度；不创建生产批次/验收/账本，不发送 PACE 请求。R2 的 29 文件、18 passed 报告、r2-source 与负评保持原样。

R2 已实质通过并保留：父子 SQLite 只读、150 完整消息金额与 600 哈希、70 历史重建 / 69 差 −6 / 1 未知、6 门禁 schema、块累计与非法金额保留 / 超预留 actual 入账。

## 1. 最终校验失败即失败、零有效输出

- `run()` 在 `out.mkdir` 前统一汇总 `final_errors`：schema、绑定后 schedule、gate 兼容、offline 等价、simulation、历史重建、冻结/探针、原库打开方式。
- 任一失败打印 `status=failed, writes=0` 并返回 1，**输出目录不存在**；生产 readonly/协调/local15 的允许 blocked 不计入致命错误。
- readiness 全部从实际结果计算：R1/R2/R3/R4/R8/R9/R10/R11/R12/R13 的 pass/blocked 与 `blocked_count`、`blocked_are_production_only` 均非写死。
- 新增晚期故障注入测试：真实绑定后改首笔 input=0（调度失败）、以及 offline 比较失败，两者均 return 1 且不创建目录；未注入的正常包 return 0 并写出 `release-readiness`，R5/R6/R7 仍 blocked。

## 2. 计划完整身份/字段契约

- `schedule_errors` 自行对冻结 candidate 做规范化摘要比对，**不依赖调用方先跑 spec_errors**；整份 protocol+计划+哈希表一致改题也会被拒绝。
- 逐单元校验：block_id/question_id/repeat/arm 与 key 一致；`is_safety` 等于题单；`generate_step/judge_step/safety_step` 严格等于派生键；repeat 严格 int。
- 逐步骤校验：身份/块序/kind 与 key 一致；`step_index`、顶层 `output_cap_tokens`（生成/Judge 均 4096）、binding cap/状态一致；binding cap 与顶层一致；bool/float 拒绝。
- 拒绝：顶层 cap=1、`unit.generate_step=WRONG`、`is_safety` 谎报、binding cap 为 4096.0、以及此前的 kind/前置/B2 先 B1/改题/假 hash/缺 binding 等反例；真正绑定后的有效计划正常通过。

## 3. 规格剩余固定字段/严格类型

- 总与每块新增 `selection_config_version` 固定校验（`pace-joint-selection-20261029-v2`）。
- `n_questions/n_safety/n_units/order/planned_requests` 等声明整数字段全部使用严格 `type is int`（排除 bool/float）；B1 `n_safety=false` 被拒绝。
- 总/每块独立替换字段测试（深拷贝），避免嵌套共享引用掩盖漏验；此前模型/端点/价格/metadata/授权/预算反例保留。

## 4. 非法 handle / 重复结算硬停

- `settle` 遇到未知 handle 或重复结算：**halt**、锁止当前块与后续块、记录 `halt` 事件并抛错；金额保留（重复结算保留已有 known，未知 handle 保留原 pending）。
- 新增两类反例：异常后对当前块与下一块 reserve 均返回 `global_halt`；`state-invariants.json` 保存事件与 costs。
- 原有 invalid amount 保留 pending、over_reservation 已知 actual 足额入账、未知不回收等正确状态不变。

## 5. 输入绑定与保持项

- `INPUTS` 指向 R3 清单；freeze declared/checked=**2034**，与 release 一致；manifest 记录 path/sha256/count。
- 150 选集/600 canonical 哈希、v3 per_question 逐字节、70 历史/69 差 −6/1 未知、安全分母 0、16-token 估算均保持。
- 原库仅 `mode=ro` + `query_only`，无 EvidenceStore 构造/DDL/权限/锁/旁文件操作；CLI 与子进程守卫记录于 `db-audit.json`。

## 6. 验证与就绪

- 仅相关模块测试 **20 passed / 0 failed，退出码 0**（约 18s）。
- 生产只读/跨块协调/本地 15 请求仍 **blocked**；`production_ready=false`，`required_before_release` 不变。
- 20 USD 仍为候选未授权；16-token 仍估算；B/c/S 未冻结。

## 7. 产物

`benchmark/results/pace_research/eval/pace-eval05-preflight-r3-20261102-v1/`：spec-total/B1–B5、gate-compatibility、schedule-150-units、plan-309-steps、budget-stop-matrix、**state-invariants**、production-capability-audit、margin-history-audit、history-reconstruction、freeze-check、db-audit、release-readiness、run-summary、metering/、manifest.json。

## 8. 局限

未自称验收通过；生产只读/协调/local 闭环仍未完成。50 题完整真实评估、专家、中国原文、16-token 标定未完成；未提交推送。
