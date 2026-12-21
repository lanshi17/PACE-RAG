# ReMe+ 架构迭代与预算封存

本轮把 ReMe+ 从离线选择器升级为可运行的宿主编排层。ReMe 继续拥有 workspace、Markdown
记忆和索引；ReMe+ 通过 ReMe 的 `POST /search` 或 Python SDK search 接口完成分面检索、
候选去重、证据预算和答案合同。默认保留 ReMe 原生上下文，新增分面证据只能在显式预算内
追加。整体问题 RRF 权重为 `0.5`，独立子问权重为 `1.0`；HTTP 调用单次发送、无隐藏重试；
SDK 异步调用使用 `run_async()`。

真实 ReMe 运行时接入已在隔离环境完成，见 [`reme-runtime-integration.md`](reme-runtime-integration.md)：
HTTP health/search/read、官方 Python SDK `run_job("search")` 和 `run_async()` 均已跑通，
版本为 ReMe `0.4.2.2`、AgentScope `2.0.11`，模型请求数为 `0`。
首次索引未就绪的空结果会触发一次显式 `reindex` 和同查询重试；若仍为空才进入
`degraded/native_empty`，不会生成正常完成的空证据回答。分面检索不重复触发重建。

实现：

- `prenatal_rag/evidence/reme_plus_pipeline.py`
- `HttpReMeBackend`
- `ReMePlusPipeline.run()` / `run_async()`
- `EvidenceStoreBackend`：将 PACE 真值层 BM25 作为可选补充召回
- 普通 ReMe Markdown 与 PACE `# Evidence N` 锚点均可回指
- `[Part x/y]` 命中最多读取两个 ReMe workspace 路径作为追加证据，不替换原生上下文
- 分面缺口时可从已命中文档做一跳 wikilink 邻域扩展，最多读取 4 个关联 Markdown；扩展有界、
  可追踪，并且只有补证成功后才重新计算分面覆盖
- 邻域读取结果按 `graph_fragment_tokens`（默认 1200）切成可装包片段，锚点头和来源路径随片段保留
- 普通 facet/read 补充命中按 `supplemental_fragment_tokens`（默认 1200）切分；ReMe 原生上下文
  不切分、不删减，补充片段才参与自适应装包
- `status=degraded`、失败 trace、未覆盖分面和 deterministic fingerprint
- 显式来源比较的来源身份路由：缺失的一方不会继承另一方的候选证据
- 原生 ReMe 上下文按原子集合保留；`coverage_repair` 默认关闭并单独记录替换 ID
- 新增候选提示 `pace-reme-plus-facet-contract`：把分面覆盖清单写入生成合同，并在生成后提供
  citation/facet routing audit；尚未用新模型批次验证，因此不替换当前 v4 默认提示
- `ReMePlusPipelineResult.generation_messages()` 提供同源的 system/user message、证据编号和
  message SHA-256，`result.audit_answer(answer)` 与 `result.finalize_answer(answer, strict=True)`
  提供同一结果对象上的引用/分面发布门禁

验证使用项目 Python 3.12 环境，未发出外部请求：

```text
.venv/bin/pytest -q tests/test_reme_plus.py tests/test_reme_plus_pipeline.py \
  tests/test_qa_judge_env.py tests/test_paired_framework_run.py
57 passed
```

附加运行时回归（含 smoke、diag02a）共 `117 passed`；未发出模型请求。

新增运行时离线审计 [`reme-plus-pipeline-offline-audit-20261116-v3.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v3.json)：
50 题、ReMe 原生上下文保留失败 `0`，词面覆盖差 `0.0000`，来源召回差 `0.0000`。
这不是质量提升，但修复并验证了运行时第二次装包不会损失 ReMe 已选证据；本轮补充召回平均只
在预算允许时增加 `0.04` 个片段。`coverage_repair` 仍保持关闭，因为查询词面相关性不足以
证明替换后的金标支持更好。显式 repair 诊断记录在
[`reme-plus-pipeline-offline-audit-20261116-repair.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-repair.json)：
词面覆盖 `-0.01366`、原生保留失败 `30/50`，因此不晋升为默认策略。

对已完成的 50 题答案做回溯合同审计见
[`reme-plus-answer-contract-audit-20261116.json`](../../tmp/reme-plus-answer-contract-audit-20261116.json)：
历史结果曾报告 PACE 引用路由完整率 `45/50`、ReMe `43/50`，但该完整率已失效：审计重排证据后错误地沿用原始引用编号。修复说明见 [2026-11-19 检查点](../2026-11-19/pace-v11-evaluation-checkpoint.md)。无引用答案的历史计数为 PACE `3/50`、ReMe `7/50`。
这是引用/分面路由信号，不是正确性或语义支持证明，但说明新增合同后检有可测的行为差异。

统一中转站配置现在支持只设置 `RAG_API_KEY` 与 `RAG_API_BASE`。显式 Judge 变量存在时仍
优先，否则 Judge 复用 RAG 变量；密钥不会进入 trace、fingerprint 或 release JSON。

`20261116-reme-plus-vs-reme-micro-v2` 已记账：3 次有 usage 请求、官方价折算已知成本
`$0.02719205`、未知成本 `$0`。生成和 Judge 都触发 `max_output_tokens`，没有完整配对分数，
该批次封存且不重试。项目保守暴露由约 `$9.90247155` 更新为 `$9.92966360`，距 `$10`
上限约 `$0.07033640`；在新预算到位前不再发送模型批次。

这轮证明了架构的可部署性和 ReMe 原生上下文无回归边界，尚未证明整体答案质量超过 ReMe。
单题完整对照的四轴均值 `+0.0125` 仍只是开发信号；更大规模的相同模型、Judge、预算和
独立题集配对评测才是晋升条件。

来源前提修复后的零请求回归见
[`reme-plus-pipeline-offline-audit-20261116-v8.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v8.json)：
分面去重后 50 题分面数为 `58`，原生片段保留失败仍为 `0`；PU-L3-026 的“中国指南”缺口被
明确暴露为 2 个未覆盖分面，避免把 ISUOG 片段路由成中国指南证据。冻结 ReMe 池词面覆盖差为
`+0.00184`，仍是检索代理指标，尚未证明答案四轴分数提升。
