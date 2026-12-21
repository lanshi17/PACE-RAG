# PACE-DIAG-02 交付（未完成，如实报告）

状态：**部分完成，不能按完成判据交付。** 零模型/嵌入请求。

## 已完成

### F1 配对前输入校验

- `_validate_unit` 在**任何配对筛选之前**校验 `question_id`、授权 arm、`repeat==0`、已声明 status；completed 必须有有限且 [0,1] 的 final。
- `arms` 必须恰为 `[P, A11, S_mmr]`；`comparisons` 必须恰为两项预登记；`repeats` 必须为 1；检验方法按完整文本精确匹配，不再用子串准入。
- 重复 `(qid, arm, repeat)` 拒绝；CLI 非零退出、不覆盖不同结果。
- EVAL-03/04 只读重算数值不变（中位数 −0.006915266 / −0.026242997；EVAL-04 −0.023088235 / −0.014764706）。
- **缺口**：未新增 q/EXTRA、未配对非法分数、未知方法/比较名的专用 pytest 反例。

### F2 保守三态与证据（部分）

- 默认 `unknown`；仅显式 `phase="preflight"` 才 `not_sent`。
- 本地 429/500 矩阵（真实 SDK/LiteLLM + stub）：
  - 生成 429/500：1 请求即停，`http_status` 429/500，`x-request-id=stub-generate-1` 进入单元/partial。
  - 答案 Judge 429/500：2 请求即停，Judge `http_status` 与 `stub-judge_answer-2` 留存。
  - 无响应断开三位置仍 `unknown`，1/2/3 请求硬停。
- **缺口**：安全 Judge 429/500 的返回分支未把 `safety_judge.error_evidence/http_status` 写入单元；账本层 evidence 断言未做。

### F3 指纹（部分）

- `transport.py` 已加入 `CODE_FILES`（50 项）。
- **缺口**：未新建本轮基础/最终报告；未建立绑定当前代码的新本地验收；旧 49 项验收拒绝未验证。

## 未完成

### F4 十题命题级核对

未执行。没有生成任何 `agent_reviewed=true` 的判断，也没有用分数替代原文核对。`per-question-diagnosis` 仍只有 DIAG-01 的结构与分数证据。

### 时间线与候选协议

未在本目录重新生成 64 次时间线（DIAG-01 已有只读版本）；下一次开发评估候选协议未提交。

## 结论

F1 已实现但缺专用反例；F2 仅生成/答案 Judge 闭环；F3 仅清单更新；F4 未开始。**不满足本任务完成条件**，未创建生产批次、未发外部请求。后续应由评审方决定是否重发限定任务。
