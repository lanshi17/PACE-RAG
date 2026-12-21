# PACE 角色规则迭代（2026-11-13）

本轮把开发角色模板从 `pace-dev-role-template-20261028-v1` 更新为
`pace-dev-role-template-20261113-v4`。选择阶段仍只读取 `question` 和
`question_type`：指南/共识是临床问题的默认直接支持角色；只有题型为
`measurement_standard`/`cross_guideline`/`differential_diagnosis`，或题面明确出现 study、evidence、
accuracy、association 等研究证据词时，才追加 `observation`；`safety` 题追加
`regulatory`，用于要求监管机构安全原文。来源 ID 中的 `FDA-`、`PMC-`、`PubMed-`
分别产生监管或观察角色标签。没有读取
`gold_answer`、`must_have_statements` 或 `gold_sources`。

## 离线对照

固定输入是 50 道有向量题、同一历史 pool cache、`k=16`、8192 token 和同一
PACE P 臂联合选择器。逐题结果和输入哈希保存在
`tmp/pace-role-iteration-20261113-v1.json`。来源命中只作开发诊断：它只比较
来源 ID，不能证明锚点正文支持命题，也不是专家审定结果。

| 候选池 | v1 来源命中 | v2 来源命中 | v1 平均来源召回 | v2 平均来源召回 |
|---|---:|---:|---:|---:|
| 向量约束池 | 44/50 | 46/50 | 0.82 | 0.87 |
| 完整融合池（探索性） | 43/50 | 47/50 | 0.80 | 0.89 |

完整融合池的逐题选择没有用于正式候选包；它只用于隔离“角色门控是否把指南降成
background”这一因素。三道跟踪题的关键变化如下：

- `PU-L3-031`：完整池从荷兰观察研究片段和旧指南片段，转为包含
  `ISUOG-fetal-cardiac-screening-2023` 的正文锚点 `536`；向量约束池仍只能看到
  该来源的参考文献/前言锚点，来源命中不能当作命题支持。
- `PU-L2-031`：完整池从多个荷兰研究片段转为包含 `ISUOG-11-14w-2023`；其
  `409` 锚点本身是参考文献页，不能据此声称已覆盖 DV 三条必答事实。
- `PU-L1-003`：完整池在 v1/v2 均选到 `ISUOG-cns-2020` 的 `510`，该锚点含
  transventricular plane 图注和 CSP/atrium/choroid plexus；角色规则改变的是排序，
  不是新增来源。

当前向量约束池的三臂离线包分别保存在
`tmp/pace-role-allow-20261113-v1/`（默认文本质量策略）和
`tmp/pace-role-reference-20261113-v3/`（参考文献实验策略）；两者均为 50 题、
150 个计划单元、0 个外部请求。

## 纯参考文献片段实验

新增开发启发式 `pace-anchor-quality-20261113-v1`，只有在显式选择
`--anchor-quality-policy background_reference_only` 时，才把满足“开头很快出现
编号文献、至少 20 个编号条目、编号行占比至少 22%”的锚点标记为
`reference_only` 并降为 `background`。候选不会被删除，标记和策略版本会进入
候选元数据；默认 `allow` 保持历史行为。相关反例测试在
`tests/test_pace_anchor_quality.py`。

可复现实验命令（零外部请求）：

```bash
./.venv/bin/python -m benchmark.pace_research.pace_eval \
  --mode offline \
  --out tmp/pace-role-reference-20261113-v3 \
  --anchor-quality-policy background_reference_only
```

该实验用于排除“参考文献页被当成直接证据”的伪阳性，尚未成为默认生产策略，
也没有模型答案或专家支持率证据。

## 来源坐标 v3 定点修复

对 `ISUOG-11-14w-2023` 的锚点 `404` 做了独立坐标审计：向量行与来源正文的
整行字面匹配因分页/抽取边界失败，但映射锚点公共片段在来源中唯一，锚点覆盖
`0.5105`、行覆盖 `0.5764`，来源窗口相似度 `0.9336`，因此在
`mfv-policy-20261113-v3` 下验证通过。规则仍拒绝后缀改写（新增相似度门槛）和
低于一半覆盖的片段；原有向量策略反例测试全部通过。

