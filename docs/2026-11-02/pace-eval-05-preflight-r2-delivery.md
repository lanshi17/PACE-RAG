# PACE-EVAL-05-PREFLIGHT-R2 交付说明

状态：**R2 限定返修已实现并自测通过，等待 Codex 独立验收。** 离线/本地，零付费额度；不创建生产批次/验收/账本，不发送 PACE 请求。R1 的 27 文件、14/791 报告、负评与 r1-source 保持原样。

## 1. 真实只读边界

- 新增 `ROStore`：`sqlite3.connect("file:...evidence.sqlite3?mode=ro", uri=True)` + `PRAGMA query_only=ON`，只实现 `iter_chunks/load_text` 查询。
- 不再调用 `pace_metadata_rerun.run`（其无 store 注入）；`rebuild_offline` 自己调用 `load_metadata(dir, store=ROStore())`，150 条上下文全走该接缝。
- 新增 `install_db_guard`：审计钩子在 `sqlite3.connect` 前检查原库路径，**仅允许 `file:...?mode=ro`**，记录每次实参；CLI 与本轮重建共用。`db-audit.json` 显示原库打开均为 `mode=ro`，`db_original_non_ro=0`。
- 测试用独立子进程验证：安装守卫后完整 `rebuild_offline` 通过，原库事件全部 `mode=ro`；不依赖原库 hash 不变来声称只读。

## 2. 草案完整字段与实际门禁兼容

- 块安全：B1–B4 安全题单为空 → `safety_judge=false`；总规格与 B5 → `true`。
- 总/每块共同字段全量校验：arms、严格整数 repeats/k/token_budget/max_per_source/输出 cap/overhead、mmr_lambda、模型、provider、api_base、`endpoints.generate/judge`、prices、price_source、analysis_protocol、pool_policy、credential_env、`frozen_inputs`、完整 metadata（8 文件 + 全部源文哈希）、题单/安全题单、planned_requests/n_units/n_questions/n_safety、`cost_cap_usd`、`cost_cap_is_authorization=false`、`executed/production_authorized/local_fixture=false`、`batch_id=null`。
- 传入 protocol 与冻结 candidate 做规范化摘要比对，**调用者改 protocol 同步改 spec 也会被拒绝**。
- 调用 `run_gate._check_spec`（纯 schema，不建验收/账本）：总 + 5 块 **6/6 兼容**（`gate-compatibility.json`）。
- 复核 R1 反例：块假模型/错 endpoint/错输出 cap/空 metadata/安全开关、total repeats=true/题数 1/删 frozen_inputs/cap 授权 true 全部拒绝。

## 3. 全消息生成估算与调度绑定

- 生成输入改为 `sum(count_text_tokens(part) for part in package.canonical_messages()) + 16`，不是 `evidence_block_tokens+16`。首笔 B1/PU-L1-001/P：raw **8018** → 输入 **8034**；4096 输出按官方价 → **0.0510025**。
- 150 笔全部从本次重建消息计算；绑定保存 `messages_sha256`（reserve join 摘要）与 `canonical_messages_sha256`（canonical JSON 摘要）两套口径并分别说明。
- 最终校验强制要求协议与离线重建上下文，逐项比对 raw/input/双摘要/金额；拒绝 input=0、假 hash、cost=0、缺 binding、Judge/Safety 缺 `runtime_required`、输出 cap 错、unit arm 与 key 不符。省略 protocol/offline 直接报错而非跳过。
- 生成仍标 `pre_send_estimate_not_reservation`；Judge/Safety 标 `runtime_required`，不填空答案。

## 4. 预算异常不丢失占用

- pending/known/unknown 三者同时占用；块上限 = 块 pending + 块 known + 块 unknown，全局同理。
- 块 cap=1/全局 cap=2：reserve 0.8→settle 0.8→再 reserve 0.8 **拒绝**（`block_cap_exceeded`）。
- 非法结算（NaN/Inf/bool/负）**原子失败**：保留原 pending（occupied=0.8），硬停当前及后续块。
- 超预留结算：实际 known 足额入账（0.9），occupied=0.9，显式 `over_reservation` 并硬停，不再归零。
- 未知 handle、重复结算、同键重试、pending 闭块、闭块重开、未知回收均有明确拒绝/事件；异常后当前块与后续块都不能再预留。14 个场景全部成立（`budget-stop-matrix.json`）。

## 5. 绑定 1947 冻结清单

- 模块 `INPUTS` 指向 `docs/2026-11-02/pace-eval05-preflight-r2-inputs.json`；`freeze-check.json` 的 declared/checked=**1947**，与 R2 release 一致；manifest 记录该 path/sha256/count。
- R1 的 1828 实际核查与路径不一致局限保留在旧交付，不改写。
- 150 选集/600 canonical 哈希不变；v3 per_question 逐字节一致；历史 70 重建 / 69 差值 −6 / 1 unknown / 安全分母 0 保持，16-token 仍估算。

## 6. 保护与验证

- 1884+ 新增冻结材料（本轮 1947）、54 生产文件、127 探针全部匹配；原库仅 `mode=ro`、无 DDL、无权限/锁/旁文件操作。
- 仅运行受影响的新模块测试 **18 passed / 0 failed，退出码 0**；不重跑旧全套（旧 791/14 报告保留）。硬网络 guard 覆盖 CLI 与子进程。
- 生产只读/跨块协调/本地 15 请求仍 **blocked**；`production_ready=false`，`required_before_release` 5 项不变。

## 7. 产物

`benchmark/results/pace_research/eval/pace-eval05-preflight-r2-20261102-v1/`：spec-total/B1–B5、spec-totals/validation、**gate-compatibility**、schedule-150-units（完整消息绑定）、plan-309-steps、schedule-validation、analysis-protocol、fingerprints、offline/、budget-stop-matrix、production-capability-audit、margin-history-audit、history-reconstruction、local-validation、freeze-check、**db-audit**、release-readiness、run-summary、metering/、manifest.json。

## 8. 局限

未自称验收通过；生产只读/跨块协调/local 闭环仍未完成。50 题完整真实评估、专家、中国原文、16-token 标定未完成；B/c/S 不冻结；未提交推送。
