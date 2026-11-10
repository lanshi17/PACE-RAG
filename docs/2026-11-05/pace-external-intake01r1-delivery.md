# PACE-EXTERNAL-INTAKE-01-R1 交付说明

状态：**接收清单 F1/F2/F3 修订完成，等待 Codex 独立验收。** 暂无真实外部输入；120 槽 pending，accepted=0，production_ready=false。

## 1. F1 字段/签名合同

- `required-inputs.json` 的 `slot_reviews.required_fields` 精确列出 14 项：`sidecar_version`（envelope）+ 当前 `expert_sidecar.REQUIRED` 的 13 个 record 字段，签名字段为 `reviewer_signature_or_attestation`。
- `signing-contract.json` 写明 canonical UTF-8 `json.dumps(ensure_ascii=False, sort_keys=True, separators=(",", ":"))`、排除唯一签名字段、Ed25519、`ed25519:<base64>`、32-byte raw 公钥；绑定包/槽/答案/证据/判词/依据/身份/时间。仅合同，不含密钥/签名样例/判词。
- 明确当前 import 关闭；未来需先确认新可信包时间/固定身份/公钥/签名协议，旧包签名不自动迁移。

## 2. F2 PDF

- `source-gaps.json` 的 PDF `issuing_body=null`；`journal` 逐字取自已核实 `identity-review.json`（中华医学杂志 2022, 102(10):697–703），并记录 JSON 指针与文件 sha。
- PDF 身份记录与原件均在实际冻结索引内；不联网、不从期刊推发布机构、不猜字段。

## 3. F3 缺源

- 完整登记 `source-family-review.missing_sources` 三项：ISPD 2015 statement、China screening 2022、ISUOG mid-trimester prior version；未知正式题名/机构/原件保持 null。
- 每项有来源文件路径/真实 sha/JSON 指针；China 占位 ID 的 dataset question_id（PU-L3-PRE007/PRE012/PRE010）与 JSON 指针已列。
- 区分 2006/2013/2023 心脏三版全文在库、但临床命题/当前有效性 unknown；不把替代关系写成原文齐备或命题已审核。

## 4. 索引/复算

- 120 槽索引逐字节沿用父版（`parent_index_byte_identical=true`）；10 题、40 命题、三臂各 40。
- `tools/verify_intake.py` 实际重新读取落盘 JSON/JSONL、R4 包、PDF identity、family review、dataset 后再生成 `verification.json`，不信任生成时内存。
- `freeze-audit.json` 287 项 0 缺失/0 漂移；guard 先安装后生成/验证，strace network/openat，无 PACE 请求。

## 5. 产物

`benchmark/results/pace_research/data/pace-external-intake01r1-20261105-v1/`：README、slot-index、required-inputs、signing-contract、time-binding-proposal、source-gaps、readiness、verification、freeze-audit、guard-run、verify-guard、strace、tools、manifest。

## 6. 边界

无真实专家/roster/公钥/签名/判词；无外部消息、生产批次、claim、隐私密钥。16-token、M8、B/c/S、US$20、真实 50 题评估未完成；无 commit/push。