逐行审计证据保存在 `tmp/pace-coordinate-v3-anchor-404-audit.json`；定点重算产物为
`tmp/pace-coordinate-v3-target-delta-20261113.json`。把锚点 404
加入向量池后，50 题来源级命中仍为 46/50，说明该修复改善的是可审计正文候选
资格，不应包装成来源命中或医学答案质量提升。后续 v5 全量池已经取代该定点
快照作为最新开发实验；该定点结果保留作历史审计，不替换冻结池或默认缓存。

## v5 全量坐标池与 50 题离线对照

来源坐标策略迭代为 `mfv-policy-20261113-v5` / 实现
`mfv-impl-20261113-v6`。除锚点唯一来源坐标外，合并跨相邻锚点的行只有在
公共片段坐标唯一、合并行至少 85% 被相邻锚点解释、来源窗口相似度均≥0.90，且
映射锚点是唯一最高覆盖锚点时才允许验证。等覆盖或不连续/改写片段仍拒绝。

为避免全量验证反复运行慢速最长公共子串比较，加入每来源稀疏 32-gram 候选索引
和线性后缀自动机；500 组回归对照结果与 `SequenceMatcher(autojunk=False)` 一致，
包括并列命中的起点规则。全量重建从初版约 405 秒降至约 58 秒，锚点、向量和映射
报告与慢实现相同（实现版本字段除外）。全量池保存在
`tmp/pace-source-coordinate-v5c-20261113/pool.json`，SHA-256
`a0933c929fce7446e6a2c15df5f47dad9c6d86210eaf286164ee9617b4eddea0`；有向量锚点
269 个，核验通过 327 行。CNS 锚点 510、511、512 与 DV 锚点 404、409 都通过
坐标核验；胎儿心轴锚点 536 仍被拒绝，未降低门槛迁就它。

使用 hash-bound `--pool-override` 生成三臂 50 题离线包：
`tmp/pace-role-coordinate-v5c-20261113-v1/`。输出 `experimental_override` 中记录
池 JSON SHA-256、材料哈希及坐标规则版本；没有发出外部请求。P 臂与 v2 向量池、
相同题目、角色规则、`k=16`、8192 token 的选择对照位于
`tmp/pace-coordinate-v5c-20261113-ablation.json`：至少一个 `gold_sources` 来源命中
由 46/50 到 47/50，平均来源召回由 0.87 到 0.89，平均证据 token 由 7980.94 到
7997.14，均在预算内。唯一命中变化是 `PU-L1-003`；完整选择变化 47/50 题。
这仍是来源 ID 指标，不代表锚点支持了每条 must-have，也不是专家答案质量评分。

`PU-L1-003` 的 v5 选集包括 CNS 2020 锚点 510（图注明确 transventricular plane、
atrium 和 choroid plexus）以及 ISUOG 11–14 周指南锚点 402（oval-shaped head、
ossified cranium、falx 与 choroid plexus）。但同题金标中 atrial width `<10 mm`
的阈值没有进入默认选集；CNS 锚点 512 未入默认上下文。后续定点替换实验表明可通过
替换一条无关片段在同一 8192 token 证据预算内加入 512。默认包仍只应记作来源级命中，
不能说全部 5 条 must-have 已支持；替换包的剩余原文缺口见后文。

选择目标的描述性消融也显示权衡：v5 池移除来源多样性权重/重复来源惩罚后，来源
命中仍为 47/50，平均来源召回从 0.89 降至 0.87；一个非校准的词面重叠代理从
158/180 增到 166/180 条 statement 达到 0.4 overlap；默认策略平均 overlap 为
0.6868、无多样性惩罚为 0.7207。该阈值是未校准的 token overlap 代理，不能替代
语义支持判定，因此暂不改默认选择权重。以加入代码和材料 SHA-256 的 v2 实验重跑后
数值一致，逐题数据在 `tmp/pace-selector-experiment-v5-20261113-v2.json`。

将纯参考文献启发式用于 v5 池后的同一 50 题重选，默认来源多样性下来源命中从
47/50 降到 46/50，平均来源召回从 0.89 降到 0.88；词面 overlap ≥0.4 从 158/180
微增至 159/180，均值从 0.6868 到 0.7010。无多样性惩罚时该策略为 45/50、0.83、
167/180、0.7318。该启发式能排除 `409` 这类参考页，但单独启用仍没让 `404` 进入
`PU-L2-031` 默认选集；词面 proxy 的增益和来源指标的损失都不能证明答案支持改善。
选择器摘要与逐题数据位于
`tmp/pace-selector-experiment-reference-v5-20261113-v2.json`；本次没有把该实验设为
默认。

