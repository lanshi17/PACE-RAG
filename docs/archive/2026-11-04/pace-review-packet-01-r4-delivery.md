# PACE-REVIEW-PACKET-01-R4 交付说明

状态：**三处机械补全完成，等待 Codex 独立验收。** 不生成专家判词；零 PACE 网络/模型/嵌入/付费。

## 1. A：类型敏感比较

- `coverage`、`integrity`、`schema` 与可信参考的全部比较改用 `_canon` canonical JSON，不再使用 Python `==`/`!=`。
- 已拒绝 `coverage.expert_verdicts=0→False`、`integrity.answers_missing=0→False`、`schema.agent_reviewed.const=false→0`；合法数据/固定 schema 仍通过。

## 2. B：symlink/越界先检查

- `_actual_files` 先检查输出根、父目录、每个 entry 的 symlink 和 resolve 越界，再判断 `is_file`；文件链接、目录链接、父目录链接、根输出链接均拒绝。
- 正常嵌套 `manifest.json` 仍按普通文件列入 files；根 manifest 仍是唯一排除项。

## 3. C：26 全文实际绑定

- `_input_binding` 对清单中全部 26 个全文逐项调用实际 `_check_trusted`，并校验数量恰为 26；不再只返回索引旧 hash。
- 测试观察并证明 26 条全文均进入校验；隔离 fixture 验证非选中来源缺失/漂移会拒绝，未改原文本。

## 4. 保留项

- 40 行/10 题/120 槽、CSV 全字段、791 摘录、46 anchor、19 source、严格 manifest、CLI 结构化失败保持通过。
- R4 INPUTS/RELEASE 已切换；原数据/DB/26 文本/运行链冻结。

## 5. 验证/守卫

- 新增测试 **4 passed / exit 0**；原 22+6 未改。
- 实际先 `install_guards` 再导入/测试；`guard-run.json` 含 PID、SQLite ro、0 blocked network；`guard.strace` 网络+openat；未清理共享 `/tmp` 历史 guard。
- `freeze-audit.json`：32,981 项 0 缺失/0 漂移。
- `counterexamples/results.json`：44 例全部拒绝（原 38 + R4 类型 3 + symlink 4，另含既有 manifest 类）。

## 6. 产物

`benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1/`：review-items.jsonl、review-table.csv、schema、coverage、integrity、counterexamples、freeze-audit、guard-run、guard.strace、tests、manifest。

## 7. 边界

专家审核、16-token、M8、B/c/S、US$20 授权、真实 50 题评估均未完成；无 commit/push。
