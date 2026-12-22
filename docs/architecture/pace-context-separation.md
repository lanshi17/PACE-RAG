# PACE 与上下文窗口优化器的职责分离

PACE 是知识库问答系统的真值与检索层，负责语料、版本、BM25 与向量 RRF、证据选择、引用核验和发布门。应用编排位于 `src/prenatal_rag/application/`，通过 `KnowledgeBase` 与 `Generator` 两个小接口串起流程。

ReMe 不属于知识库框架。它是问答阶段必经的上下文窗口优化器：接收 PACE 已检索并锚定的证据，在 token 预算内重排、去冗余和打包，然后交给生成模型。它不能替代 PACE 检索，不能提供证据真值，也不能写回 PACE 证据库。

```text
问题 → PACE KB（条件解析 → BM25+向量 RRF → 证据包）
                         ↓
              ReMe（必经的上下文窗口重排/压缩）
                         ↓
                 生成模型 → PACE 核验/发布门
```

`prenatal_rag` 不依赖 `pace_runtime`；后者只调用 PACE 的传输无关契约。`src/prenatal_rag/application/answer.py` 负责核心 `search → render → generate → verify → publish`；通用工作流要求显式注入上下文优化器与发布检查，ReMe QA 入口强制执行 `context.optimize_response` 后再生成。PACE KB schema v2 会在 trace 中记录每个查询分面命中的已选证据编号，ReMe 据此判断预算压缩是否丢失分面证据；该检索覆盖信号不代表语义蕴含，最终 claim binding 仍由 PACE 独立核验。ReMe 发布检查要求答案逐项确认未覆盖分面、缺少角色和缺失比较方；未确认时不发布。旧服务响应没有归属 trace 时，ReMe 使用兼容的词面覆盖回退并标注其依据。

兼容的 `ReMePlusPipeline.finalize_answer()` 只报告本地引用/分面审计，不执行 PACE `verify`，因此其结果明确带 `publication_ready=false`。调用真实 ReMe 和 PACE 发布核验的默认入口是异步 `run_qa`。

对 v2 响应，提示展示分面对应的已选证据编号；发布检查要求每个已覆盖分面引用至少一条归属证据，或明确声明该分面证据不足。此检查仅按全答案的引用编号判断路由，不能证明该引用对应的文字回答了该分面，也不能证明语义蕴含。缺少或损坏归属映射时拒绝发布；v1 无归属映射时保留旧行为。`verify_and_decide` 接收完整的优化后 `SearchResponse`，用同一证据集合执行 PACE verify 和分面检查。

默认异步 `pace_runtime.qa.run_qa` 与 `run_qa_with_reme` 是同一入口，调用真实 ReMe `CompactContextStep`，并将受保护的 PACE 证据交给生成器后再执行 PACE 核验。旧同步接口已改名 `run_qa_local_experiment`，旧 `create_answer_workflow` 拒绝调用，本地实验可显式使用 `create_local_experiment_workflow`。通用 `AnswerWorkflow` 可注入任意优化器，不能单独保证真实 ReMe 必经。相关验证记录见[入口审计](../archive/2026-11-30/pace-mandatory-reme-entrypoint-audit.md)、[完整链路验证](../archive/2026-12-01/pace-reme-qa-full-path-validation.json)。
