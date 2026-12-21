# PACE-EXPERT-SIDECAR-01：外部专家审核 sidecar 导入门禁

DSH 单任务实现，Codex 独立验收。R4 审核包工程已经通过，但 120 个审核槽仍全部等待真实外部专家。此任务只建立 sidecar 的严格导入/验收能力，不生成任何专家判断，不把 DSH、Codex 或测试 fixture 当成专家。

## 冻结对象与范围

只读绑定：`benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1/` 及其 manifest；原始 dataset、EVAL03/EVAL04、evidence.sqlite3、26 份全文、R4 审核包代码/测试、选择/评分/Judge/账本/生产门禁均冻结。不得修改 R4 包或历史产物。新代码仅限 `benchmark/pace_research/expert_sidecar.py`、同前缀测试和新文档；新交付唯一目录：`benchmark/results/pace_research/diagnostics/pace-expert-sidecar01-20261104-v1/`，失败重试换目录后缀。

零模型、嵌入、网络、路由探针和付费请求；不生成真实审核 sidecar，不填写 R4 的任何 null 槽位，不改变 B/c/S 或 production_ready。

## Sidecar 合同

未来每条记录必须唯一绑定：`package_manifest_sha256`、`slot_id`、`question_id`、`must_have_index`、`arm`、`answer_sha256`、`evidence_digest`，以及外部审核者身份、审核时间、verdict、basis_quote、basis_span、reviewer_signature_or_attestation。审核者字段不能是 DSH/Codex/测试身份；basis_quote/span 必须来自该槽位已绑定 evidence，逐字匹配 source text/anchor/page/span/hash；不得用关键词、分数或答案推断代替原文依据。

允许 verdict 仅为 R4 六类枚举。缺字段、重复/额外 slot、错误包/答案/证据 hash、错误 quote/span、非法 verdict、伪造签名、agent_generated 字段、缺 reviewer roster 或时间倒退均结构化拒绝。没有真实 roster 时只能返回 `reviewer_unavailable`，不得用测试身份冒充。

## 必须实现

1. 只读 `validate_sidecar(packet_dir, sidecar_path)` 和公开 CLI（`--validate`/`--import-preview`）；失败返回机器可读 errors 并非零退出，不抛未捕获异常。默认只做 preview，不写包、数据库或生产 registry。
2. 从可信 R4 manifest 和完整审核包重算期望；精确绑定 120 槽，部分提交只能保留 pending，不能宣称完成；包/代码版本漂移拒绝。
3. 输出独立报告：received、accepted、rejected、pending、duplicate、missing、basis_invalid、roster_unavailable、agent_generated_detected；`expert_verdicts_created=0` 必须保持为 0。
4. 测试覆盖空/部分提交、重复/额外槽、错误包/答案 hash、错误或跨槽引用、越界 span、非法 verdict、缺 reviewer、时间倒退、agent_generated、签名缺失/错误、manifest/CSV/packet 漂移、JSON 损坏、路径越界/symlink。所有变体来自隔离完整 fixture。
5. 使用只读+网络 guard 和 strace，保存实际 PID、SQLite mode=ro、网络/写入拒绝记录、测试报告、代码/输入哈希、复现命令。不得删除共享历史 guard。

## 边界

本任务只关闭未来外部审核材料的导入工程，不关闭专家审核本身。没有真实 roster/签名/sidecar 时，不得产出 accepted verdict 或效果结论。真实 50 题评估、16-token、M8、B/c/S、US$20 授权继续未完成。完成退出待 Codex 独立验收。
