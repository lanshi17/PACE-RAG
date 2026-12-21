# PACE-DIAG-02A 交付：F1–F3 工程闭环与本地验收

状态：**A1/A2/A3 均完成**；F4、64 次时间线与候选协议仍属父任务未完成项。零模型/嵌入请求，未创建生产批次。

## A1 协议兼容与输入契约

- 恢复两份历史协议：EVAL-03 的 `two-sided paired test (Wilcoxon signed-rank where n>=10, otherwise exact sign test)` 与 EVAL-04 的 `two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test`；以**精确完整文本**准入，`…; UNREGISTERED METHOD` 等伪造后缀拒绝。
- 只读重算：EVAL-03 中位数 −0.006915266 / −0.026242997；EVAL-04 −0.023088235 / −0.014764706，与保存分析一致。
- `protocol.repeats` 若声明必须是 `int` 且为 1，拒绝 `1.5`、`True`、`"1"`；未声明按 1 解释。
- 配对前逐单元校验：授权 arm、repeat、已声明 status、completed 合法 final（未配对题同样校验）；重复、NaN、越界、未知 comparison/status 全拒绝。
- 显式纳入运行时基础设施状态（`generation_metering_failed`、各类 `*_settlement_failed`/`*_persist_failed`、`budget_blocked`、`safety_contract_failed` 等），按协议排除并报告，不填 0。
- CLI 非法输入非零退出、不覆盖已有不同结果。

## A2 三位置错误证据契约

- 默认 send 阶段无实收响应 → `unknown`；仅显式 `preflight` → `not_sent`。旧 `ValueError→not_sent` 断言已更新为两阶段语义。
- transport 错误出现时，即使 SDK 构造了 response 对象，`http_status=null`，仅保留 `synthesized_status_code`；真实 429/500 保留实际状态与 `x-request-id`。
- 生成、答案 Judge、安全 Judge 的 `error_evidence` 沿 `JudgeResult/GenerationResult → 单元 → partial → settlement request_meta → 账本 extras` 贯通；安全 Judge 异常分支补齐状态、ID 与依据。
- 本地矩阵（真实 SDK/LiteLLM + 127.0.0.1 stub，10 个独立 fixture ID/账本）：

| 场景 | 请求 | 结果 |
|---|---:|---|
| 正常 | 15 | 6 completed，负面安全 final=0 |
| 生成 429 / 500 | 1 / 1 | 实际状态、`stub-generate-1`、evidence 入 unit/partial/ledger |
| 答案 Judge 429 / 500 | 2 / 2 | 同上，`stub-judge_answer-2` |
| 安全 Judge 429 / 500 | 3 / 3 | 同上，safe 分支证据入账本 |
| 生成 / 答案 / 安全断开 | 1 / 2 / 3 | `unknown`、http=null、依据保留、hard_stop |

全部错误场景 `ledger_error_evidence=true`；无 usage 费用未知，不按 0 计。

## A3 指纹、报告与门禁

- `CODE_FILES` 50 项，含 `transport.py`；旧 49 项验收在创建目录前被拒绝；隔离副本中 helper 哈希漂移同样拒绝。
- 基础报告：`metering/pytest-report-20261031-diag02a-base.txt`，**746 passed in 45.21s**，`7b832506…`，被本次本地验收引用且未覆盖。
- 最终报告：`metering/pytest-report-20261031-diag02a-final.txt`，**746 passed in 44.60s**，`a83703ad…`。
- 本地验收绑定 50 项代码、v3 sidecar、基础报告与固定材料；正向闭环 15 请求/6 completed，只读 `verify_run_gate` 复验通过。

## 产物

`benchmark/results/pace_research/diagnostics/pace-diag02a-20261031-v1/`：`local-matrix.json`、10 个 `local-*/` 账本、`local-acceptance.json`、`local-closure/`、`analysis-eval03.json`、`analysis-eval04.json`、`manifest.json`（87 文件，`b18f4383…`）。

## 验收表

| 验收面 | 结果 |
|---|---|
| A1 合法协议/非法输入/失败状态 | **通过**（含自动反例） |
| A2 三位置证据到账本 | **通过**（10 场景，账本均有依据） |
| A3 当前代码/报告/门禁绑定 | **通过**（基础/最终报告分离，只读复验） |
| 输入哈希/零外部请求 | **通过**（固定输入 0 不一致） |
| F4/时间线/候选协议 | 未执行，保留父任务未完成项 |
