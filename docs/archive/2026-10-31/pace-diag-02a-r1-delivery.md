# PACE-DIAG-02A-R1 交付（部分完成）

状态：**1、3 基本完成；2 的“正文截断但已观察响应头”真实场景未实现。** 零模型/嵌入请求。

## 1. answer_judge_unavailable 纳入契约

- 分析器 `_STATUSES` 增加 `answer_judge_unavailable`；该状态按失败排除配对、报告原因，不填 0，不误拒其他合法单元。
- 新增 `RUNTIME_FAILURE_STATUSES` 常量，覆盖运行时 `*_failed`、`*_metering_failed`、`*_settlement_failed`、`*_persist_failed`、`budget_blocked`、`over_reservation`、`citation_mapping_failed`、`answer_judge_unavailable`；未知/拼错状态仍拒绝。
- 两份历史协议只读重算逐对象一致：EVAL-03 中位数 −0.006915266 / −0.026242997；EVAL-04 −0.023088235 / −0.014764706（`analysis-eval03.json`、`analysis-eval04.json`）。

## 2. 响应来源区分（部分）

- transport 中断且异常带 response 对象：`http_status=null`、`http_response_observed=false`、来源标 **`unconfirmed_response_object`**，不再误标 `sdk_synthesized_response`；保留 `response_object_status`、可取得的 `x-request-id`，并保留 `synthesized_status_code`（若异常带 `status_code`）。
- 无 response 的合成码：`status_source=sdk_synthesized_status`，`synthesized_status_code` 保留。
- 真正 429/500：`status_source=response`、实际状态与 `x-request-id` 贯通至 unit/partial/ledger。
- **未完成**：真实 loopback 在收到 200 响应头后正文截断的场景缺少观测钩子，无法保留“已观察响应头”的状态/ID 并标为已观察；当前会落入 `unconfirmed_response_object`。未用 mock 最终结果冒充该分支。

## 3. 可复跑十场景与新报告

- 新增本地入口 `benchmark/pace_research/diag02a_r1_matrix.py`（loopback、假 key、独立 fixture ID/账本）：
  `.venv/bin/python -m benchmark.pace_research.diag02a_r1_matrix --out <dir>`
- 本轮实际复跑 10 场景（新目录 `pace-diag02ar1-20261031-v1/`）：正常 15/6；生成 429/500 各 1；答案 Judge 各 2；安全 Judge 各 3；三处断开 1/2/3，均 hard_stop、后续 not_started、账本含 `error_evidence`。
- 基础报告：`pytest-report-20261031-diag02ar1-base.txt`（**746 passed in 53.99s**，`02d4b6a5…`），被各 fixture 验收引用。
- 最终报告：`pytest-report-20261031-diag02ar1-final.txt`（**746 passed in 55.02s**，`96a64d47…`）。
- `CODE_FILES` 52 项，含 `transport.py`、矩阵入口与 `diagnostics_support.py`。
- **未完成**：未新增以本轮当前验收为底座的 helper 漂移反例测试；旧 49 项拒绝测试保留。

## 产物

`benchmark/results/pace_research/diagnostics/pace-diag02ar1-20261031-v1/`：10 个 `local-*/`、`local-matrix.json`、10 份 fixture 验收、`analysis-eval03/04.json`、`manifest.json`（81 文件，`841b80c2…`）。

## 验收表

| 验收面 | 结果 |
|---|---|
| 1 状态契约 | **通过** |
| 2 响应来源区分 | **部分完成**：合成/实收区分已修；真实响应头截断观测未实现 |
| 3 可复跑十场景/报告 | **部分完成**：矩阵已真实复跑；漂移测试未补 |
| 输入哈希/零外部请求 | **通过**（固定输入 0 不一致） |
