# PACE-EXPERT-SIDECAR-01-R3 交付说明

状态：**严格 UTC/微秒/高水位与缺包时间独立校验已完成，等待 Codex 独立验收。** 真实入口 accepted 恒 0、complete 恒 false；R4 120 槽仍 pending。

## 1. 固定时钟

- `validate_sidecar` 每次调用只捕获一次 UTC now；`_parse_time` 不接受任何未来时间容差。
- 仅接受规范 `...Z` UTC；严格日历解析；`reviewed_at > now`（含 +1 微秒/+0.5 秒）拒绝；等于 now 可通过时间原语。
- 包时间只从 R4 manifest `created_at` 获取；R4 无该字段时 `package_time_unavailable=true`，仍独立校验 reviewed_at 类型、UTC 格式、日历、未来与单调性；不使用 mtime。

## 2. 单调高水位

- 同一 reviewer 维护 high-water mark；仅接受时间不降低基准。
- 序列 10:30→10:20→10:25：后两项均 `reviewed_at_backwards`，基准保持 10:30；等于 10:30 允许；不同 reviewer 独立。

## 3. 类型/签名/计数

- 任意 JSON 类型稳健拒绝：数字/string/list/None、bool index、非法 slot/verdict/reviewer/hash/span、NaN 均不抛未捕获异常；`received=accepted+rejected`，accepted 恒 0。
- Ed25519 原语使用标准库；私钥字节作为公钥拒绝，错公钥/签后改字段拒绝；无固定 roster/公钥锚，原语不进入生产 accepted 路径。
- 重复/额外槽、120 条伪审核、旧 version/test_only/跨包等继续拒绝。

## 4. 测试/守卫/冻结

- 新测试 **10 passed / exit 0**；pytest 临时目录固定 `tmp/pace-r3-pytest`，不写 `/tmp`。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`guard.strace` network/openat。
- 128 项 R3 frozen、41 项 core、103 项 R2 均 0 缺失/0 漂移；R4 包未改。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-expert-sidecar01r3-20261104-v1/`：guard、strace、tests、junit、counterexamples、freeze-audit、core-41-audit、r2-103-audit、manifest。

## 6. 边界

无真实 roster/公钥/真实 sidecar；专家审核、16-token、M8、B/c/S、US$20、真实 50 题评估未完成；无 commit/push。
