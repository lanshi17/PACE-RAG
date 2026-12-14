# 问答入口的 ReMe 必经约束审计

**最新状态（2026-12-01）：** 默认 `run_qa` 已切换到真实 ReMe 异步入口，旧同步实现改名为 `run_qa_local_experiment`；旧 `create_answer_workflow` 拒绝调用，本地实验可显式使用 `create_local_experiment_workflow`。以下内容是此前的审计快照。通用 PACE `AnswerWorkflow` 仍是可注入任意优化器的底层组件，不能保证 ReMe 必经。

**实现状态更正（2026-12-01）：** 下文的“ReMe 优化器”是本仓库的 `ReMeContextOptimizer` 名称。该类调用本地 `select_reme_plus`，并不调用 ReMe SDK、服务或 `compact_context`。当前默认 `run_qa` 已调用真实 ReMe `CompactContextStep` 并保护 PACE 当前证据；旧同步实现改名为 `run_qa_local_experiment`，旧 `create_answer_workflow` 会拒绝调用，本地实验应显式使用 `create_local_experiment_workflow`。仓库内存在 ReMe 源码快照，其 `compact_context` 处理可恢复的工具结果预览，压缩决策可能需要模型调用；不能直接将它当作证据重排器使用。旧的运行时接入记录验证的是独立实验链路，而非当前默认入口。

**后续更新（2026-12-01）：** 下文保留发现问题时的快照。此后 `AnswerWorkflow` 已要求显式注入优化器，并将优化结果同时用于渲染和核验；默认生产入口改为真实 ReMe 的异步 `run_qa`。旧 `create_answer_workflow` 不再装配本地优化器，调用会提示迁移；本地实验使用 `create_local_experiment_workflow`。接口、引用编号及 Coverage 修复已由本地离线回归验证，记录见[验证报告](pace-reme-coverage-fix-validation.json)。

## 历史快照（改动前）

用户要求问答系统必经 ReMe 上下文窗口优化。静态检查发现两个不同的入口：

- 旧版 `reme_pace_adapter.qa.run_qa` 在生成前直接调用本地 `ReMeContextOptimizer().optimize_response`；当前默认入口已切换为真实 ReMe 异步流程，旧行为保留在 `run_qa_local_experiment`。
- `prenatal_rag.application.AnswerWorkflow` 接受任意 `render_prompt`，直接对 PACE 搜索结果调用该函数、生成并核验；它本身不能保证 ReMe 被调用，也无法保证提示与 verify 使用的证据集合一致。该类从 `prenatal_rag.application` 公开导出。仓库现有调用搜索只找到其测试中的构造方式，不能据此证明外部消费者不存在。

因此，当前默认 `run_qa` 必经真实 ReMe；通用 `AnswerWorkflow` 仍是可注入任意优化器的底层接口，不能单独代表真实 ReMe 生产入口。旧同步调用方须迁移到 `run_qa_local_experiment`（本地实验）或默认异步 `run_qa`（生产）。PACE 知识库层继续不反向依赖适配层。

此次仅做静态检查，未运行测试或模型请求；并未改变入口行为。
