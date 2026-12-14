# 前沿 RAG 框架初筛与 PACE 实验映射

检索日期：2026-11-29（Asia/Shanghai）。本轮以 arXiv 原始论文页面和论文自述代码仓库为主；尚未把任何论文结果当作 PACE 的实验证据。

## 筛选标准

纳入：有明确 RAG 机制、公开论文页面、能映射到 PACE 的检索/证据/上下文模块，并能设计零网络或受控模型实验。排除：仅讨论基础模型训练、与检索增强无关、或无法隔离变量的泛化系统宣传。

## 原始论文与机制

| 框架/论文 | 核心机制 | 对 PACE 的可复用部分 | 风险与实验边界 |
|---|---|---|---|
| **CRAG**，Gu et al., 2024，arXiv:2401.15884，https://arxiv.org/abs/2401.15884 | 检索质量评估；按置信度触发纠正动作；对检索结果分解、过滤和重组 | 在 `service/search.py` 的证据选择前加入 gold-blind retrieval-quality gate；低质量时扩大候选/触发定向 facet 查询；保留 PACE 的 BM25+向量 RRF | 不能用 gold 触发；外部 web search 会破坏封闭语料实验，首轮只做本地纠正 |
| **RAPTOR**，Sarthi et al., 2024，arXiv:2401.18059，https://arxiv.org/abs/2401.18059 | 递归聚类、摘要、嵌入，构造多层树；查询时跨抽象层检索 | 为长指南增加离线层级摘要投影，和原始 anchor 通过 lineage 绑定；比较 leaf-only 与 leaf+summary | 摘要可能引入事实漂移；摘要不能承担未经原文核验的直接支持，必须回指 leaf |
| **HippoRAG**，Gutierrez et al., NeurIPS 2024，arXiv:2405.14831，https://arxiv.org/abs/2405.14831 | LLM/知识图谱/Personalized PageRank 的长期记忆检索；论文报告单步检索相对迭代检索更快 | 把图扩展限制为候选召回信号，和 PACE RRF/锚点桥接结合；评估 multi-hop source recall | 图边错误会扩散；不能替代 BM25+vector 必选通道 |
| **LightRAG**，Guo et al., 2024/2025，arXiv:2410.05779，https://arxiv.org/abs/2410.05779 | 低层实体/高层摘要双层图检索，支持增量更新 | 当前已有可选 graph channel；实验应拆分 graph-only、BM25+vector、base+graph，避免把图当真值 | 原论文任务与产前证据问答不同；只比较受控检索代理，不直接移植分数 |
| **KAG**，Liang et al., 2024，arXiv:2409.13731，https://arxiv.org/abs/2409.13731 | LLM 友好表示、KG/原文互索引、逻辑形式引导混合推理、语义对齐；强调数值/时间/规则 | 强化 PACE 的条件、数值边界、版本和比较契约；设计“数值/时间/适用性”定向查询与核验实验 | 逻辑推理模块需单独验证；不得把推理结论伪装为原文证据 |
| **GraphRAG**，Edge et al., 2024/2025，arXiv:2404.16130，https://arxiv.org/abs/2404.16130 | 实体图 + 社区摘要；适合全局主题/聚合问题 | 仅对全局综述类问题增加 community-summary arm；不用于阈值/单条指南条款 | 全局摘要不适合直接临床建议；必须和局部证据路径分开 |
| **Self-RAG**，Asai et al., 2023，arXiv:2310.11511，https://arxiv.org/abs/2310.11511 | 自适应检索、生成与反思 token；按需决定是否检索并检查引用 | 研究“检索质量门 + 生成后 claim guard”的组合；PACE 先保留确定性核验，不直接训练 reflection token | 需要模型训练或特定模型支持；本轮只做流程类 ablation |
| **Agentic RAG survey**，Ehtesham et al., 2025/2026，arXiv:2501.09136，https://arxiv.org/abs/2501.09136 | 规划、反思、工具使用、多代理协作与迭代检索的分类综述 | 将 agentic 机制限定为查询规划/缺口驱动的二次检索；保留单一可审计 orchestrator | 增加延迟、成本和不可重复性；必须先在离线缓存上验证，再做低速外部调用 |
| **RAG best practices**，Wang et al., 2024，arXiv:2407.01219，https://arxiv.org/abs/2407.01219 | 系统化比较检索、重排、生成等组合，并关注效率 | 支持 PACE 的分层消融：检索、选择、上下文、生成、核验分开测 | 结论依赖数据集和模型；不能替代 PACE 金标结果 |

## 对 PACE 的结论

