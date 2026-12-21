# 2024–2026 前沿 RAG 框架系统检索（医学/证据型问答导向）

检索日期：2026-11-29（Asia/Shanghai）。本报告是面向 PACE-RAG 的快速系统性证据图谱；论文的实验结果不被当作 PACE 的结果。优先采用原始论文页面、出版商/会议元数据和作者或项目官方仓库，未把二手博客作为机制证据。

## 研究问题与筛选标准

研究问题：2024–2026 年有哪些可复现的 RAG 系统、检索/重排、GraphRAG、agentic/iterative RAG 和上下文压缩方法，适合医学或证据型问答？哪些模块可以在冻结语料、冻结问题和可审计引用约束下做单变量实验？

**纳入**

- 2024-01-01 至 2026-11-29 首次公开的原始论文、开放出版物或官方项目文档；arXiv 预印本保留其版本状态。
- 明确改变检索、候选选择/重排、图检索、迭代检索、上下文压缩、证据核验或医学问答流程之一。
- 有公开论文全文/摘要和稳定标识符（arXiv、DOI、PMID/Europe PMC），并且至少能给出数据、代码或可执行的复现实验设计。

**排除**

- 只有通用 LLM 训练而无检索增强机制；仅做产品宣传；无法隔离检索变量的端到端演示。
- 仅有搜索摘要、没有稳定标识符或无法追溯到原始来源的二手总结。
- 2023 年及更早方法作为背景（例如 Self-RAG、ALCE、LongLLMLingua）不列入主清单；必要时作为基线提示。

筛选采用“标题/摘要 → 原始页面核验 → PACE 可复现实验映射”三步。单人筛选，未进行双评审；因此这是可审计的快速综述而非 PRISMA 完整系统综述。

## 可重复检索记录

| 数据源 | 查询或端点（已去除密钥） | 访问与返回情况 |
|---|---|---|
| arXiv HTML 搜索 | `https://arxiv.org/search/?query=agentic%20RAG&searchtype=all&abstracts=show&order=-announced_date_first&size=50`；同样检索 `RAG reranking`、`iterative RAG`、`medical RAG` | 2026-11-29；读取每个查询的首 50 条结果，再对候选 arXiv ID 访问 `/abs/{id}` 核验标题、作者、日期、摘要。|
| arXiv 原始页面 | 直接核验：2401.15884、2401.18059、2403.14403、2404.16130、2405.14831、2408.08067、2409.13731、2410.05779、2411.06037、2403.12968、2501.05366、2501.09136、2510.23998、2512.25052、2604.03240、2608.07933、2609.11572 | 2026-11-29；每篇均取得 `citation_title/author/date/abstract` 元数据；以 arXiv ID 作为稳定标识。|
| Europe PMC | `https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=%22retrieval-augmented%20generation%22%20FIRST_PDATE:[2024-01-01%20TO%202026-12-31]&format=json&pageSize=1000&resultType=core` | hitCount=4,548；按 1,000 条上限读取，未声称穷尽。用于定位医学论文/预印本（如 RAGCare-QA、MEGA-RAG、MMRAG、CiteSure）。|
| Crossref | `https://api.crossref.org/works?query=Retrieval-Augmented%20Generation&filter=from-pub-date:2024-01-01,until-pub-date:2026-12-31&rows=20` | total-results=248,310；查询过宽且含书章/非 RAG 记录，仅用于 DOI 元数据交叉检查，不用于计数结论。|
| ACL Anthology | `https://aclanthology.org/2025.findings-naacl.55/` | 2026-11-29；核验 ReClaim 标题、作者、页码、DOI。|
| Nature Communications | `https://doi.org/10.1038/s41467-025-58551-6`、`https://doi.org/10.1038/s41467-024-53081-z` | 2026-11-29；核验 SourceCheckup 与 TrialGPT 的 DOI、期刊和出版信息。|