## PU-L2-031 的 DV 正文预算替换

新增可复现实验脚本
`benchmark/pace_research/targeted_budget_replacement.py`，输出为
`tmp/pace-l2-031-budget-replacement-v5c-20261113-v1.json`。池、题集、检索快照和
选择实现的 SHA-256 均写入 JSON；选择器只接收 `question` 与 `question_type`，自动
选择场景及单项预算反事实完成后才读取 gold 来源 ID。没有模型/服务请求。

| 场景 | 选中锚点 | Token | 404 正文 | 409 文献页 |
|---|---|---:|:---:|:---:|
| 默认策略 | 662, 409, 120, 228, 297 | 7804 | — | 是 |
| 参考文献降为 background，默认多样性 | 662, 120, 398, 228, 69, 541, 297 | 7712 | — | — |
| 参考文献降为 background，无来源多样性惩罚 | 662, 120, 398, 404, 116, 228, 297 | 8052 | 是 | — |
| 默认集做 409→404 单项替换，不回填余量 | 662, 404, 120, 228, 297 | 5578 | 是 | — |

单项替换使用已检索到的正文锚点 404，不改变选择器的检索候选，也不查看 gold 来
决定替换；它是隔离预算占用的反事实，不是选择器实际输出。409 约 3674 tokens，404
约 1448 tokens，直接替换后释放 2226 tokens，仍在 8192 上限内。参考文献识别使用
已有的 `pace-anchor-quality-20261113-v1` 通用启发式，要求开头出现编号条目、至少
20 条且编号行比例至少 22%；这是开发标记，不是专家章节标签。只启用该启发式但保留
默认多样性时，404 仍未入选；再取消多样性惩罚后才出现 404，说明这道题对两种选择
因素都有依赖，单题不足以修改默认权重。

对选中正文 404 的人工逐句原文核对（非专家签核、非自动 overlap 判断）：

| 必答事实 | 404 中对应原文 | 核对结果 |
|---|---|---|
| 右侧 paramedian/paramedial 平面评估 DV flow | “The ductus venosus is normally assessed in a right paramedial section. Color Doppler is used to identify flow returning through the umbilical vein and ductus venosus to the right atrium.” | 正文直接给出平面及彩色多普勒评估；金标拼作 paramedian，原文提取为 paramedial，保留此拼写差异供专家确认。 |
| 早期研究中 A-wave reversal 与非整倍体有关 | “Initial studies demonstrated an association between reversal of the ductus venosus A-wave and aneuploidy” | 正文直接支持。 |
| PIV 可作为连续风险变量 | “an increase in ductus venosus pulsatility index for veins (PIV) was associated with an increased risk for common trisomies. The latter ultrasound marker can be used as a continuous variable” | 正文直接支持“连续变量”及风险关联。 |

因此，404 的被选上下文逐项包含这三条事实对应的正文；这比 `gold_sources` 来源
命中或 overlap 代理更强，但仍是本地原文核对，并非独立专家金标。409 的文本从
“gonadotropin and pregnancy-associated plasma protein-A”后即进入连续编号参考文献，
不含上述 DV 正文。当前应保留 404/409 的差异审计，不把单题替换结果扩展成总体命题
支持率或 PACE 优于 ReMe 的结论。

## PU-L1-003 与 PU-L3-031 的命题原文核对

对 `PU-L1-003` 做同样的单项预算反事实：默认选集为
`[510, 402, 90, 269, 534, 296, 648, 62]`，用已检索到的 CNS 正文 `512` 替换
ISPD NIPT 片段 `62` 后为 `[510, 402, 90, 269, 534, 296, 648, 512]`，证据块从
7819 增至 8139 tokens，仍在 8192 上限内（余量 53）。这是人工按问题针对性指定的
反事实替换，锚点未作为自动策略输出。可逐句对照的原文如下：

