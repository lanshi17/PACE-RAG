# PACE-RELEASE-LOCK-01 交付说明

状态：**批准 identity/acceptance 不可恢复闩锁已完成，等待 Codex 独立验收。** 真实专家/生产仍外部待办；无生产模型/网络/付费。

## 1. 初始绑定

- real context 初始化前读取 `production_release.release_identity`：固定 index/release 实际 sha 与全部 acceptance 实际 sha。
- release 记录必须包含与 specs 顺序完全一致的 `acceptance_sha256`；缺项/多项/缺文件/改字节在 coord 目录、claim、ledger、凭据、HTTP 之前拒绝。
- 不提供任意 release 路径或自动批准；release 仍固定 registry。

## 2. 不可恢复闩锁

- 每次 real `preflight`/`reserve` 重新计算 identity + acceptance 实际 hash，与初始化固定值比较。
- 撤销、恢复、合法替换、acceptance 漂移、缺失/非法 release 的首次观察即设置内存闩锁，并调用 `run.halt` 持久停机；即使 halt 写盘失败，内存闩锁保持，后续仍拒绝且 `valid=false`。
- 恢复原文件/记录不能解锁；不重置或改写已有 pending/known/unknown，不补跑该 run_id。

## 3. CLI/factory

- `validate_and_build(real=True)` 与 `real_cli run` 共用同一 acceptance/release 绑定；CLI 在创建 run 目录、claim、凭据、HTTP 前拒绝缺失/错误批准。
- 本地 real=False 路径保持原行为；production registry 仍不存在。

## 4. 验证

- 新测试 6 项（含单题 loopback CLI：6 HTTP/3 completed，实际封存）+ 冻结 34 项，共 **40 passed / exit 0**。
- 机器报告 `counterexamples/results.json` 40 项；`guard-run.json` 实际 PID、SQLite 只读事件、0 blocked network；`guard.strace` network/openat。
- `freeze-audit.json` 33,030 项 0 缺失/0 漂移。
- 未跑 309、无生产请求、无付费批次、无 commit/push。

## 5. 产物

`benchmark/results/pace_research/runtime/pace-release-lock01-20261104-v1/`：guard、strace、tests、junit、counterexamples、freeze-audit、manifest。

## 6. 边界

专家审核、16-token、M8、B/c/S、US$20 授权、真实 50 题评估未完成；production_ready=false。
