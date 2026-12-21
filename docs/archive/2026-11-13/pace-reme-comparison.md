# PACE 与 ReMe：比较范围及本轮证据（2026-11-13）

用户目标是在金标迭代基础上超越 [ReMe](https://docs.agentscope.io/zh/reme/latest/quickstart)。ReMe 官方资料将其定义为文件化 Agent 长期记忆：本地 Markdown、可重建索引、BM25、有限 wikilink 扩展、可选 embedding/RRF，以及会话/资料提炼和长期整合；其 quickstart 的离线闭环是写入、索引、搜索和读取。PACE 当前主要面向带溯源的产科循证问答。两者目标和输入不同，现有 PACE 题集分数不能与 ReMe 公布的 LongMemEval/BEAM 分数直接比较。

要验证超越，需固定 ReMe 版本和配置，以相同语料、问题、可见 gold、生成模型、预算和 Judge 运行双方，逐题留存结果；优先比较命题覆盖、证据引用可回指与支持、安全、延迟和成本。也应单列 ReMe 的文件读写、更新、删除、索引重建与跨会话能力，不能以 PACE 的产科单轮问答成绩替代记忆评测。本工作区尚未运行双方同条件基准，不能宣称超越。

答案级配对评测目前仍受模型固定条件阻塞：`gpt-6-luna` 候选的 provider、route、凭据绑定和官方价格未登记，执行器保持 fail-closed；没有用其他路由代替，也没有发出模型请求。

本轮新增的离线角色规则为 `pace-dev-role-template-20261113-v4`：安全题要求监管角色，
差异诊断题要求观察/研究角色；选择阶段仍只读取问题和题型。

当前 hash-bound 材料和门禁状态汇总在
`docs/2026-11-14/pace-reme-iteration-release.json`；该 release 明确标记为
`retrieval_layer_candidate_answer_layer_unverified`。
该 release 当前 SHA-256 为
`7a65ead934b8854cbf597e29f05dbd1a79a620fdda4dd4c57c056710a341eafc`。
答案级配对门禁已单独固化在
`docs/2026-11-14/pace-reme-answer-pairing-gate.json`；当前因 provider、route 和官方
pricing 未绑定而在生成前拒绝，外部请求数为 0。

工作区已有的 PACE gpt-5 Judge 答案只覆盖 10 道诊断题（两个批次重复同一批答案）。
独立审计得到 answer correctness 0.94、faithfulness 0.96、relevance 0.993、completeness
0.583、Judge 综合分 0.8502；没有对应的 ReMe 生成答案，故不构成答案级比较。审计结果见
`docs/2026-11-14/pace-answer-level-baseline-audit.json`。
同批次的内容 sidecar 只覆盖 P 臂 40 个命题槽位，且 manifest 标记
`source_expert_signoff=false`、`attestation_status=provisional_untrusted_content_review`；
它不能替代 ReMe 配对评测或领域专家签核。该 sidecar 的小样本 P 对 S_mmr 差异中，
S_mmr 在 3 个命题上为 `expressed_supported` 而 P 未达到该 verdict，P 仅在 1 个命题
上为 `expressed_supported` 而 S_mmr 是 wording difference；这只是 40 槽位的内部诊断，
不足以修改默认选择器或证明框架优劣。

## 本轮 PACE 召回候选

R4 的 19 个三臂均为人工“否”的命题仅是非专家开发线索。离线候选探测发现，部分相关词面锚点曾进入 BM25/图融合排序，却因向量行与锚点只是部分重叠而被排除；词面重合不等同于医学证据支持，不能直接充当 gold 召回。

来源坐标迭代进度、跨相邻锚点行处理、v5 全池重建和 50 题离线选择对照见
[`pace-role-rule-iteration.md`](pace-role-rule-iteration.md)。v5 是显式 hash-bound
实验池，尚未替换历史默认缓存；离线结果没有运行生成模型，也未验证 must-have
逐命题支持。当前仍不能据来源 ID 指标宣称超过 ReMe。

## 独立重建结果

独立实验池保存在 `tmp/pace-source-coordinate-v2-20261113/pool.json`（SHA-256 `27d10cc014d90900230d7e14d4605dbbd8814bd50e1aa989fa911f41060c5fc2`）；旧池 SHA-256 仍为 `413cccec31c5bd7bfb611f8a15263eb3ec2000ea9d233659e6bdf081f14f1b83`。实际构建后 v1/v2 分别为 145/165 个向量锚点，新增 20、移除 0；已核实行由 194 增至 214。未解决行包括坐标无法验证 225、映射存在竞争 14、覆盖不足 5，以及其他既有原因。

按冻结候选排序作探索性词面检查，19 个三臂全“否”命题中 1 个的最佳词面覆盖有所增加；50 个有查询向量的开发题中，候选池命中至少一个标注来源均为 46/50。该指标不验证原文语义，也不代表最终选中或生成效果；目前不能声称质量或临床表现改善。

ReMe 基线已在独立临时目录检出 commit `b13034ba2ff7339bb03df4fa4ee130b47a731c6c`，版本 `reme-ai 0.4.2.3`，AgentScope `2.0.11`，并使用独立虚拟环境。默认 Python SDK 可启动；启动后立即写入再执行 `reindex` 时索引仍为 0，说明不能把该次空搜索当作检索成绩。将文件预先写入 workspace 再启动时已观察到 1 个文件被索引；仍需完成可重复搜索、统一语料导入与完整同条件评测。

## 共用语料与相同 token 口径的检索重评分

将冻结的 ReMe top-16 命中与四种 PACE v5c 选集重新打包：两侧问题是同一 50 题，
ReMe 0.4.2.3 使用本地 BM25（embedding 关闭、limit=16）。341 个共同锚点逐项验证了
PACE 池文本 SHA-256 与 ReMe corpus manifest 一致；ReMe 实际命中片段的 800 条正文中，
753 条在规范空白后与锚点全文一致、36 条是全文内的分片、11 条文本转换差异的归一化
相似度仍≥0.98。两侧都使用同一个 `evidence_cost`、`o200k_base` tokenizer 和 8192
token 预算。ReMe 仍保留原生分块，PACE 使用整锚点正文，所以这统一了 token 计量和源文，
没有消除系统分块差异。

| 检索后证据集指标 | ReMe | PACE 默认 | PACE 温和多样性 | PACE 温和+参考页替换 | PACE 无多样性 |
|---|---:|---:|---:|---:|---:|
| 至少命中一个 gold 来源 ID | 45/50 | 47/50 | 47/50 | 47/50 | 47/50 |
| 平均 gold-source recall | 0.87 | 0.89 | 0.89 | 0.89 | 0.87 |
| 平均选中片段数 | 7.02 | 6.68 | 6.64 | 6.64 | 6.60 |
| 平均证据 token | 7909.62 | 7854.42 | 7847.20 | 7550.92 | 7823.88 |
| must-have 词面 overlap ≥0.4 | 160/180 | 158/180 | 158/180 | 159/180 | 166/180 |
| 平均词面 overlap | 0.7322 | 0.6868 | 0.7079 | 0.7163 | 0.7207 |

四种 PACE 设置的来源命中配对均为双方 45、仅 PACE 2、仅 ReMe 0、双方未命中 3；
两个 PACE-only 都是 L4 题。词面代理上 ReMe 平均值最高，无多样性 PACE 的阈值命题数
较高、平均值仍较低。不同代理得分方向不一致，不能把任何一项直接解释成事实支持率。

还有会影响来源指标的语料缺口：341 个锚点不含 `FDA-ultrasound-imaging`，题集
`PU-L4-001/002/003` 都把它列为 gold 来源；`PU-L3-024/027` 所需的
`PMC-3410507` 和 `PubMed-24258515` 也都不在共同语料。两个 PACE-only 结果各自只命中另一个 gold
来源（ISUOG），没有命中 FDA。v8 的覆盖审计显示 50 题中有 5 题至少缺一个 gold 来源；
两侧的来源召回都受共同语料限制。逐题检查还发现 `PU-L4-003` 默认选中的是 2022 指南的一般
扫描段落 `263`，而明确包含 ALARA 与“不得仅为娱乐扫描”的安全正文在同源锚点 `264`；
只有温和/无多样性 profile 选入 264。`PU-L4-001` 默认选中 2023 指南锚点 397，包含
ALARA 和 Doppler bioeffects，但未覆盖 keepsake/娱乐与 3D/4D 安全保证；`PU-L4-003`
默认 source hit 的锚点 263 本身不是安全正文。故这两个 source-ID 命中不足以证明四条
安全必答事实均已获得支持。逐句原文审计见
[`pace-role-rule-iteration.md`](pace-role-rule-iteration.md)。

完整逐题结果、源文指纹、ReMe 结果文本保真校验及实现哈希在
`tmp/pace-reme-common-budget-v5c-20261113-v8.json`，生成脚本为
`benchmark/pace_research/pace_reme_common_budget.py`。这是本轮最接近共同协议的检索层
结果：PACE 的 exact source-ID 命中高 2 题，但用实验性池和选择策略，且没有同模型答案、
独立专家命题 Judge、引用蕴含、安全、延迟/成本或 ReMe 长期记忆操作的配对结果；所以
它还不能证明 PACE 整体超过 ReMe。

v8 在重跑前增加并通过了 pool、dataset、profile 参数及选择器实现哈希预检；五组摘要与
v7 数值一致，说明本次实现改动没有改变冻结证据集的计分结果。该复核使用项目 `.venv`
中的 `tiktoken 0.13.0`，没有调用模型或 provider。v8 结果文件 SHA-256 为
`d37e26e664aeb2f319e746f6744f536c12bc111f55e6109d2e48867eebf959ff`。

## 扩展共同语料后的对照

为解除公共语料的缺源上限，另建隔离的 344 锚点池，加入 FDA-ultrasound-imaging、
PMC-3410507 和 PubMed-24258515。扩展 ReMe workspace 以 BM25-only 配置重新摄取并
索引 344 个 Markdown 文件、397 个 chunk；主语料和主索引未修改。该扩源使用本地下载的
FDA HTML、PMC HTML 全文和 PubMed XML 摘要，原始文件哈希及抽取方式记录在
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/source_manifest.json`。

在扩展 ReMe top-16 的同一片段池上，ReMe 顺序装包与 PACE 分片选择器都使用 8192 token
预算。PACE 的来源角色规则 v4 只依赖题型和来源标识，不读取 gold。

| 扩展共同片段池指标 | ReMe 顺序装包 | PACE 分片选择器 |
|---|---:|---:|
| 至少命中一个 gold 来源 ID | 50/50 | 50/50 |
| 平均 gold-source recall | 0.94 | 0.96 |
| 平均证据 token | 7914.14 | 7744.98 |
| must-have 词面 overlap ≥0.4 | 169/180 | 164/180 |
| 平均词面 overlap | 0.7675 | 0.7393 |

双方逐题来源命中均为 50/50。PACE 来源召回略高，但词面 overlap 仍低于 ReMe；这只是
检索层消融，不是答案质量、安全支持或长期记忆能力结论。完整结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/expanded-fragment-pool-comparison-v1.json`。

以同一扩展 evidence store 做 PACE BM25-only 自有检索，PACE 为 49/50、平均 recall
0.91；相对冻结公共语料 ReMe 的 45/50，配对为双方 44、仅 ReMe 1、仅 PACE 5。由于
chunking、检索实现和候选池不同，这个结果只说明扩源后的工程诊断，不构成同条件框架胜负。
结果见 `tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-bm25-comparison-v1.json`。

对唯一漏题 `PU-L2-029` 的审计显示，gold chunk 在 PACE top-16 中，但长约 1317 token，
前面选择的上下文只剩约 667 token；ReMe 返回的细分片段可以纳入它。新增句子级长 chunk
拆分实验（上限约 1200 token，保留 source/anchor/fragment provenance，并允许硬预算内
继续填充）后，PACE 达到 50/50、平均来源召回 0.97、平均 token 7860.12。词面 overlap
为 0.7325，低于 ReMe 的 0.7675；这是 chunking/packing 诊断，不是答案质量结论。
实现和结果见
`benchmark/pace_research/adaptive_fragmentation.py` 与
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v1.json`（SHA-256 `75a3e277bf444df868e1a4cbf9b2166274553fb99da1976b6705d26c95e758db`），尚未替换生产默认。

进一步将 PACE 长 chunk 按句子分组到最多约 1200 token，再在硬预算内允许非正边际候选
继续填充，得到 50/50、平均来源召回 0.97、平均证据 token 7860.12。该策略把
`PU-L2-029` 的长 ISUOG chunk 拆开后纳入 gold 正文，说明上一版唯一漏题来自 chunk
粒度和预算装包，而不是查询词召回。它仍属于独立 chunking 实验，未替换生产默认；词面
overlap 为 0.7325，低于扩展 ReMe 的 0.7675。结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v1.json`。

分片上限扫描（800–1400 token）显示：900 token 配置达到平均来源 recall 0.98、
overlap 0.7362；1000 token 配置达到 recall 0.97、overlap 0.7392，均在预算内。
这形成 recall/词面 overlap 的明确权衡，暂不把任一配置设为生产默认。1000-token
复核结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v2.json`。
900-token 配置的完整 hash-bound 结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json`，SHA-256 为
`1e5ec976c501863859a5d1f521c4f1d7cb7a59f271dce1fc6492e76a131f9b58`。
逐题 source-recall 差异为 PACE 更高 4 题、相同 46 题、ReMe 更高 0 题；提升题为
`PU-L1-001`、`PU-L3-024`、`PU-L4-001`、`PU-L4-003`。这些提升来自 PACE 分片选入
第二个 gold 来源，仍然只是来源召回指标，尚未验证答案是否逐命题使用了这些证据。

温和选择权重（source diversity 0.1、source penalty 0.1）形成另一条 Pareto 点：
平均来源 recall 0.95、词面 overlap 0.7415、平均 token 7551.86；逐题为 PACE 更高 1 题、
相同 49 题、ReMe 更高 0 题。结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v4.json`，
SHA-256 为 `02e0b3d4ea7f569ff52e1d4f7766fd92b824e5a12e62d0f1b48e1ed92496b03d`。

## 固定 ReMe 候选池的 PACE 选择器消融

为隔离候选池差异，再把冻结的 ReMe top-16 结果同时交给两种装包方式：ReMe 按检索顺序
装到 8192 token；PACE 的联合选择器只从这同一批结果中挑选，并按同一个 `evidence_cost`
口径重新计量。PACE 选择阶段只读 `question`、`question_type` 和 ReMe rank，不读 gold；
候选文本仅使用 ReMe 返回的片段，没有补入池外锚点。`PU-L1-018` 的 ReMe top-16 中，锚点
658 的 Part 1/2 与 Part 2/2 重复指向同一锚点；PACE 将两段按源行位置合并为一个候选，故该题
的候选数是 15，其余为 16。

| 同一 ReMe 候选池上的证据集指标 | ReMe 顺序装包 | PACE 联合选择器 |
|---|---:|---:|
| 至少命中一个 gold 来源 ID | 45/50 | 46/50 |
| 平均 gold-source recall | 0.87 | 0.88 |
| 平均选中片段数 | 7.02 | 6.90 |
| 平均证据 token | 7909.62 | 7748.34 |
| must-have 词面 overlap ≥0.4 | 160/180 | 155/180 |
| 平均词面 overlap | 0.7322 | 0.7041 |

配对来源命中为双方 45、仅 PACE 1、仅 ReMe 0、双方未命中 4。唯一 PACE-only 是
`PU-L4-003`：PACE 选入锚点 270，来源 ID 为 gold 中的 `ISUOG-midtrimester-2022`，但该片段
讲胎儿面部、颈部、胸廓和心脏的常规检查，不包含本题要求的 ALARA、娱乐性扫描或暴露风险
安全正文；该题四条 statement 的 overlap 与 ReMe 顺序装包完全相同。因此这 1 个 source-ID
命中不能算作安全支持提升。180 条 statement 中，PACE 的词面 overlap 高于 ReMe 的有 7 条、
相同 151 条、低于 ReMe 的有 22 条；该代理指标仍不是语义支持判定。

结果文件 `tmp/pace-reme-shared-pool-selection-20261113-v2.json` 的 SHA-256 为
`718812e404902c377d03c39a89a9529e3ec2cd1bff9de93028995adba35c2d87`，实现为
`benchmark/pace_research/pace_reme_shared_pool_selection.py`。这说明 PACE 选择器在固定的
ReMe BM25 top-16 候选集上略多命中一个来源 ID、平均少用约 161 token，但词面 overlap 更低；
它只隔离了选择/装包，不比较 PACE 的检索，也不评估答案、引用蕴含、安全或长期记忆能力，
不能据此宣称 PACE 整体胜过 ReMe。

## 首轮检索对照（探索性）

将证据库 341 个锚点分别写成 Markdown 后供 ReMe 启动时扫描；日志显示新增 341 个文件。初始扫描异步，探针搜索出现结果后再查询冻结快照中有向量的 50 题。ReMe 使用默认本地 BM25、embedding 关闭、`limit=16`；PACE 使用历史 CORE-01 的三通道候选和联合选择，原本按 8192 token 装包。仅使用 `gold_sources` 的精确来源 ID 做描述性评估，未做临床专家命题支持判断。

| 设置 | ReMe | PACE 历史 P 臂 |
|---|---:|---:|
| 原始 top-16 / PACE 实际选集：至少一个来源命中 | 47/50 | 43/50 |
| ReMe 按顺序在 8192 token 证据预算装包后：至少一个来源命中 | 45/50 | 43/50 |
| 同预算下来源召回均值 | 0.87 | 0.81 |
| 同预算下平均入选数 | 7.02 | 6.88 |
| 同预算下平均证据 token | 7920.78 | 7925.20 |

ReMe 同预算装包按返回顺序跳过超预算条目，使用项目 `evidence_cost` 估算其返回文本的代价；PACE 使用其保存的实际选择和预算。配对来源命中分别为：双方命中 41、仅 PACE 命中 2、仅 ReMe 命中 4、双方未命中 3。ReMe 的搜索分块及提示行格式与 PACE 不完全相同，且 ReMe 未启用向量通道，故此表用于定位差异，不是完整框架优劣结论，也不是支持率、安全性、答案质量或统计显著性结果。

逐题结果位于 `tmp/pace-reme-retrieval-v1/comparison-budget.json`，原始 ReMe 命中位于同目录 `reme-results.json`。其余限制：冻结题集的来源标签不是逐命题审定证据；两系统都未在本轮生成答案。下一步应统一上下文输出格式并独立核验命题证据，再按固定模型和预算配对生成、评价安全与引用。

角色规则 v2 的独立离线重算在同一历史向量约束池上得到 46/50 来源命中，完整融合池探索值为 47/50；这与 ReMe 同预算的 45/50 仅是来源 ID 的描述性并列，候选池、分块、渲染和选择目标仍不同，不能据此宣称 PACE 已超过 ReMe。

更新后的 v5 坐标池在相同 PACE P 选择器设置下为 47/50，平均来源召回 0.89；
ReMe 的探索性同预算结果为 45/50。两者仍不构成完整同条件胜负：ReMe 本轮未启用
向量通道，两边分块和上下文不同，且没有生成答案、专家逐命题 Judge、引用支持率、
安全、成本/时延配对结果。

后续开发诊断中，纯参考文献降级令来源命中降为 46/50；只在基线选中参考页时用同源
BM25 非参考候选替换，则保留 47/50、0.89，平均 token 从 7997.14 降至 7641.84，词面
overlap ≥0.4 从 158/180 到 159/180。替换能修复若干局部正文选择，但没有建立答案
支持率提升，ReMe 的 45/50 也仍是不同分块/上下文协议下的来源 ID 指标。细节及三个
跟踪题的逐句审计见 [`pace-role-rule-iteration.md`](pace-role-rule-iteration.md)。
截至该轮，PACE 尚未用相同语料、相同检索上下文预算、固定生成模型和独立命题 Judge
完成 ReMe 对照，不能宣称已超过 ReMe。

## PACE 候选池消融

本节表格记录的是角色规则 v1 的历史消融快照；角色规则 v2 的独立重算和三道
跟踪题原文审计见 [`pace-role-rule-iteration.md`](pace-role-rule-iteration.md)。

针对 ReMe 独有来源命中的四题，冻结融合排序已包含相应来源的锚点，但部分锚点没有通过向量映射核验。用当前同一 P 选择器、同一排序、`k=16` 和 8192 token，分别从旧向量约束池与完整融合池选择，得到：

| P 臂候选池 | 至少一个来源命中 | 来源召回均值 | 平均选中数 | 平均 token |
|---|---:|---:|---:|---:|
| 旧向量约束池 | 44/50 | 0.82 | 6.78 | 7971.82 |
| 完整融合池 | 43/50 | 0.80 | 7.18 | 8023.16 |

完整池使 `PU-L1-003` 从未命中变为命中，但在该 v1 快照中
`PU-L3-031` 和 `PU-L2-031` 的来源命中下降。这里的“下降”仅是来源 ID 指标：
两题旧池命中的锚点分别是指南标题/前言或参考文献页，不能据此确定命题召回
真的变差；同样，来源命中也不能证明正文支持命题。两臂均在当时的代码与池输入
下重算，不应与后续角色规则 v2 的结果直接相减。本次未触碰历史池或把未核验向量
用于 MMR。逐题锚点保存在 `tmp/pace-reme-retrieval-v1/pace-pool-ablation.json`。
