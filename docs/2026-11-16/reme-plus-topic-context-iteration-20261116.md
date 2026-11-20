# ReMe+ 局部主题上下文迭代

本轮继续以 ReMe 作为 workspace、索引和原生检索的所有者，ReMe+ 只负责问题分面、证据门禁、预算装包和生成前后审计。ReMe 官方 quickstart 与集成文档确认的宿主边界为：共享服务使用 `reme start` 后的 `POST /{action}`（例如 `/search`、`/read`、`/reindex`、`/traverse`），进程内使用 `ReMe.run_job(name, **kwargs)`，由宿主管理 `start()`/`close()` 生命周期。项目适配层保持这两条路径，不把答案写回 ReMe workspace。

## 本轮实现

- 长补充片段的主题门控不再把整个父锚点正文复制到生成上下文；生成消息仍只包含原始分片。
- 门控使用分片局部语境，并在没有明显主题断点时继承一个相邻命名病灶句，使没有 CPAM/BPS 词的 CVR/风险阈值句仍可被同一文献识别。
- 远处出现 `Twin pregnancy`、`umbilical`、感染或心脏筛查等主题断点时，不继承前文病灶身份，避免双胎 Doppler 段借用 CPAM 主题。
- 分片句界线不再拆开 `1.6` 这类十进制阈值。
- 原生上下文按锚点选择最小代表片段；代表片段总成本超过原生份额时，份额扩展到上下文预算，保证每个原生锚点至少保留一个可回指片段。
- 分面装包加入意图词优先级：风险分面优先 `CVR`、`hydrops`、`threshold`、`serial` 等，鉴别分面优先血供/主动脉/Doppler，混合分面优先 `hybrid`、`overlap` 和例外词。

## 零请求验证

命令：

```text
PYTHONPATH=. .venv/bin/python benchmark/pace_research/reme_plus_pipeline_offline_audit.py \
  --out tmp/reme-plus-pipeline-offline-audit-20261116-v46.json
```

50 题审计保持 `native_preservation_failure_count=0`，来源召回从 `0.94` 到 `0.95`，平均增加 `1.94` 个补充片段。加入受限的动作与测量/影像细节检索探针后，词面覆盖差为 `+0.004478`；提升题为 PU-L2-017、PU-L3-024、PU-L3-025，没有负向题。这仍是检索代理信号，不能解释为答案质量提升，也不支持把 ReMe+ 宣称为总体优于 ReMe。当前质量晋升仍需同模型、同 Judge、完整 50 题配对评测。

共比较 32 个零请求配置变体；`native_fragment_tokens=1600`、`native_budget_fraction=0.7`、`supplemental_fragment_tokens=1200` 的默认组合并列最佳，原生锚点保留失败均为 `0`。配置扫掠摘要见 [`../../tmp/reme-plus-config-sweep-20261116-v38.json`](../../tmp/reme-plus-config-sweep-20261116-v38.json)，通用探针审计见 [`../../tmp/reme-plus-generic-probe-suite-20261116-v46.json`](../../tmp/reme-plus-generic-probe-suite-20261116-v46.json)。

PU-L3-024 的局部结果：原生片段 `15`、最终片段 `14`、新增片段 `3`，原生锚点完整保留；词面覆盖从 `0.8091` 到 `0.86364`，来源召回从 `0.50` 到 `1.00`，状态为 `complete`。这验证了同一文献中的鉴别和风险证据可被补回，但仅是检索层信号。

随后用 `gpt-4o-mini` 在同一中转站做了两次 q024 端点重试；两次 PACE 生成均收到完整 HTTP `503`，ReMe 生成均复用成功结果，因此没有形成新的 Judge 分数。两次批次均按未知费用封存，合计新增未知费用预留 `$0.007044`；第三次不再发送。详细账本见 [`reme-plus-v37-q024-endpoint-retry-accounting.json`](reme-plus-v37-q024-endpoint-retry-accounting.json)。

作为无请求边界检查，使用旧端点答案回放当前 v37 上下文，引用路由仍为 `citation_routing_complete`，无缺失分面或越界引用；该结果不等价于新答案质量评分，记录见 [`../../tmp/reme-plus-current-context-old-answer-q024.json`](../../tmp/reme-plus-current-context-old-answer-q024.json)。

模型广场随后返回 61 个可见模型。由于 `gpt-4o-mini` 连续两次 503，后续默认配置切换为同属 mini 档且已登记官方价格的 `gpt-4.1-mini`；切换记录见 [`reme-plus-model-selection-fallback-20261116.json`](reme-plus-model-selection-fallback-20261116.json)。历史 `gpt-4o-mini` 结果不与新模型混算。

按“降低速率”要求，配对执行器新增 protocol 级 `request_interval_seconds`，在生成、Judge 和安全请求之间统一等待；本次用 5 秒间隔完成 q025 的 4 请求低速诊断。两臂生成和 Judge 均成功，四轴均为 `1.0 vs 1.0` 平局；单题开发样本不支持超越结论。记录见 [`reme-plus-slow-rate-q025-diagnostic.json`](reme-plus-slow-rate-q025-diagnostic.json)。当前 `.env` 与代码安全默认均为 5 秒。

随后用同一 5 秒间隔完成 q024 第二个低速配对；两题合计 8/8 请求成功，四轴差值仍为 `0.0`，2/2 平局，未形成超越证据。汇总见 [`reme-plus-slow-rate-two-question-summary.json`](reme-plus-slow-rate-two-question-summary.json)。剩余硬预算不足以预留第三题完整配对，最便宜方案保守预留 `$0.013386`，因此没有继续发送。

在剩余预算内做了一个 q025 `gpt-4.1-mini` 自评 Judge 可用性诊断；两臂生成均收到响应但在 512 token 上限截断，未发送 Judge，已知实际费用 `$0.0085016`，不纳入质量结论。记录见 [`reme-plus-gpt41mini-selfjudge-q025-diagnostic.json`](reme-plus-gpt41mini-selfjudge-q025-diagnostic.json)。

为避免端点失败时只能返回空结果，ReMe+ 新增 `ReMePlusPipelineResult.extractive_answer()`：按问题分面从多个候选片段中抽取最多 16 个完整原句，绑定 `[E#]`，对无候选分面写出具体证据不足，并继续经过严格发布门禁。后续 v47 低速配置的 50 题零请求回放中 `50/50` 通过；提高句子上限的独立扫掠把金标后验词面覆盖从约 `0.595` 提到约 `0.651`，最长输出约 11k 字符。该指标仍是词面代理，不代表语义正确性。

宿主可直接调用 `finalize_with_fallback()`：模型答案先走正常严格门禁，空/截断/越界答案自动切换到同一上下文指纹下的抽取式回答；检索状态为 `degraded` 时仍 fail-closed。

## 回归

定向 ReMe+、提示合同、共享中转站回退和配对执行器测试共 `128 collected / 128 passed`，`compileall` 与 `git diff --check` 通过，整个验证过程没有发送模型请求。新增主题上下文回归覆盖两条边界：阈值句继承相邻病灶身份；远处双胎 Doppler 片段不继承 CPAM 身份；同锚点代表片段优先保留问题相关阈值句；通用动作/细节探针不改变答案分面合同；抽取式降级回答可通过严格引用门禁；模型失败自动 fallback 且 degraded 检索仍 fail-closed；低速请求间隔写入 protocol。
