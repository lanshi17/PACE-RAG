# PACE RRF 迭代记录

## 已落地

生产检索固定执行 BM25 与向量检索，并使用倒数排序融合（RRF，`k=60`）。缺少任一必需资源时 fail-closed，不返回单通道结果；图检索只能在基础 RRF 完成后作为附加信号。

关键实现：

- `prenatal_rag/retrieval/pipeline.py`：`bm25_vector_rrf`，固定 `RANKING_K = 60`。
- `prenatal_rag/service/search.py`：必需资源门禁、基础 RRF、可选图信号。
- `SearchRequest.candidate_limit` 默认收敛到每通道 top-8；需要召回优先时仍可显式传入更大值。
- 离线候选：top-8 与 top-32 RRF 上下文构建及深度扫描。

## 离线证据

冻结 50 题上，RRF top-8 的宏观命题词法重叠为 `0.8866`，177/180 条命题达到 0.4 阈值；top-32 的金标来源召回为 `0.99`。这些指标是来源/词法代理，不等价于语义答案质量，也不替代 Judge。

RRF 常数扫描 `[1,5,10,20,40,60,100,200]` 在深度 8 上产生相同排序；生产契约继续固定 `k=60`，避免在正式实验中引入选择性调参。
基于同一深度扫描，服务默认候选深度采用 top-8：这只改变候选池大小，不改变双通道要求、RRF 公式或图信号的附加性质。

## 正式评测状态

- 100/100 个 gpt-4.1-mini 生成请求完成，全部 HTTP 200。
- 已保存 14 个有效 GPT-5 Judge 评分，可复用于后续 continuation。
- GPT-5 中转站多次返回 HTTP 429（包括 600、1200、1800 秒等待后的请求及独立探针）。
- GPT-5.1 替代 Judge 仅作诊断，明确不混入 GPT-5 正式门禁。
- recovery9 在 1800 秒间隔下完成零请求预检，但路由探针仍返回 HTTP 429；该批次未启动正式评测。
- 针对 GPT-5.1 诊断中 7 个高风险窄题的共同失败，新增未评测的 `pace-v31-risk-boundary-routing` 候选：它保持 v28 独立冻结，并强化切面归属、间接颅内征象、胎盘随访触发条件和 minimum stored set 边界。v31 全 50 题预检通过，206 个潜在请求、外部请求为 0。
- claim guard 现在兼容 `[E1,E2]` 与 `【E1】` 引用格式，并忽略答案框架标题；历史答案审计已重新生成，但该审计仍是诊断信号，尚未直接改变发布门禁。
- v31 低速探针在 1800 秒间隔后仍返回 HTTP 429；formal route watcher 已改为最低 1800 秒、指数退避并持久化下一次等待时间，避免连续撞击饱和中转站。
- v179 再次按 1800 秒低速间隔探测，仍返回 `upstream load saturated`；v31 正式配对没有启动，继续保留 `not_claimed`。
- ReMe→PACE 适配层现在把 gold-blind `plan_search_facets` 检索分面传入 `SearchRequest.queries`；PACE 对每个分面执行 BM25+向量 RRF，再做 query-level RRF，答案 obligation 仍由 ReMe+ 管理。
- 服务级 trace 回归已确认该分面路径不是元数据旁路：两个分面产生两个 `query_recall` 阶段，并由最终 `query_rrf` 合并。
- HTTP 端到端失败路径也已覆盖：数字不匹配时 `claim_binding` 完整返回，ReMe gate 给出 `claim_binding:numeric_or_boundary_support_gap`，发布被拒绝。
- 兼容性边界也已 fail-closed：旧 HTTP 服务若返回 `publishable=true` 但缺少 `claim_binding`，ReMe gate 会拒绝发布并返回 `claim_binding:missing_from_response`。
- PACE `verify` 现在把无模型 claim binding 接入发布门禁：支持复合/全角引用，数字和边界必须能在所引证据中定位；失败会返回结构化 `claim_binding` 并 fail-closed，语义蕴含仍明确标为 `unverified`。
- 当前 promotion 保持 `not_claimed`；未取得完整 answer Judge 与 L4 safety 配对结果前，不宣称超过 ReMe。

## 验证

最近一次目标套件：90 项通过；ruff 通过；pyright 0 errors/0 warnings；`git diff --check` 通过。

正式恢复批次 recovery8 已通过 post-change preflight，外部请求数仍为 0；等待进程可能被运行环境回收，因此恢复需在持久会话或外部调度器中执行。