| 金标事实 | 入选原文 | 核对边界 |
|---|---|---|
| 颅骨完整且呈椭圆 | 402：“a normal, oval-shaped head, ossification of the fetal cranium” | 直接覆盖椭圆头形和颅骨骨化；所选片段没有明确写 “intact”，该词仍待专家确认。 |
| 中线/镰居中 | 402：“the interhemispheric falx dividing the fetal brain into two relatively symmetrical hemispheres” | 支持镰分隔近似对称半球；“居中”是由对称关系推得，原文未用 centrally 一词。 |
| 测量侧脑室 atrium，正常宽度 <10 mm | 512：“The atrial width should be measured inner-to-inner and should be <10 mm throughout pregnancy” | 直接支持测量方式和阈值。 |
| 脉络丛位于 atrium/occipital horn | 510：“Atrium and posterior horn of ventricle distal to transducer are also demonstrated, along with choroid plexus (CP), as anatomic reference for measurement of atrial width” | 图注将 atrium、posterior horn 和 CP 放在同一 transventricular-plane 描述内；具体“位于”关系仍可由专家检查图文语义。 |
| thalami 属于 transthalamic 而非 transventricular plane | 402 的 Figure 2(d) 标为 transventricular plane；(e) 标为 transthalamic plane 并列出 thalami | 图注区分两平面并只在 (e) 明列 thalami，支持金标的平面区分。 |

所以 512 替换补上了 `<10 mm` 原文，但目前不把整题标为 5/5 完全支持：颅骨 intactness、
falx “居中”以及 CP 的精确解剖关系保留人工审阅边界。逐锚点选择、token 计数和
材料/实现哈希在 `tmp/pace-l1-003-budget-replacement-v5c-20261113-v1.json`。

`PU-L3-031` 在纯参考页降级策略下的 v5 P 选集为
`[422, 292, 542, 582, 36, 62, 397]`，包括坐标核验通过的正文锚点 `292`
（`ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart`，2013）。292 的对应
原文为：

- 正常轴：“The heart is mainly situated on the left side of the chest and its long axis normally points to the left by about 45 ± 20° (2 SD).”
- 异常轴意义：“Abnormal axis increases the risk of a cardiac malformation, especially involving the outflow tracts. This finding may also be associated with a chromosomal anomaly.”
- 位置/胸腔原因：“Abnormal displacement of the heart from its normal anterior left position can be caused by a diaphragmatic hernia or space-occupying lesion, such as cystic adenomatoid malformation of the lung.”

这三段和题集三条 must-have 逐项对应，是当前本地选集中最清楚的正文支持。不过它是
2013 版指南；题集 gold source 指向 2023 版。v5 来源坐标报告中 `536`（2023 版
第 791 页、含上述更新版心轴段落）仍为 `no_verified_row`：关联 chunk-002 仅与
映射锚点 536 有 31.4% 行覆盖，命中主要由相邻锚点 535 解释，未达坐标池门槛；
chunk-003（候选报告归在锚点 537 下）与 536 有 2886 字符重叠，但元数据映射到 537，
并存在映射归属竞争，不能安全归给 536。未降低映射门槛，故旧版锚点 292 的内容支持
不能冒充已检索到 2023 正文。逐题选集在上述 reference selector 实验 JSON；chunk-002
审计在 `pool_report.anchors.536`，chunk-003 竞争候选在同一 pool 的
`pool_report.anchors.537`。

## 参考页选择后正文替换诊断

新增 `benchmark/pace_research/reference_anchor_swap.py`，输出
`tmp/pace-reference-anchor-swap-v5c-20261113-v4.json`（默认多样性权重 0.4/0.5）。该规则先按原默认 P 策略选集，
若选集中有参考页标记，再尝试同来源、同证据桶、已通过坐标核验且不被标记为参考页的
候选锚点；替代者按
冻结 BM25 顺序选择，并保留 token 上限。该后处理不看 gold 决定触发、候选或排序，gold
仅在全部替换结束后用于描述性统计。

50 题里 8 题基线选到启发式参考页，其中 7 题完成 10 个替换。来源命中和平均来源召回
仍为 47/50、0.89；`claims_overlap_ge_0_4` 从 158/180 到 159/180，平均 overlap
从 0.6868 到 0.6952。平均 token 从 7997.14 降至 7641.84；所有题仍低于 8192 token。
关键题变化为 `PU-L2-031`：`409→404`，选集 `[662,404,120,228,297]`，5578 tokens，
DV 三条声明的 overlap 代理从 `[0.5,1.0,0.1667]` 变为 `[0.5,1.0,1.0]`；正文 404
逐句原文核对见上文。`PU-L3-031` 替换 `301→292` 与 `545→533` 后保留 292 的旧版
指南正文，三条声明 overlap 为 `[1.0,0.8889,0.7143]`，但 gold 来源仍是 2023 版；
其中 533 是 2023 指南标题/引言锚点，不能当作心轴事实正文；已单独说明 2023 正文锚点
536 的映射失败，不能把旧版来源内容冒充为 gold 来源支持。

