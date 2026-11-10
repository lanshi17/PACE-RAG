# PACE-REVIEW-PACKET-01-R3 交付说明

状态：**R3 manifest 完整合同、CLI 失败封口与真实 guard 已完成，等待 Codex 独立验收。** 不生成专家判词；零 PACE 网络/模型/嵌入/付费。

## 1. 确定性 manifest 合同

- `_manifest_expected()` 为共享纯函数：固定 artifact/version/selection_rule/selection/计数/三臂/枚举/canonicalization/reproduce/请求与审核计数，输入绑定 R3 inputs+release、dataset、EVAL03/04、DB 和 26 源文本，当前 `code_files` 精确为 `review_packet.py` + `test_review_packet.py`。
- `validate_packet` 不使用候选 manifest 构造预期；直接与实际文件、可信索引、当前代码/测试 hash 生成完整预期，canonical 全字段比较。缺/多/错类型/错值/伪依赖拒绝。
- `files` 递归覆盖所有产物，仅排除根 `manifest.json`；拒绝绝对路径、`..`、目录、symlink、逃逸、缺失或多余项。

## 2. R2 8 类残项

- 已重放并拒绝：artifact、external/expert 计数、arms、selection_rule、canonicalization、reproduce、n_questions/n_slots、code_files 多余 fake 依赖、code hash、缺字段、空 manifest。
- 同时保留原 11 及 R1 10 类反例；`counterexamples/results.json` 共 **38 例全部拒绝**。

## 3. CLI / build 失败

- 公开 `--validate` 与 `--out`；缺源、输入漂移、目录已存在、损坏 JSON 均返回结构化 `ok=false` 和非零退出，无 traceback 作为协议；已存在目录不修改。
- 成功基线 `ok=true`，40 行、120 槽、791 摘录。

## 4. 测试/守卫

- 新增测试 **3 passed / exit 0**：完整合同、38 类反例主路径、CLI 缺源/已有目录/损坏 JSON。
- 实际先 `install_guards` 再导入/调用；`guard-run.json` 含 PID、SQLite ro 事件、0 blocked network；`guard.strace` 网络+openat；未清理共享/tmp 历史 guard 记录。
- `freeze-audit.json` 32,739 项 0 缺失/0 漂移；strace 无外部连接。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-review-packet01r3-20261104-v1/`：review-items.jsonl、review-table.csv、schema、coverage、integrity、counterexamples、freeze-audit、guard-run、guard.strace、tests、manifest。

## 6. 边界

真实专家审核、16-token、M8、B/c/S、US$20 授权、真实 50 题评估未完成；无 commit/push。
