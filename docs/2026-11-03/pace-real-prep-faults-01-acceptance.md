# PACE-REAL-PREP-FAULTS-01 独立验收

判定：父 A 限定故障矩阵通过；整体 PACE_RAG 仍未完成。

证据目录：`benchmark/results/pace_research/runtime/pace-real-prep-faults01-20261103-v1f/`，manifest SHA256 `0ae4aeea`（目录内自校验）。固定 19 场景（18 故障+two_block_429）验证 `ok=true`、19/19；全局 settle 场景在首个 HTTP 和本地 response 后实际命中 `global-ledger.jsonl` settle fsync，`settle_hits=1`、pending 保留、总额 null、后续 reserve 拒绝。旧 fsync 第3次已区分为 reserve checkpoint。报告变体对每场景删除、改 normal、目标 false、金额错误均使同一 exit 检查非零，report_fail 另有删除故障报告变体。原22+6冻结测试与新增测试34 passed；原账本、原库和历史未改；未重跑309，零生产请求。

已关闭：工程故障矩阵、共享真实门禁、候选只读预检与隔离 fixture CLI。仍未关闭：真实付费批次/固定额度、真实源文与专家审核、16-token 标定、M8、B/c/S、PACE 效果优越性。