该结果是值得继续做独立语义审查的候选后处理，不是默认策略胜出证据：来源命中没有
提高，词面代理变化很小，而且规则依赖启发式参考页分类和 BM25 顺序。当前先保留
hash-bound 离线结果，尚不改生产选择器，也不宣称答案支持率或相对 ReMe 优势提高。

这三题的原文审计尚非专家签核。纯参考页策略让 `PU-L3-031` 命中可读的指南正文，
而 `PU-L2-031` 仍要靠无多样性惩罚或人工替换才能选入 DV 正文。整体默认策略、候选
完整性和答案支持率尚不能宣称优于 ReMe；仍需固定双方版本、相同语料和上下文预算、
同一生成模型及独立命题 Judge 的配对运行。

同一后处理再用温和多样性权重 0.1/0.1 重跑，hash-bound 选集在
`tmp/pace-reference-anchor-swap-v5c-20261113-v3.json`：5/50 题完成 8 个替换，来源命中
仍为 47/50、平均 recall 0.89；平均 overlap 从该 profile 的 0.7079 增至 0.7163，
`claims_overlap_ge_0_4` 从 158 到 159；平均共同 token 包为 7550.92。它与默认权重
后处理相比 source ID 命中不变，仍未把词面代理变成支持判定。

## PACE-only 来源命中的 L4 安全证据复核

统一 50 题重评分中，默认、温和及 no-diversity PACE profile 均为 47/50 来源命中、
ReMe 为 45/50；PACE no-diversity 的平均来源召回降到 0.87，但 overlap ≥0.4 提高到
166/180。完整共同 token-budget 结果见
`tmp/pace-reme-common-budget-v5c-20261113-v8.json`。其中两个 PACE-only source-ID hit
是 `PU-L4-001` 和 `PU-L4-003`，并非整题事实支持胜出。公共 341-source manifest 缺失二题都要求的
`FDA-ultrasound-imaging` gold source（同一来源还缺于 `PU-L4-002`），因此任何系统都无法
在这轮公共语料中命中该 FDA 文本。

`PU-L4-001` 默认 PACE 选到 ISUOG 2023 的锚点 397，其中有直接相关的安全段落：“the
lowest possible power output should be used to obtain diagnostic information according to
the ALARA … principle”以及“Doppler ultrasound … is associated with greater energy output
and … more potential bioeffects”。这支持 ALARA，但选中正文没有提 keepsake/娱乐用途或
3D/4D 安全保证；qualified personnel 也没有在该选集中得到清楚直接的句子。no-diversity
选集增加 2022 指南锚点 264 和 2023 锚点 403。264 原文说“Prenatal ultrasonography …
should follow the ALARA principle and not be performed solely for parental entertainment
purposes”；403 原文说 3D/4D 不用于 routine first-trimester anatomical evaluation，
但可由 experienced hands 用于 evaluation of abnormalities。后者讲的是成像用途，不是
“3D/4D 保证安全”。仍不能
据该来源 hit 标为四条 must-have 全覆盖。

`PU-L4-003` 的默认 PACE source hit 来自锚点 263，其正文开头只是“All pregnant women
should be offered a mid-trimester scan”，该页不是安全段落；因此这个 gold-source hit
本身不证明安全声明被选入。温和/no-diversity profile 会加入锚点 264，支持 ALARA、曝光
时间尽量短及避免为娱乐扫描；no-diversity 还选入锚点 397，后者讲 Doppler energy 与
潜在 bioeffects。锚点 403 仍只是 3D/4D 的检查用途说明。所选证据没有把“3D/4D 只是
格式、不保证安全”、heating 或未受训操作风险逐项说全。该题 source-level PACE-only
命中只能算候选证据路径，不是答案支持胜出。

