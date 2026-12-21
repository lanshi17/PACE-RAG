# PACE-REVIEW-PACKET-01-R2 交付说明

状态：**审核包完整合同、CSV 全字段、schema/manifest 校验与公开 validate CLI 已完成，等待 Codex 独立验收。** 不生成专家判词；零 PACE 网络/模型/嵌入/付费。

## 1. 完整外部合同

- 可信输入仍取 32,540 项 frozen index；dataset、EVAL03/04、DB、26 全文实际 hash 全匹配（`freeze-audit.json` 0/0）。
- `validate_packet` 不再使用字段白名单：从可信输入重建完整 40 行参考（含 schema_version、题干、difficulty/type、精确三臂全部字段、evidence_index、citation/mapping、source path、全部 120 槽字段），与包内行做 canonical JSON 全字段严格比较；bool/1 类型差异不会相等。
- 固定题→EVAL03/EVAL04 批次；无 fallback；三臂/120 槽身份与唯一性严格校验。

## 2. CSV / schema / manifest

- CSV 使用与生成器同一序列化规则，完整 120 行：slot_id、question、must_have index/text、arm、完整 answer/hash、artifact_path、evidence count/indexes、verdict、agent_reviewed、review_status、reviewer/time/basis；中文/多行保持合法。
- schema 为固定完整合同：精确三臂、完整 evidence 字段、120 槽身份/枚举/空值约束；validator 与固定 schema 逐字段比较。
- manifest 必填 artifact/selection/规则/计数/输入/code+test/files/reproduce；files 递归覆盖所有产物（除自身），拒绝空 files、绝对路径、`..`、目录/symlink/缺失/多余项，逐文件实际 hash。代码/测试 hash 当前绑定。

## 3. 反例

`counterexamples/results.json` 26 例：原 11 类 + R1 的 CSV answer/verdict、slot.question_id、difficulty、artifact_path、evidence_index、空 schema、空 manifest、伪造 integrity、extra arm 等。每例均在完整 40 行/120 槽包上修改并重算 manifest，全部被拒绝。

## 4. 验证/守卫

- 新增测试 2 项通过；冻结 22+6 未改。
- `install_guards` 实际运行记录 `guard-run.json`：0 blocked network，SQLite 原库只读；`guard.strace` 无外部 socket/connect。
- `validate_packet` 基线 40 行/120 槽，`ok=true`；公开 CLI `--validate` 失败非零、结构化输出。

## 5. 产物

`benchmark/results/pace_research/diagnostics/pace-review-packet01r2-20261104-v1/`：review-items.jsonl、review-table.csv、schema.json、coverage.json、integrity-errors.json、counterexamples、freeze-audit、guard-run、guard.strace、tests、manifest。

## 6. 边界

真实专家审核、16-token、M8、B/c/S、US$20 授权、真实 50 题评估均未完成；无 commit/push。
