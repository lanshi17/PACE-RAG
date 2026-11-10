# PACE R4 内容级专家复核 sidecar

本 sidecar 对固定 R4 审核包的 40 条 must-have × 3 臂（P、A11、S_mmr）逐槽阅读答案和所列原文证据，共 120 个独立判断。每条记录同时给出 `binary_judgment` 与 `verdict`：只有 `expressed_supported` 为 true；其余结果为 false，并明确区分 `not_expressed`、`wording_difference`、`evidence_insufficient`、`expressed_unsupported` 和 `cannot_determine`。

记录绑定固定 R4 `manifest.json` SHA-256、slot、题目、must-have、答案 SHA-256、证据集合 digest，以及原文证据的 source/anchor/字符 span、逐字 quote 和 quote SHA-256。记录没有使用分数或关键词命中替代原文阅读。

产物：

- `pace-expert-content-review-sidecar-20261109.jsonl`：120 条逐槽记录。
- `pace-expert-content-review-sidecar-20261109.manifest.json`：包绑定、计数和方法元数据。

结果计数：`expressed_supported` 53，`not_expressed` 43，`wording_difference` 22，`evidence_insufficient` 1，`expressed_unsupported` 1，`cannot_determine` 0。

完整性回放通过：120 条记录、120 个唯一 slot；每条答案 hash、证据 digest、原文 span/quote 均与 R4 包一致；R4 包校验 `n_rows=40, n_slots=120` 通过，R4 文件未改动。

`reviewer_id` 标为 `codex-independent-content-review`，`attestation_status` 为 `provisional_untrusted_content_review`。这表示内容复核 sidecar 已独立生成，但没有外部专家 roster/密码学信任根，不能把它导入现有 `expert_sidecar` 的受信专家 verdict/生产路径。
