# PACE-EXPERT-SIDECAR-01 交付说明

状态：**未来外部专家 sidecar 的只读 validate/import-preview 门禁已建立，等待 Codex 独立验收。** 未生成真实或测试专家判词，R4 槽位保持 null。

## 1. Sidecar 合同

每条记录精确绑定：`package_manifest_sha256`、`slot_id`、`question_id`、`must_have_index`、`arm`、`answer_sha256`、`evidence_digest`、reviewer 身份/时间/verdict、`basis_quote`、`basis_span`、`reviewer_signature_or_attestation`。

- 只接受 R4 六类 verdict；禁止 DSH/Codex/agent/test/fixture 身份。
- `basis_span` 使用全文绝对字符偏移，必须落在该槽 evidence span 内，`basis_quote` 与 source quote 逐字一致；跨槽/越界/错误 hash 拒绝。
- `reviewer_signature_or_attestation` 按记录核心字段 canonical sha256 完整性摘要校验；真实密码学签名由外部 roster/签名体系提供。
- 没有真实 roster 时返回 `reviewer_unavailable`，不接受任何记录；test-only roster 仅在显式 `--allow-test-roster` 下用于本地测试。

## 2. 导入/预览

- `validate_sidecar(packet_dir, sidecar_path, roster_path=None)` 只读；公开 CLI `--validate`/`--import-preview`。
- 从可信 R4 manifest 与完整包重算：`validate_packet` 包/CSV/manifest/code 漂移拒绝，精确 120 槽。
- 部分提交保持 pending（119）；完整 120 fixture 仍 `expert_verdicts_created=0`；不写包/DB/registry。
- 报告字段：received/accepted/rejected/pending/duplicate/missing/basis_invalid/roster_unavailable/agent_generated_detected/expert_verdicts_created。

## 3. 测试/守卫

- 新测试 **6 passed / exit 0**：空/部分/完整、重复/额外、错包/答案/证据、错/跨/越界 basis、非法 verdict、缺 reviewer、时间倒退、agent_generated、签名缺失/错误、CSV/manifest 漂移、损坏 JSON、symlink。
- fixture 明确 `test_only:true`，仅位于隔离临时目录，不进入交付、不产生 accepted 写入。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`guard.strace` network/openat；未清理共享历史 guard。
- `freeze-audit.json` 41 项 0 缺失/0 漂移；R4 包未改。

## 4. 产物

`benchmark/results/pace_research/diagnostics/pace-expert-sidecar01-20261104-v1/`：guard、strace、tests、junit、counterexamples、freeze-audit、manifest。

## 5. 边界

无真实 roster/签名/sidecar，专家审核仍外部待办；16-token、M8、B/c/S、US$20 授权、真实 50 题评估未完成；无 commit/push。