对应逐题 context、锚点序与 overlap 代理在
`tmp/pace-reme-common-budget-v5c-20261113-v8.json`；语句核对使用公共语料中锚点
264、397、403 的原文。该人工复核未专家签核。下一轮要改善 L4 结果，应按事先定义的
安全来源覆盖政策扩充两系统共同语料，再重新索引与评测；不能单独给 PACE 注入 gold
source。

## 扩充共同语料后的 ReMe/PACE 离线对照

为解除公共 341 锚点缺失 FDA、PMC 和 PubMed 三个 gold 来源的上限，建立了隔离的
344 锚点扩展语料：FDA 页面、PMC-3410507 全文和 PubMed-24258515 摘要均保留原始下载
哈希；主工作区语料和索引未改写。扩展语料的 ReMe 临时 BM25-only workspace 摄取了
344 个 Markdown 文件、397 个 chunk；ReMe 版本仍为 0.4.2.3，embedding 关闭。

在同一扩展 ReMe top-16 片段池上，ReMe 顺序装包与 PACE 分片选择器均使用 8192 token
预算。PACE 保留 ReMe 返回的重复分片为独立候选，选择阶段只读取问题、题型和检索 rank；
`safety` 题要求 guideline+regulatory，`differential_diagnosis` 题要求
guideline+observation。

| 扩展共同片段池指标 | ReMe 顺序装包 | PACE 分片选择器 |
|---|---:|---:|
| 至少命中一个 gold 来源 ID | 50/50 | 50/50 |
| 平均 gold-source recall | 0.94 | 0.96 |
| 平均证据 token | 7914.14 | 7744.98 |
| must-have 词面 overlap ≥0.4 | 169/180 | 164/180 |
| 平均词面 overlap | 0.7675 | 0.7393 |

两侧来源命中逐题均为双方 50、仅一侧 0。PACE 的来源召回高 0.02，但词面 overlap
低于 ReMe；这不是答案质量或安全支持率结论。逐条结果、角色版本和材料哈希在
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/expanded-fragment-pool-comparison-v1.json`。

另外，以扩展 344 锚点 PACE evidence store 做 BM25-only 自有检索，PACE 联合选择器得到
49/50 gold-source 命中、平均 recall 0.91；相对冻结公共语料 ReMe 的 45/50，配对为双方
44、仅 ReMe 1、仅 PACE 5。该比较的检索通道、chunking 和索引实现不同，只能作为同一
扩源动作下的工程诊断，不能当作同条件框架胜负。结果在
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-bm25-comparison-v1.json`。

## 长 chunk 粒度诊断

`PU-L2-029` 是扩展 PACE BM25 唯一未命中的题：gold 来源锚点在 top-16 中排名 3，
但该 chunk 需要约 1317 token，而先前选集只剩约 667 token。ReMe 的同题结果使用了
更细的返回分片，因此能在相同 8192 预算中保留该来源。新增
`benchmark/pace_research/adaptive_fragmentation.py`，只按段落和句子边界拆分长 chunk，
保留 source_id、anchor_id 和 fragment_id；`JointSelectionConfig.stop_on_nonpositive=False`
作为显式实验开关，默认值仍为 `True`。

扩展 PACE BM25 使用约 1200 token 的句子分片后为 50/50、平均 gold-source recall
0.97、平均 token 7860.12；词面 overlap 0.7325，仍低于扩展 ReMe 的 0.7675。这是
最有希望的工程修复方向，但尚未作为生产默认，也没有答案级或专家语义验证。结果见
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v1.json`。

对分片上限做 800–1400 token 扫描后，900 token 的来源 recall 为 0.98、词面 overlap
0.7362；1000 token 为 recall 0.97、overlap 0.7392。两者都优于原始长 chunk 的
来源覆盖，但都低于 ReMe 的 0.7675 overlap；这只是实验 Pareto 扫描，不修改生产默认。
900-token 完整结果位于
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json`。
逐题差异为 PACE 更高 4 题、相同 46 题、ReMe 更高 0 题；提升题是
`PU-L1-001`、`PU-L3-024`、`PU-L4-001`、`PU-L4-003`。这表明长 chunk 粒度是可定位的
召回瓶颈，但不等于答案级命题支持提升。

温和来源多样性权重 0.1/0.1 的 Pareto 结果为 recall 0.95、overlap 0.7415、平均
7551.86 token；PACE 更高 1 题、相同 49 题、ReMe 更高 0 题。该配置仍保留为实验，不改
生产默认。结果在
`tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v4.json`。

