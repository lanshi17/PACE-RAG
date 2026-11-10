# PACE-REVIEW-PACKET-01-R1 交付说明

状态：**审核包外部绑定修订完成，等待 Codex 独立验收。** 本任务不生成专家判词、不执行模型/嵌入/网络请求；真实专家审核仍待外部。

## 1. 可信输入与外部校验

- 固定读取 `docs/2026-11-04/pace-review-packet01r1-inputs.json` 的 32413 项 frozen index；实际 dataset、EVAL03/04 units、DB、26 源文本均按索引 hash 校验，0 缺失/0 漂移。
- `build/validate` 均不使用包内自报 artifact 路径或自报哈希作为可信依据；`validate_packet` 从冻结 dataset/EVAL03/04/DB/全文重新构建参考，逐项比较。
- 固定 qid→历史批次：SPECIAL 四题只取 EVAL03，NORMAL 六题只取 EVAL04；不静默跨批次 fallback，不允许 stub/缺失答案。

## 2. 结构与证据

- 10 题、40 个 `(question_id,must_have_index)`，三臂 P/A11/S_mmr；**120 个逐臂审核槽**（每槽独立 null verdict/agent_reviewed=false/pending_external_review/reviewer_id/time/basis null）。
- 每臂保存完整答案、`answer_sha256`、artifact/unit/package hash 与真实 body/status；791 次证据引用、19 个唯一 source、46 个唯一 anchor。
- 每条证据从 DB `evidence_anchors/chunk_texts` + `texts/<source_id>.txt` 读取；校验 source_documents 全文 hash、完整 span 边界、逐字 quote/chunk hash、source_file/text_path、clause/page 与 citation_map 映射；缺映射保留 null 并统计。
- 允许六类判词枚举仅作为 schema；全包未填写任何 verdict。

## 3. 反例

`counterexamples/results.json` 18 类：span/source/quote+rehash/answer+rehash/sourcehash/must_have/duplicate/quote_null/evidence_empty/artifact/unit/package hash/page/mapping/slot verdict/coverage/schema/CSV；每例在完整 40 行包上修改并重算包内 manifest hash，全部被外部校验拒绝。

## 4. 验证/守卫

- 新增测试 2 项通过：结构/120 槽/quote/null verdict，以及完整包 18 类篡改拒绝；冻结 22+6 测试未改。
- `validate_packet` 基线 `ok=true`、40 行、120 槽；`freeze-audit.json` 32413 项 0 漂移；strace 无 socket/connect；DB 只读 URI。
- 未重跑 309，未生成专家结论。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-review-packet01r1-20261104-v1/`：review-items.jsonl、review-table.csv、schema.json、coverage.json、integrity-errors.json、counterexamples、freeze-audit、guard、strace、tests、manifest。

复现：`PYTHONPATH=. python -m benchmark.pace_research.review_packet --out <new_dir>`

## 6. 边界

专家审核、16-token、M8、B/c/S、US$20 授权、真实 50 题评估均未关闭；无 commit/push。
