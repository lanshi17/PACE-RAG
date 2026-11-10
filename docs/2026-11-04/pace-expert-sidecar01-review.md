# PACE-EXPERT-SIDECAR-01 独立复核更正：撤回工程验收

此前记录的 sidecar 工程通过结论撤回。R4 审核包未变，120 个真实专家审核槽仍全部 pending。

独立攻击复现位于 `benchmark/results/pace_research/diagnostics/pace-expert-sidecar01-review-20261104-v1/`。攻击者自建普通 JSON roster（`test_only=false`、external=true、active）、为记录计算公开可复现的 `sha256(canonical-json)`，再提交任一或全部120个槽。当前公开 `validate_sidecar(..., roster_path=attacker_file)` 返回 `accepted=1` 或 `accepted=120, complete=true`。这不是签名或身份认证，调用方可自行授权自己。

其他独立反例也被接受：任意未知 `sidecar_version`、顶层 `test_only=true`、bool `true` 冒充整数 must_have_index=1、无时区时间、早于任务/数据的 1900 审核时间。单纯错误摘要可拒绝，但不建立真实性。运行结果均为隔离合成资料，没有写入R4，也不代表发生了真实审核。

主因：CLI允许调用方指定 roster 路径；没有受信 roster 根或固定 hash；所谓 attestation 只是任何人可重算的公开摘要；只靠 reviewer_id 子串黑名单拦身份；sidecar版本未约束。没有真实 reviewer roster 和信任锚点时，当前导入器必须 fail-closed，任何记录都不得标 accepted/complete。
