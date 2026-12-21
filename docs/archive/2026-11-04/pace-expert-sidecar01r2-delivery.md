# PACE-EXPERT-SIDECAR-01-R2 交付说明

状态：**结构化类型/计数、Ed25519 原始语义与固定包时间约束已补齐；等待 Codex 独立验收。** 无真实 roster/公钥锚，所有公开入口 accepted=0、complete=false。

## 1. 类型与计数

- 对每条 record 先做 dict/type 防御；非对象、list/dict/bool/NaN、非法 slot_id/verdict/reviewer/hash/span 均结构化拒绝，不抛未捕获异常。
- 逐条计数满足 `received = accepted + rejected`（重复同时计入 duplicate/rejected）；`accepted` 恒 0；`pending=120`、`missing=120`、`complete=false`。
- report 只含 JSON 安全类型；NaN 通过 `parse_constant` 直接拒绝。

## 2. 签名语义

- `signing_bytes` 固定 canonical 完整 record（去签名字段），`sign_record`/`verify_record_signature` 仅实现 Ed25519 标准算法；不把公开 sha256 摘要当签名。
- 由于固定受信 roster/公钥锚不存在，普通 `validate_sidecar` 永不调用验签接受路径；所有结构有效记录 `roster_unavailable` 且 rejected，accepted=0。
- 测试私钥仅在 pytest tmp_path 短命生成；验证 valid/wrong key/tamper，不进入生产接受链。

## 3. 包时间

- 只从 R4 manifest 的固定 `created_at` 取包时间；R4 确实没有该字段，故报告 `package_time_unavailable=true` 并 fail closed。
- 不读取可改文件 mtime；utime 前后错误类别稳定。

## 4. 攻击/守卫

- 新测试 9 项通过：自建 roster/伪签、未知 version、test_only、bool index、无时区、1900、未来、跨包/跨槽、任意 record 类型、NaN、签名算法负例、mtime 稳定性、CSV/manifest/包漂移、symlink、CLI 无 roster 开关。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`guard.strace` network/openat。
- R2 frozen index 103 项与 R1 core 41 项均 0 缺失/0 漂移；R4 包未改，120 槽 pending。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-expert-sidecar01r2-20261104-v1/`：guard、strace、tests、junit、counterexamples、freeze-audit、core-41-audit、manifest。

## 6. 边界

真实 roster/公钥/真实 sidecar 不存在；专家审核仍外部待办。16-token、M8、B/c/S、US$20、真实 50 题评估未完成；无 commit/push。
