# PACE-REVIEW-PACKET-01：F4 十题命题级原文核对包（只读）

DSH 实施，Codex 独立验收。本任务只生成供真实专家逐条审核的证据包，不执行模型请求，不新增/修改数据库，不产生 agent_reviewed=true，不把分数、关键词或助手推断当原文判断。

## 范围

从已封存 EVAL-03/EVAL-04、DATA v3、三臂 units/answers/evidence package 中固定抽取 10 个题目（题目集合和选择规则写入 manifest，不能用分数挑选；推荐覆盖四个 L4/比较或版本敏感题及六个普通题）。每题逐条展开全部 40 项 must_have：

- 原始 question_id、题干、must_have 原文和稳定 index；
- P/A11/S_mmr 三臂答案原文、answer hash、对应 unit/batch/artifact hash；
- 当前选中证据的 source_id、anchor_id、clause、page、span 起止、quote 原文、text_sha256、证据包 hash；
- 证据与答案的可追溯映射（只能来自已保存引用/回指；没有映射写 null）；
- `expert_verdict`: null，`agent_reviewed`: false，`review_status`: `pending_external_review`。

每条 must_have 必须允许专家选择且仅选择：`expressed_supported`、`expressed_unsupported`、`not_expressed`、`wording_difference`、`evidence_insufficient`、`cannot_determine`，并填写 reviewer_id、reviewed_at、basis_quote/span。生成器不得填 verdict、不得按分数或关键词自动判定。缺字段、答案缺失、span/hash 不一致必须记录为数据错误并保留该行，不能静默修补。

## 完整性与边界

严格读取现有冻结材料；原文 quote 必须与 source text span 和 hash 一致，不能拼接或改写成“支持”。选择、渲染、Judge、评分和账本代码冻结。输出包括逐条 JSONL、审阅表、schema、完整性错误报告、覆盖统计、manifest/source hashes、复现命令和零外部请求 guard。完整性统计要区分：可追溯证据、证据缺失、答案缺失、尚待专家判断；不生成效果结论、不更新 B/c/S。

审阅包不得覆盖历史产物，目录：`benchmark/results/pace_research/diagnostics/pace-review-packet01-20261103-v1/`。新增测试只验证 schema、逐字 quote/hash、40 条×10 题、三臂覆盖、null verdict 和拒绝篡改；不要修改冻结测试。专家完成后由后续任务导入带身份的 review sidecar，本任务不模拟签名或审核。