1. **不替换 PACE 的真值层和固定 BM25+向量 RRF。** 论文机制作为候选模块接入，所有实验保持锚点、版本、适用性和引用契约。
2. 第一优先级是 **CRAG-style retrieval-quality gate + KAG-style numeric/temporal/condition obligations**：它们直接针对当前金标缺口，且可以先做离线、零网络实验。
3. 第二优先级是 **RAPTOR hierarchical projection**：仅做长文档候选召回，任何摘要必须回指原始 anchor。
4. 图方法（LightRAG/HippoRAG/GraphRAG）分三种问题类型评估，不能混用全局摘要和局部临床条款。
5. Agentic RAG 先实现确定性“缺口驱动二次 facet 检索”，不直接启动多代理或自由循环。

## 实验候选矩阵

| ID | 候选 | 变量 | 现有指标 | 晋级条件 |
|---|---|---|---|---|
| E1 | retrieval-quality gate | gate + 定向 facet 扩展 vs 当前 RRF | source recall、claim overlap、coverage、候选数 | 不降低 source recall；proxy overlap 提升且 paired CI 不跨零，或明确只改善指定缺口题 |
| E2 | hierarchical projection | leaf-only vs leaf+lineage summary | source recall、claim overlap、数字核验风险 | 不能增加未回指摘要；风险指标不恶化 |
| E3 | numeric/temporal obligation routing | 普通 facet vs 数值/孕周/条件 facet | 数值边界审计、coverage、claim guard | 数值缺失率下降，且无新 unsupported numeric claim |
| E4 | graph additive signal | base RRF vs base+graph | source recall、precision、coverage、延迟 | 图只增益不替代必选通道；若整体下降则不晋级 |
| E5 | deterministic agentic loop | 一次检索 vs 缺口驱动一次二次检索 | query count、coverage、source recall、延迟 | 最多一次追加检索；所有 trace 可复现 |

## 本轮证据边界

论文摘要和官方 arXiv 页面用于机制筛选，不用于证明 PACE 超过任何框架。PACE 结果仍需在冻结题目、冻结语料、gold-isolation 和独立评分门下产生。

## 独立检索核验补充（2026-11-29）

本文件的初筛结论已用原始页面做了第二次核验；完整查询、端点、医学候选、可复现实验矩阵和来源索引见 [rag-literature-review.md](./rag-literature-review.md)。新增核验重点如下：

- arXiv `/abs` 元数据确认 CRAG（2401.15884）、RAPTOR（2401.18059）、Adaptive-RAG（2403.14403）、GraphRAG（2404.16130）、HippoRAG（2405.14831）、RAGChecker（2408.08067）、KAG（2409.13731）、LightRAG（2410.05779）、Sufficient Context（2411.06037）、Search-o1（2501.05366）、PICOs-RAG（2510.23998）、AdaGReS（2512.25052）、ScalDPP（2604.03240）、EvoTrustRAG（2608.07933）和 TimelyRAG（2609.11572）的标题、作者、日期与摘要。
- Europe PMC 查询 `"retrieval-augmented generation" FIRST_PDATE:[2024-01-01 TO 2026-12-31]` 返回 4,548 条；在上限 1,000 条中核验到 RAGCare-QA（DOI 10.1101/2025.08.15.25333718）、MEGA-RAG（DOI 10.3389/fpubh.2025.1635381）、MMRAG（DOI 10.1093/jamia/ocaf128）和 CiteSure（DOI 10.1093/jamia/ocag122）。该结果是候选定位，不是穷尽检索。
- ACL Anthology 页面核验 ReClaim / *Ground Every Sentence* 的 DOI 10.18653/v1/2025.findings-naacl.55；Nature 页面核验 SourceCheckup（10.1038/s41467-025-58551-6）和 TrialGPT（10.1038/s41467-024-53081-z）。
- 可复现性分级：有论文明确仓库链接（GraphRAG、RAGChecker、KAG、LightRAG、TimelyRAG、LLMLingua）为 A；有稳定原始论文但代码未核验（CRAG、RAPTOR、Adaptive-RAG、HippoRAG、Search-o1、PICOs-RAG、AdaGReS、ScalDPP、EvoTrustRAG）为 B；只有 DOI/订阅全文或需数据授权（CiteSure 等）为 C。等级只表示复现实验准备度，不表示方法质量。

### 核验边界

arXiv 与预印本的摘要可支持“机制存在”的判断，不能支持 PACE 的效果承诺；医学应用的外部有效性、临床安全性和同行评审状态需单独验证。Europe PMC 与 Crossref 的宽查询会混入非目标记录，已在主报告中记录命中数和截断上限。未修改任何代码。
