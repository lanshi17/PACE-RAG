# PACE-EXTERNAL-INTAKE-01-R2 交付说明

状态：**发布方字段数澄清后的最小材料修订完成，等待 Codex 独立验收。** 暂未具备真实外部输入；120 槽 pending，accepted=0，production_ready=false。

## 1. 字段数澄清

- 单条 record 精确为 **13 字段**，与当前 `expert_sidecar.REQUIRED` 一致；签名字段为 `reviewer_signature_or_attestation`。
- sidecar envelope 独立为 **3 字段**：`sidecar_version`、`package_manifest_sha256`、`records`；不放入 record。
- `slot_reviews.required_fields` 已改为 13 项；`envelope_required_fields` 独立列 3 项；不再以 14 作为合同。
- `signing-contract.json`：record 13、envelope 3、去签名后 bound 12；canonical UTF-8 JSON、Ed25519、`ed25519:<base64>`、32-byte raw public key。
- `sidecar_version` 值是当前代码版本；未来新包须另行发布绑定的版本/协议。原包签名不自动迁移。

## 2. 保留内容

- 父版 120 槽索引逐字节相同；10 题、40 命题、三臂各 40。
- PDF `issuing_body=null`、journal 逐字取自 identity record；全部 source-gaps 三项与路径/sha/JSON 指针保留。
- time-binding proposal、readiness、China unknown/M8 边界不变。
- 先确认未来可信包/身份/签名协议，再让专家签署。

## 3. 机器复算

- `tools/verify_intake.py` 实际重新读取新落盘 JSON/JSONL、R4、dataset、family review、PDF identity 与当前代码 `REQUIRED`/`SIDECAR_VERSION`，断言 13/3/12、索引/来源 hash/指针、真实值 null。
- `verification.json` 全部 checks `ok=true`；旧 `slot_fields_14_exact` 不再存在。
- `freeze-audit.json` 305 项 0 缺失/0 漂移；guard 先安装后验证，`guard-run.json` 含 PID、SQLite ro、0 blocked network；`strace` network/openat。

## 4. 产物

`benchmark/results/pace_research/data/pace-external-intake01r2-20261105-v1/`：README、slot-index、required-inputs、signing-contract、time-binding-proposal、source-gaps、readiness、verification、freeze-audit、guard-run、verify-guard、strace、tools、manifest。

## 5. 边界

无真实专家/roster/公钥/签名/判词；无外部消息、生产批次、claim、私钥。16-token、M8、B/c/S、US$20、真实 50 题评估未完成；无 commit/push。