arXiv 查询受到服务速率限制时，以 `/abs` 页面和官方摘要为准；没有把超出首页的记录推断为“未发表”。

## 方法谱系与独立核验

### 系统框架、检索与重排

| 方法（年份） | 稳定来源 | 核心机制（由原始摘要/全文核验） | 可复现实验候选与医学适配 | 复现风险 |
|---|---|---|---|---|
| **CRAG**（2024） | Yan, Gu, Zhu & Ling. *Corrective Retrieval Augmented Generation*. arXiv:2401.15884. [arXiv](https://arxiv.org/abs/2401.15884) | 轻量检索评估器输出置信度；按质量触发纠正动作，可扩展 web 检索；对文档做 decompose–recompose 过滤。 | 在 PACE 的 BM25+向量 RRF 后增加 gold-blind quality gate；低质量时只允许一次定向 facet 扩展。指标：source recall、claim overlap、延迟。 | 外部 web 搜索会破坏封闭语料；先做本地候选扩展，不能用 gold 触发。 |
| **Adaptive-RAG**（2024） | Jeong et al. *Adaptive-RAG: Learning to Adapt Retrieval-Augmented Large Language Models through Question Complexity*. arXiv:2403.14403. [arXiv](https://arxiv.org/abs/2403.14403) | 小型分类器按问题复杂度选择无检索、单步检索或多步检索策略。 | 对 PACE 问题做离线复杂度分层；比较固定一次检索与分类器路由的召回/成本。医学问题可用“单事实/多条件/多跳”标签。 | 分类器标签可能依赖模型或数据集；需冻结分类器和路由规则。 |
| **RankRAG**（2024） | Yu et al. *RankRAG: Unifying Context Ranking with Retrieval-Augmented Generation in LLMs*. arXiv:2407.02485. [arXiv](https://arxiv.org/abs/2407.02485) | 同一个指令微调 LLM 同时承担上下文排序和答案生成；少量 ranking 数据混入训练。 | 若允许训练，可用公开模型在医学候选集上做 reranker 对照；否则只实现 pointwise/cross-encoder 代理。 | 需要微调数据和较大算力，难以在 PACE 零训练设置中公平复现。 |
| **KAG**（2024） | Liang et al. *KAG: Boosting LLMs in Professional Domains via Knowledge Augmented Generation*. arXiv:2409.13731. [arXiv](https://arxiv.org/abs/2409.13731)；[OpenSPG/KAG](https://github.com/OpenSPG/KAG) | LLM 友好知识表示、KG 与原文互索引、逻辑形式引导混合推理、语义对齐；显式处理数值/时间/规则。 | 将其“条件/数值/版本义务”转成 PACE facet 查询与核验字段；比较普通检索与 obligation-aware 检索。 | 逻辑推理层可能把推理结论误当原文证据；必须保留 anchor/span 回指。 |
| **RAGChecker**（2024） | Ru et al. *RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation*. arXiv:2408.08067；[Amazon Science/RAGChecker](https://github.com/amazon-science/RAGChecker) | 对检索和生成分别提供细粒度诊断指标；报告与人工判断相关性。 | 作为 PACE 评测层：把 claim-level entailment、retrieval precision/recall、context utilization 与已有 source recall 并列。 | 自动指标可能受 judge 模型偏差影响；需保留人工小样本审计。 |
| **ReClaim**（2025） | Xia et al. *Ground Every Sentence: Improving Retrieval-Augmented LLMs with Interleaved Reference-Claim Generation*. Findings of NAACL 2025, DOI: [10.18653/v1/2025.findings-naacl.55](https://doi.org/10.18653/v1/2025.findings-naacl.55)；[ACL Anthology](https://aclanthology.org/2025.findings-naacl.55/) | 交替生成 reference 与 claim，提供句子级引用；原文摘要报告引用准确率 90%。 | 在 PACE 生成层比较段落级与句子级引用；测 citation precision、claim support 和长答案可核验率。 | 需要固定引用插入策略与 judge；不能把摘要报告的 90% 直接迁移到医学语料。 |
| **AdaGReS**（2025） | Peng et al. *AdaGReS: Adaptive Greedy Context Selection via Redundancy-Aware Scoring for Token-Budgeted RAG*. arXiv:2512.25052. [arXiv](https://arxiv.org/abs/2512.25052) | 在 token budget 下联合相关性和候选间冗余；闭式校准 relevance–redundancy 参数；贪心近似子模目标。 | 在固定 top-k 候选上做 set-level 选择；对高重复医学文献测 token、source recall、coverage 和答案质量。 | 2025-12-31 的预印本；代码/数据需单独核验，不能把理论近似保证当医学效果。 |
| **ScalDPP**（2026） | Sun et al. *Scaling DPPs for RAG: Density Meets Diversity*. arXiv:2604.03240. [arXiv](https://arxiv.org/abs/2604.03240) | 以轻量 P-Adapter 将 DPP 用于候选集合建模；Diverse Margin Loss 鼓励互补证据链而非重复 chunk。 | 对 PACE 候选集比较 top-k、MMR、DPP；指标增加 evidence-chain coverage 与 token/延迟。 | 2026 预印本，需检查训练代码和显存；DPP 选择不能替代引用约束。 |

### GraphRAG 与结构化检索

| 方法（年份） | 稳定来源 | 核心机制 | 可复现实验候选与边界 |
|---|---|---|---|
| **RAPTOR**（2024） | Sarthi et al. *Recursive Abstractive Processing for Tree-Organized Retrieval*. arXiv:2401.18059. [arXiv](https://arxiv.org/abs/2401.18059) | 递归嵌入、聚类、摘要，形成多层树；查询可跨抽象层检索。 | 长指南 leaf-only vs leaf+lineage summary；摘要只作召回信号，最终回答回指 leaf anchor。 |
| **GraphRAG**（2024） | Edge et al. *From Local to Global: A Graph RAG Approach to Query-Focused Summarization*. arXiv:2404.16130. [arXiv](https://arxiv.org/abs/2404.16130)；[Microsoft GraphRAG](https://github.com/microsoft/graphrag) | 从文档抽取实体图，预生成社区摘要；global search 面向全局主题/聚合问题，local search 面向实体邻域。 | 仅给全局综述问题增加 community-summary arm；对阈值/单条指南条款仍用局部证据。 | 社区摘要适合全局 QFS，不应直接作为临床建议的唯一证据；索引成本高。 |
| **HippoRAG**（2024） | Gutiérrez et al. *HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models*. arXiv:2405.14831. [arXiv](https://arxiv.org/abs/2405.14831) | LLM + 知识图谱 + Personalized PageRank，将长期记忆中的实体关系用于多跳检索。 | 图扩展只作为候选召回信号，与 PACE RRF 叠加；测 multi-hop source recall、图边错误传播率。 | 图抽取错误会扩散；不应替换 BM25/向量必选通道。 |
| **LightRAG**（2024） | Guo et al. *LightRAG: Simple and Fast Retrieval-Augmented Generation*. arXiv:2410.05779. [arXiv](https://arxiv.org/abs/2410.05779)；[HKUDS/LightRAG](https://github.com/HKUDS/LightRAG) | 低层实体/高层摘要双层图检索，图与向量联合，支持增量更新。 | graph-only、base RRF、base+graph 三臂；只比较受控召回/证据指标。 | 原论文任务不等于产前医学证据问答；增量索引需冻结版本后再测。 |
| **EvoTrustRAG**（2026） | Nie et al. *EvoTrustRAG: Evolution-Aware Conflict Attribution and Evidence Handling for Reliable RAG*. arXiv:2608.07933. [arXiv](https://arxiv.org/abs/2608.07933) | 将 span-grounded 事实建成冲突证据图；以时间关系、支持结构区分知识演化、干预式污染与未解决冲突；训练自由。 | 在版本化指南/药品说明书上测冲突归因、过期证据隔离、攻击下 citation precision。 | 预印本且无已核验代码链接；需要构造带时间与冲突标注的测试集。 |
| **TimelyRAG**（2026） | Nam et al. *TimelyRAG: Semantic-Temporal Hybrid Retrieval for Time-Critical QA in Overlapping-Evolving Documents*. arXiv:2609.11572. [arXiv](https://arxiv.org/abs/2609.11572)；[KAIST-DMLab/TimelyRAG](https://github.com/kaist-dmlab/TimelyRAG) | 在排名中加入时间距离，处理修订重叠而非独立快照；配套 TimelyQABench。 | 对版本化医学指南/监管文件比较语义检索与 semantic+temporal rerank；测 nDCG@10、最新适用条款命中和过期引用率。 | 需确认医学语料是否满足“重叠演化”假设；时间优先不能覆盖题目指定的历史时点。 |

### Agentic / iterative RAG 与上下文压缩

| 方法（年份） | 稳定来源 | 核心机制 | 可复现实验候选与边界 |
|---|---|---|---|
| **Agentic RAG survey**（2025） | Singh et al. *Agentic Retrieval-Augmented Generation: A Survey on Agentic RAG*. arXiv:2501.09136. [arXiv](https://arxiv.org/abs/2501.09136) | 按 planning、reflection、tool use、多代理协作对 agentic RAG 分类。 | 只采纳可审计的查询规划/缺口驱动二次检索；不以综述中的宣传性案例作为效果证据。 |
| **Search-o1**（2025） | Li et al. *Search-o1: Agentic Search-Enhanced Large Reasoning Models*. arXiv:2501.05366. [arXiv](https://arxiv.org/abs/2501.05366) | 推理过程中按不确定知识点触发 agentic search；Reason-in-Documents 模块先压缩/分析检索文档再注入推理链。 | 一次追加检索上限；记录 query、候选、压缩片段和停止原因，比较一次检索 vs 缺口驱动检索。 | 依赖长链推理模型；自由循环不可重复，须固定预算、随机种子和缓存。 |
| **LLMLingua-2**（2024） | Pan et al. *LLMLingua-2: Data Distillation for Efficient and Faithful Task-Agnostic Prompt Compression*. arXiv:2403.12968. [arXiv](https://arxiv.org/abs/2403.12968)；[Microsoft/LLMLingua](https://github.com/microsoft/LLMLingua) | 用数据蒸馏训练双向 Transformer 的 token 分类器，做任务无关抽取式压缩；目标是较低延迟和可控保真。 | 对 RAG 候选上下文施压缩率 0.5/0.7/0.9；测 claim preservation、数字/否定词保留、token 和延迟。 | 压缩器可能删除限定条件；医学任务必须做 span-level 数字/条件审计。 |
| **Sufficient Context**（2024） | Joren et al. *Sufficient Context: A New Lens on Retrieval Augmented Generation Systems*. arXiv:2411.06037. [arXiv](https://arxiv.org/abs/2411.06037) | 定义并分类“上下文是否足以回答”实例；分析模型在 context sufficient/insufficient 下的错误与拒答，提出 selective generation。 | 在 PACE 增加 answerability gate：证据不足时 abstain/追加检索；测 selective accuracy、coverage、拒答校准。 | 充足性判定器本身需要标注/评审；不能把模型自评直接当金标准。 |

## 医学与证据型问答优先候选

| 资源 | 标识符与来源 | 机制/数据 | PACE 可复现实验价值 |
|---|---|---|---|
| **PICOs-RAG**（2025） | Sun et al. *PICOs-RAG: PICO-supported Query Rewriting for RAG in Evidence-Based Medicine*. arXiv:2510.23998. [arXiv](https://arxiv.org/abs/2510.23998) | 将临床问题规范化为 PICO（population, intervention, comparison, outcome）字段后重写检索查询；摘要报告相对基线最高约 8.8% 改善。 | 在题目前置 PICO 抽取/重写与原查询做 paired ablation；记录字段缺失、检索召回和证据覆盖。预印本未核验公开代码，需自实现。 |
| **MEGA-RAG**（2025） | Xu, Yan, Dai & Wu. *MEGA-RAG: ... multi-evidence guided answer refinement*. DOI: [10.3389/fpubh.2025.1635381](https://doi.org/10.3389/fpubh.2025.1635381)；Europe PMC OA: [PMC12540348](https://europepmc.org/articles/PMC12540348) | FAISS dense + BM25 + biomedical KG 多源检索；cross-encoder reranker；discrepancy-aware answer refinement。 | 在医学证据语料复现实验：dense-only、BM25-only、hybrid、hybrid+rerank、hybrid+refinement；测 hallucination、citation precision/recall、F1。 |
| **MMRAG**（2025） | Zhan et al. *MMRAG: multi-mode retrieval-augmented generation ... biomedical in-context learning*. DOI: [10.1093/jamia/ocaf128](https://doi.org/10.1093/jamia/ocaf128)；Europe PMC OA: [PMC12451925](https://europepmc.org/articles/PMC12451925) | Random/Top/Diversity/Class 四种示例检索模式；在 BC2GM、DDI、GIT、HealthAdvice 上用 Contriever、MedCPT、BGE-Large 比较。 | 可作为“相关性 vs 多样性 vs 类别覆盖”的可控检索选择基线；不直接等同于临床建议生成。 |
| **RAGCare-QA**（2025） | Dobreva et al. *RAGCare-QA: A Benchmark Dataset for Evaluating RAG Pipelines in Theoretical Medical Knowledge*. DOI: [10.1101/2025.08.15.25333718](https://doi.org/10.1101/2025.08.15.25333718) | 420 道单选题，覆盖心脏、内分泌、胃肠、全科、肿瘤、神经六专科；标注 Basic RAG 315、Multi-vector 82、Graph-enhanced 23。 | 适合作为冻结的医学检索回归集；按题目建议复杂度做路由实验，并单独报告 source recall 与 answer accuracy。 |
| **SourceCheckup**（2025） | Wu et al. *An automated framework for assessing how well LLMs cite relevant medical references*. **Nature Communications**. DOI: [10.1038/s41467-025-58551-6](https://doi.org/10.1038/s41467-025-58551-6) | 自动评估医学回答引用是否相关/支持（citation relevance/entailment 导向）。 | 用作 citation-level 评价层，与 PACE claim guard 交叉核验；不把自动评分替代人工临床审查。 |
| **TrialGPT**（2024） | Jin et al. *Matching patients to clinical trials with large language models*. **Nature Communications**. DOI: [10.1038/s41467-024-53081-z](https://doi.org/10.1038/s41467-024-53081-z) | 临床试验匹配流程，将患者特征与试验纳排标准对齐；属于证据检索/结构化筛选的邻近任务。 | 可借鉴 eligibility facet、逐条纳排证据和拒绝理由模板；不应把 trial matching 分数直接视为医学 QA 结果。 |
| **CiteSure**（2026） | *CiteSure: retrieval-augmented large language models for faithful biomedical citation recommendation*. DOI: [10.1093/jamia/ocag122](https://doi.org/10.1093/jamia/ocag122)；Europe PMC 记录 PMID 42551844 | 句子级生物医学引用推荐，目标是减少虚构/不相关引用。 | 作为 citation recommendation / evidence linking 候选；出版物页面显示需订阅，复现前先确认全文和数据可得性。 |

## 面向 PACE 的最小可复现实验矩阵

| ID | 实验 | 对照与变量 | 主要指标 | 晋级条件 |
|---|---|---|---|---|
| E1 | Retrieval-quality gate（CRAG） | 当前 BM25+向量 RRF vs gate + 一次 facet 扩展 | source recall、claim overlap、coverage、query 数、延迟 | 不降低 source recall；若只改善指定缺口题，按题型分层报告。 |
| E2 | Query complexity routing（Adaptive-RAG/PICOs） | 原查询 vs 复杂度路由 vs PICO 重写 | recall@k、证据覆盖、token/延迟、字段缺失 | 路由规则固定且 trace 可重放；不得用答案 gold 触发。 |
| E3 | Rerank / set selection（RankRAG、AdaGReS、ScalDPP、MEGA-RAG） | top-k、cross-encoder、MMR/DPP/冗余感知选择 | nDCG/Recall、source precision、token、数字/否定保真 | 在固定候选池中比较；不把生成器改变与检索收益混在一起。 |
| E4 | Hierarchy / graph（RAPTOR、GraphRAG、HippoRAG、LightRAG） | leaf-only、leaf+summary、base+graph | multi-hop source recall、社区摘要覆盖、图边错误率、延迟 | 摘要/图路径必须回指原文 anchor；全局题与局部题分层。 |
| E5 | Iterative / agentic（Search-o1、Sufficient Context） | 单次检索 vs 最多一次缺口驱动追加检索 | selective accuracy、abstention、query count、成本、可重放率 | 固定预算、缓存、停止规则；超过一次追加检索需另立实验。 |
| E6 | Medical regression | RAGCare-QA；可加 MEGA-RAG/MRRAG 数据 | accuracy、citation precision/recall、hallucination、专科/复杂度分层 | 先完成冻结题目和证据库，再比较框架；不跨数据集宣称 SOTA。 |

建议优先级：E1（质量门）→ E2（PICO/复杂度路由）→ E3（重排与集合选择）→ E4（图/层级召回）→ E5（一次追加检索）。先在离线缓存和小规模医学回归集上验证，再考虑外部搜索或多代理。

## 证据边界与风险

- arXiv 论文是预印本；除明确列出期刊/会议 DOI 的条目外，不宣称同行评审状态。
- Europe PMC 结果 4,548 条但只读取 1,000 条，且检索式很宽；医学候选列表不是穷尽清单。
- “有官方仓库”只在论文页面明确给出或项目组织明显匹配时列出；未找到可验证代码的条目标为“需自实现”，不虚构复现结果。
- 医学方法的准确率/幻觉率高度依赖语料、模型、提示和评审者；本报告只转录原始摘要中的设计/指标，不将其迁移为 PACE 预期收益。
- 所有 PACE 实验应保留原文 span、文档版本、检索 trace、模型/提示版本和人工抽查记录；证据不足时允许 abstain。

## 原始来源索引

- [CRAG arXiv:2401.15884](https://arxiv.org/abs/2401.15884)
- [RAPTOR arXiv:2401.18059](https://arxiv.org/abs/2401.18059)
- [Adaptive-RAG arXiv:2403.14403](https://arxiv.org/abs/2403.14403)
- [GraphRAG arXiv:2404.16130](https://arxiv.org/abs/2404.16130) · [Microsoft repository](https://github.com/microsoft/graphrag)
- [HippoRAG arXiv:2405.14831](https://arxiv.org/abs/2405.14831)
- [RAGChecker arXiv:2408.08067](https://arxiv.org/abs/2408.08067) · [Amazon repository](https://github.com/amazon-science/RAGChecker)
- [ReClaim / Ground Every Sentence, ACL Findings 2025](https://aclanthology.org/2025.findings-naacl.55/) · DOI [10.18653/v1/2025.findings-naacl.55](https://doi.org/10.18653/v1/2025.findings-naacl.55)
- [KAG arXiv:2409.13731](https://arxiv.org/abs/2409.13731) · [OpenSPG/KAG](https://github.com/OpenSPG/KAG)
- [LightRAG arXiv:2410.05779](https://arxiv.org/abs/2410.05779) · [HKUDS/LightRAG](https://github.com/HKUDS/LightRAG)
- [Sufficient Context arXiv:2411.06037](https://arxiv.org/abs/2411.06037)
- [LLMLingua-2 arXiv:2403.12968](https://arxiv.org/abs/2403.12968) · [Microsoft/LLMLingua](https://github.com/microsoft/LLMLingua)
- [Search-o1 arXiv:2501.05366](https://arxiv.org/abs/2501.05366)
- [Agentic RAG survey arXiv:2501.09136](https://arxiv.org/abs/2501.09136)
- [PICOs-RAG arXiv:2510.23998](https://arxiv.org/abs/2510.23998)
- [AdaGReS arXiv:2512.25052](https://arxiv.org/abs/2512.25052)
- [ScalDPP arXiv:2604.03240](https://arxiv.org/abs/2604.03240)
- [EvoTrustRAG arXiv:2608.07933](https://arxiv.org/abs/2608.07933)
- [TimelyRAG arXiv:2609.11572](https://arxiv.org/abs/2609.11572) · [KAIST-DMLab repository](https://github.com/kaist-dmlab/TimelyRAG)
- [MEGA-RAG DOI 10.3389/fpubh.2025.1635381](https://doi.org/10.3389/fpubh.2025.1635381) · [Europe PMC OA](https://europepmc.org/articles/PMC12540348)
- [MMRAG DOI 10.1093/jamia/ocaf128](https://doi.org/10.1093/jamia/ocaf128) · [Europe PMC OA](https://europepmc.org/articles/PMC12451925)
- [RAGCare-QA DOI 10.1101/2025.08.15.25333718](https://doi.org/10.1101/2025.08.15.25333718)
- [SourceCheckup DOI 10.1038/s41467-025-58551-6](https://doi.org/10.1038/s41467-025-58551-6)
- [TrialGPT DOI 10.1038/s41467-024-53081-z](https://doi.org/10.1038/s41467-024-53081-z)
- [CiteSure DOI 10.1093/jamia/ocag122](https://doi.org/10.1093/jamia/ocag122)
- [ReClaim / Ground Every Sentence, ACL Findings 2025](https://aclanthology.org/2025.findings-naacl.55/) · DOI 10.18653/v1/2025.findings-naacl.55

## 概念流程图（用于实验拆分）

```mermaid
flowchart LR
  Q[Clinical / evidence query] --> PICO[PICO or complexity routing]
  PICO --> RET[BM25 + dense retrieval]
  RET --> RERANK[Quality gate + rerank / set selection]
  RERANK --> GRAPH{Graph / hierarchy needed?}
  GRAPH -->|local / multi-hop| G[GraphRAG / HippoRAG / LightRAG]
  GRAPH -->|global summary| H[Community or RAPTOR summary]
  GRAPH -->|no| C[Anchor-linked context]
  G --> C
  H --> C
  C --> SUF{Context sufficient?}
  SUF -->|no| LOOP[One bounded re-retrieval or abstain]
  SUF -->|yes| GEN[Answer with claim-level citations]
  LOOP --> GEN
  GEN --> AUD[Source / claim / numeric audit]
```

图中每个框对应 E1–E6 的可替换模块；所有路径最终必须回到原文 anchor 和版本化证据。

## 软件/方法引用

本报告使用了 Scientific Agent Skills 的 literature-review、research 和 paper-lookup 工作流来记录可重复检索与来源核验；按技能要求引用：Kassis, T., Agarwal, V., He, Y., Patel, D., & Brueckner, A. M. (2026). *Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents*. arXiv:2609.00065. https://doi.org/10.48550/arXiv.2609.00065
