# PACE-MANUAL-BINARY-01 交付说明

状态：**本地人工是/否判断题 CLI 已实现，等待 Codex 独立验收。** 不要求专家身份/签名；不把本地人工判断升级为正式专家签核。

## 1. 交互

- 标准库 CLI：`.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl`
- 每槽显示题干、must_have 命题、该臂完整答案、该臂全部 evidence 的 source/anchor/page/span/quote（不截断）。
- 仅一个问题：该答案是否表达命题且得到所列原文支持？按键 `y/是/1`、`n/否/0`、`s`、`q`；非法输入重问，EOF/Ctrl-C 保存退出，不推断。
- `--question-id`、`--arm` 可筛选；非法过滤在创建输出前拒绝。

## 2. 持久化/恢复

- 每次明确判断后立即 append + flush + fsync；失败硬停、结构化非零。
- 同一 `--output` 自动恢复并跳过已合法绑定同槽；严格校验 schema/version、13 个输出字段、包/槽/题/答案/evidence hash、bool 类型、UTC 时间、重复/损坏/NaN、symlink/受保护路径；任何错误在追加前拒绝且字节不变。
- 记录含 `judgment` 严格 bool、`kind=manual_binary_judgment`、`expert_signoff=false`；无 expert_verdict/accepted/agent_reviewed。

## 3. 测试/守卫/冻结

- 新增 `tests/test_manual_judgment.py` **10 passed / exit 0**：真实 120 槽显示、是/否/非法/跳过/退出/EOF/Ctrl-C、恢复、过滤、篡改/重复/NaN、symlink/受保护、fsync 故障。
- 测试临时数据仅在 pytest tmp_path；交付无真实人工判断。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite 只读、0 blocked network；`tests.strace`/`demo.strace` network/openat。
- `freeze-audit.json` 332 项 0 缺失/0 漂移；R4 包未改。
- `help`/只读演示以 `q` 退出，未写入判断文件。

## 4. 产物

`benchmark/results/pace_research/diagnostics/pace-manual-binary01-20261105-v1/`：tests、junit、guard、strace、demo、freeze、manifest。

## 5. 边界

本地判断不是正式专家审核；无 accepted sidecar、无评分、无生产链、无网络/模型/嵌入请求；真实专家/50 题/16-token/M8/B/c/S/US$20 未完成；无 commit/push。
