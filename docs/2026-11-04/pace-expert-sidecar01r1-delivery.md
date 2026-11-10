# PACE-EXPERT-SIDECAR-01-R1 交付说明

状态：**伪造 reviewer/签名路径已封闭；无真实信任根时全部 fail-closed，等待 Codex 攻击验收。** R4 包未改，120 槽保持 pending。

## 1. 信任链封闭

- 公共 `validate_sidecar(packet_dir, sidecar_path)` 与 CLI 不再接受 `roster_path`、`--roster` 或 `--allow-test-roster`。
- 固定信任常量当前明确为：
  - `TRUSTED_ROSTER_PATH = None`
  - `TRUSTED_ROSTER_SHA256 = None`
- 因此无真实 roster/密码学锚时，任何记录都返回 `roster_unavailable`，`accepted=0`、`complete=false`、`expert_verdicts_created=0`。
- 删除了公开 `sha256(canonical-json)` 充当签名认证的逻辑；不靠 reviewer_id 子串黑名单建立信任。

## 2. 严格 schema/time

- 固定 `sidecar_version="pace-expert-sidecar-1r1"`；顶层只允许 version/package/records，`test_only` 属未知字段。
- 记录字段精确；`must_have_index` 等使用严格 int（bool 拒绝）；hash 必须 64 hex。
- `reviewed_at` 仅接受带 `Z` 的 UTC 规范时间，拒绝无时区、1900 早于包时间、未来时间及同一 reviewer 时间倒退。
- `basis_span` 必须落在绑定 evidence 的 span 内，quote 逐字一致；跨槽/越界拒绝。

## 3. 攻击矩阵

新测试 6 项通过，覆盖：单条/120 条自建 roster 伪签、公开 sha 冒充签名、未知 version、`test_only=true`、bool index、无时区、1900、未来时间、伪身份、跨包/跨槽、错误 answer/evidence hash、重复/额外 slot、CSV/manifest/包漂移、JSON 损坏、sidecar symlink。所有完整请求在无真实 roster 时均 `accepted=0`。

## 4. 守卫/冻结

- 实际 `install_guards` 先安装后测试；`guard-run.json` 含 PID、SQLite ro、0 blocked network；`guard.strace` network/openat。
- `freeze-audit.json` 41 项 0 缺失/0 漂移；R4 manifest/CSV/120 null 槽未改。
- 无 PACE 网络/模型/嵌入/生产请求，无付费批次，无 309，无 commit/push。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-expert-sidecar01r1-20261104-v1/`：guard、strace、tests、junit、counterexamples、freeze-audit、manifest。

## 6. 边界

真实 roster、外部密码学签名/真实 sidecar 均不存在；专家审核本身仍外部待办。16-token、M8、B/c/S、US$20、真实 50 题评估未完成。
