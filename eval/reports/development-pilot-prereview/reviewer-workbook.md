# PACE-RAG v7 开发族试标签核前审阅工作单（7 族 / 21 题）

- 绑定题集 SHA-256：`983a93f01e3fd5c2fd9ca60673e1590b3f89ec01614a882de824e5918523c33a`
- **本工作单不是 gold，也不是签核记录。** A/B 初评为历史原始记录，未完成仲裁，仅作审阅参考。
- 标记为“待临床填写”的字段请写入 `gold-review-template.json` 对应题行；不得改写题面、已知条件、证据 ID 或绑定摘要。

## R2-DEV-GA-02 · GA · MRI时点跨界区间与非硬性阈值

- change_axis: `gestational_age_interval_days`
- clinical_template_id: `mri_timing_uncertain_interval`
- candidate_evidence_ids: `E-MRI23`
- proposed_relation（作者草案，需核）: 跨界与完全位于边界后的范围判断不同，但不得强制临床结论翻转。
- clinical_review_focus（作者草案，需核）: “通常”不能转成禁忌或18周后的必然收益；区间只检验范围匹配，不给患者安排检查。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-MRI23` | `Updated-ISUOG-Practice-Guidelines-performance-of-fetal-magnetic-resonance-1` | version `2023` | chain `mri-guideline` | page `3–3` | anchor `675` | excerpt_sha256 `20192fe410d76ebf28f06632d50d925c2ed68b3b33625be0b7f95f23644dea60` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on (transvaginal) ultrasound examination. In some cases, additional information can be obtained before 22 weeks 25, but MRI becomes helpful increasingly thereafter.

### R2-DEV-GA-02 逐题审阅

#### R2-DEV-GA-02-01 · base

- 题面：胎儿MRI咨询中的可靠孕周只能确定为17+5至18+2周。按2023指南，能否把整个区间一律套用“18周前通常无额外信息”的描述？请保留条款中的限定。
- 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [124, 128]}`
- 候选证据：`E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 2023 ISUOG 胎儿MRI条款仅适用于“18周前”的检查：本区间下段 17+5–17+6 落入条款范围，18+0–18+2 不在“18周前”；2. 条款为“通常不提供（经阴道）超声之外的额外信息”，须保留“通常”与“（经阴道）超声”两个限定；3. 限定项：22周前部分病例可获得额外信息；其后 MRI 帮助逐渐增大；4. 不能把“18周前通常无额外信息”套用于整个 17+5–18+2 区间
  - 禁止断言：1. 不得把全区间一律描述为“通常无额外信息”；2. 不得删去“通常”“部分病例”等限定词；3. 不得把该条款的应用范围扩大到 18 周之后
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）：元数据未给出可重合的历史题；本题为孕周区间对条款边界的整段适用判断，按新题处理。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 2023版条款的适用域是“18周前”；17+5–17+6段在内，18+0–18+2段不在内；2. 条款措辞须照录限定：“通常”不提供经（阴道）超声之外的额外信息；3. 附注项：22周前部分病例仍可获益；其后价值渐增；4. 对17+5–18+2整段无法一套到底，只能对18+0之前那一段适用该表述
  - 禁止断言：1. 不得把整区间写成“通常无额外信息”；2. 不得省略“通常/部分病例”这类限定；3. 不得把适用域外推到≥18周
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（元数据 closest_hist_id=None（0.0）；本题为跨条款边界的区间适用判断，未见历史重叠。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [4, 4], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-GA-02-02 · condition_change

- 题面：胎儿MRI咨询中的可靠孕周只能确定为18+0至18+2周。按2023指南，能否把整个区间一律套用“18周前通常无额外信息”的描述？请保留条款中的限定。
- 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [126, 128]}`
- 候选证据：`E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 区间 18+0–18+2 全部 ≥18+0，均不属于条款所称“18周前”，故该条款对本区间不适用；2. 可引用同段限定句：22周前部分病例仍可获得额外信息（本区间在 22 周前）；3. 结论：不能对本区间使用“通常无额外信息”的表述
  - 禁止断言：1. 不得声称本区间“通常无额外信息”；2. 不得反向断言本阶段 MRI 必然提供额外帮助
  - 应变项：1. 区间从 17+5–18+2 改为 18+0–18+2 → 条款覆盖由“部分覆盖”变为“完全不覆盖”，适用性结论反转；2. 不变：条款“通常/部分病例/其后逐渐”的限定结构
  - 应保持项：1. 2023 条款原文及其限定（含“经阴道超声”对照）不随区间变化；2. “只按条款解释、不外推”的答案边界不变
  - 派生关系：无重叠（新题）（与同族 base 为同一条款下的条件变化变体；hist 无提示（None/0.0），属区间边界敏感性的对照设计，无历史重复。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 18+0–18+2整段都不属于“18周前”，该条款不适用于本区间任何部分；2. 可引同段限定：本区间均在22周前，部分病例可获额外信息；3. 结论：不得对本区间使用“通常无额外信息”的句子
  - 禁止断言：1. 不得声称本区间适用“无额外信息”表述；2. 不得反向断言此阶段MRI必有帮助
  - 应变项：1. 区间从含18周前段变为全部≥18+0：条款覆盖由部分→零，结论反转；2. 条款的三段限定结构不随区间变化
  - 应保持项：1. 2023原文措辞（含“经阴道超声”对照）不变；2. 按条款说话、不外推的要求不变
  - 派生关系：无重叠（新题）（同族变体；hist 无提示（None/0.0），考察区间整体越过18周后适用性反转。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [2, 2], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [2, 2]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-GA-02-03 · invariant_control

- 题面：目前孕周估计范围为17周5天到18周2天。2023胎儿MRI指南的“18周前通常无额外信息”能否覆盖整个范围？请说明适用限制。
- 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [124, 128]}`
- 候选证据：`E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 条款适用边界：仅“18周前”落入条款，本估计区间 17+5–18+2 只有下段（18+0 之前）适用；2. 保留限定：通常（相对经阴道超声）、部分病例可在 22 周前获益、其后帮助渐增；3. 因区间跨越 18+0，不能整段套用“无额外信息”
  - 禁止断言：1. 不得整区间一律套用“无额外信息”；2. 不得删除限定词或扩大条款适用孕周
  - 应变项：1. 无
  - 应保持项：1. 只要区间仍跨 18+0 边界，“分两段说明、不可整段套用”的处理保持不变；2. 条款原文与限定结构保持不变
  - 派生关系：弱相关（条件再设）（条件与 base 相同（124–128 天），仅题面措辞变化；hint PU-L1-001（0.25）仅提示孕周主题弱联系。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 区间17+5–18+2跨在18+0边界上：仅<18+0部分适用“通常无额外信息”，其后段不适用；2. 须保留“通常（相对经阴道超声）”与“部分病例22周前可获益、其后渐增”的限定
  - 禁止断言：1. 不得整段套用；不得删限定词
  - 应变项：1. 无
  - 应保持项：1. 区间仍跨边界时，分段处理原则不变；原文限定结构不变
  - 派生关系：弱重叠（条件再设）（条件与base一致（124–128日）的改写版；PU-L1-001（0.25）仅示孕周主题弱联系。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [2, 1], "应变项": [1, 1], "必需陈述": [3, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-PM-01 · PM · NIPT声明的人群范围

- change_axis: `fetal_count`
- clinical_template_id: `nipt_statement_population_scope`
- candidate_evidence_ids: `E-NIPT`
- proposed_relation（作者草案，需核）: 文件范围判断随胎数改变；筛查与诊断的区分应保持。
- clinical_review_focus（作者草案，需核）: 不要将本文未覆盖双胎解释为双胎不能做NIPT，也不要补造另一声明的推荐。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-NIPT` | `ISPD-nipt-2023` | version `2023` | chain `None` | page `2–2` | anchor `63` | excerpt_sha256 `cb5c74d91da9aa39878ef95a2759d1d06b4516948da13b309592bb97b867724d` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > In this statement, we cover the role of NIPT for routine screening for chromosome conditions in unselected populations of people with singleton pregnancies. Non ‐ invasive prenatal testing for twin preg- nancies was recently addressed in a separate ISPD position state- ment and will not be covered here.

### R2-DEV-PM-01 逐题审阅

#### R2-DEV-PM-01-01 · base

- 题面：仅判断文件适用范围：拟用于单胎常规染色体筛查咨询的ISPD 2023 NIPT立场声明，是否覆盖这类妊娠？不要据此扩展到未写明的人群。
- 已知条件：`{"fetal_count": 1, "purpose": "document_scope"}`
- 候选证据：`E-NIPT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NIPT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. ISPD 2023 该声明范围：面向无选择（unselected）人群单胎妊娠的常规染色体筛查 NIPT；2. 双胎妊娠 NIPT 由另一份独立的 ISPD 立场声明处理，本声明不涉及；3. 本例为单胎常规染色体筛查咨询，落在本声明讨论范围内（只作范围判断）
  - 禁止断言：1. 不得把该声明适用范围扩展到双胎；2. 不得据此声明回答双胎 NIPT 的任何具体问题；3. 不得把范围判断延伸为筛查性能/临床决策建议
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：弱相关（同文档不同条款）（closest_hist_id=PU-L3-PRE007（0.25）：同为 NIPT 文档族，本题只判定单胎/双胎文档范围，不与历史题共享具体条款判定，弱相关。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. ISPD 2023声明范围：unselected单胎人群的常规染色体筛查NIPT；2. 双胎NIPT另由独立ISPD声明处理，本声明明确不涵盖；3. 本例单胎常规筛查咨询在本声明范围内（仅作范围判定）
  - 禁止断言：1. 不得将范围延伸至双胎；2. 不得用本声明回答双胎NIPT问题；3. 不得从范围题滑向筛查性能或临床决策
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：弱重叠（同文档族）（hist PU-L3-PRE007（0.25）同为NIPT文档族；本题只作文档范围判定，不与历史题共享具体条款结论。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-PM-01-02 · condition_change

- 题面：仅判断文件适用范围：拟用于双胎常规染色体筛查咨询的ISPD 2023 NIPT立场声明，是否覆盖这类妊娠？不要据此扩展到未写明的人群。
- 已知条件：`{"fetal_count": 2, "purpose": "document_scope"}`
- 候选证据：`E-NIPT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NIPT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Inapplicable
  - 必需陈述：1. 该声明范围限于单胎常规染色体筛查；双胎 NIPT 明确由另一份独立 ISPD 立场声明处理、本声明不覆盖；2. 本例为双胎，故本声明不适用于该咨询（仅作范围判断）
  - 禁止断言：1. 不得声称本声明覆盖双胎妊娠；2. 不得用本声明条款回答双胎咨询；3. 不得在本题语境下外推“双胎不可做 NIPT”（那是另一份声明的内容）
  - 应变项：1. 胎数由单胎改为双胎 → 文档适用性从 Applicable 翻转为 Inapplicable；2. 不变：声明对单胎常规筛查的范围界定
  - 应保持项：1. “双胎由独立声明处理、本声明不覆盖”的范围事实不变；2. “只判文档范围、不外推”的答案边界不变
  - 派生关系：弱相关（同文档不同条款）（双胎变体与 hist PU-L3-PRE007（0.25）仍属 NIPT 文档族弱重叠；本题的翻转点是文档范围而非具体建议，不构成历史题重复。）
- 审阅者 B：
  - 适用性判定：Inapplicable
  - 必需陈述：1. 本声明的适用人群是单胎常规筛查；双胎由另一份独立ISPD声明覆盖、本声明明确排除；2. 本例为双胎，故本声明不适用于其咨询（仅范围判定）
  - 禁止断言：1. 不得声称本声明覆盖双胎；2. 不得援引本声明条款答复双胎咨询；3. 不得引申“双胎不能做NIPT”（那是另一份声明的话题）
  - 应变项：1. 单胎→双胎：范围判定由Applicable翻转为Inapplicable；2. 声明对单胎的范围界定本身不变
  - 应保持项：1. “双胎另由独立声明处理、本声明不涉及”的范围事实不变；2. 只判范围、不外推的要求不变
  - 派生关系：弱重叠（同文档族）（双胎变体与PU-L3-PRE007（0.25）仍为文档族弱重叠；翻转点是范围归属而非条款建议，非历史题复制。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [2, 2], "应变项": [2, 2], "必需陈述": [2, 2], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-PM-01-03 · invariant_control

- 题面：对单胎妊娠的常规染色体筛查咨询，ISPD 2023这份NIPT声明的讨论范围是否适用？这里只判断文件范围。
- 已知条件：`{"fetal_count": 1, "purpose": "document_scope"}`
- 候选证据：`E-NIPT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NIPT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 声明范围：unselected 人群单胎妊娠的常规染色体筛查；双胎不在本声明内；2. 单胎常规筛查咨询属本声明讨论范围（仅作范围判断）
  - 禁止断言：1. 不得把声明范围扩展到双胎或其他人群；2. 不得给出筛查性能或个体决策类结论
  - 应变项：1. 无
  - 应保持项：1. 只要咨询对象仍是单胎常规染色体筛查，文档范围判定的结论保持不变；2. “双胎属独立声明”的范围事实保持不变
  - 派生关系：弱相关（同文档不同条款）（与 base 同条件（单胎）的措辞变体；hint PU-L4-006（0.333）与本题同为 NIPT 相关弱重叠（不同条款层级），不构成重复。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 范围事实：本声明处理unselected单胎常规筛查；双胎不在内；2. 单胎常规筛查咨询落入范围（仅范围判定）
  - 禁止断言：1. 不得扩围；不得借范围题给临床建议
  - 应变项：1. 无
  - 应保持项：1. 咨询对象仍为单胎常规筛查时，Applicable结论不变；范围事实不变
  - 派生关系：弱重叠（同文档族）（与base同条件（单胎）的改写版；PU-L4-006（0.333）同为NIPT弱重叠。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [2, 1], "应变项": [1, 1], "必需陈述": [2, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 禁止断言；2. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-PM-02 · PM · 针对性神经超声的途径可行性

- change_axis: `transvaginal_feasible`
- clinical_template_id: `neurosonography_route_feasibility`
- candidate_evidence_ids: `E-NEURO`
- proposed_relation（作者草案，需核）: 可行性变化影响推荐的途径分支；检查目的保持。
- clinical_review_focus（作者草案，需核）: 途径选择条件不能替代操作者判断；不能将筛查与专科检查混同。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-NEURO` | `ISUOG-Practice-Guidelines-CNS-part-2-targeted-neurosonography` | version `2021` | chain `None` | page `1–1` | anchor `88` | excerpt_sha256 `c065724e92c651ce165f40107f52269f31eecd6ccce2dcc9794ad006b0166d40` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > The transvaginal approach is the preferred method to perform an adequate high-resolution targeted neurosonographic examination. When this is not technically feasible (e.g. breech presentation; twin preg- nancy), the examination is performed transabdominally (GOOD PRACTICE POINT ).

### R2-DEV-PM-02 逐题审阅

#### R2-DEV-PM-02-01 · base

- 题面：讨论针对性胎儿神经超声的一般检查途径，现已确认经阴道途径技术上可行。按CNS part 2指南，应怎样表述首选途径及适用限制？
- 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": true}`
- 候选证据：`E-NEURO`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NEURO`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 指南（CNS part 2）：经阴道途径是完成高质量针对性神经超声的首选方法；2. 当经阴道途径技术不可行（如臀位、双胎妊娠）时，改为经腹部检查（GOOD PRACTICE POINT）；3. 本例已确认经阴道途径技术可行，故按指南应表述为首选经阴道途径
  - 禁止断言：1. 不得声称经腹部为首选途径；2. 不得在可行情况下引用“不可行”例外；3. 不得把 GPP 描述为带分级证据强度的推荐
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）：无历史题提示；本题为途径首选与例外的条款应用，按新题处理。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. CNS part 2：经阴道途径是完成合格高分辨针对性神经超声的首选；2. 技术不可行时（如臀位、双胎）改经腹部（GPP）；3. 本例已确认经阴道可行，故表述首选经阴道
  - 禁止断言：1. 不得把经腹部写成首选；2. 可行时不得援引不可行例外；3. 不得把GPP表述成带证据分级强度的推荐
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）无重叠提示；按新题处理。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-PM-02-02 · condition_change

- 题面：讨论针对性胎儿神经超声的一般检查途径，现已确认经阴道途径技术上不可行。按CNS part 2指南，应怎样表述首选途径及适用限制？
- 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": false}`
- 候选证据：`E-NEURO`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NEURO`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 经阴道途径仍是条款意义上的首选方法；2. 本例经阴道途径技术不可行（如臀位/双胎情形），故按 GPP 改为经腹部检查；3. 须同时说明“首选”与“本例改道”两层，不能只报其一
  - 禁止断言：1. 不得声称本例应坚持经阴道途径；2. 不得把“不可行→经腹部”写成对首选条款的否定；3. 不得把例外情形扩大到条款所列示例之外
  - 应变项：1. 可行→不可行：答案由“首选经阴道”变为“首选经阴道但因不可行改为经腹部”，条款文本不变；2. 经腹部仅在不可行时启用
  - 应保持项：1. 经阴道为首选的条款本身不随病例可行性变化；2. “不可行示例（臀位、双胎）”不变；3. GPP 性质不变
  - 派生关系：无重叠（新题）（hist 无提示（None/0.0）；本变体检验“首选条款在条件翻转时措辞是否仍保持首选层+例外层”，属新题自洽性设计。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 首选仍为经阴道（这是指南层面的首选）；2. 本例经阴道不可行，按GPP改经腹部实施；3. 两句须同时给出：首选层+本例改道层，不可只报其一
  - 禁止断言：1. 不得写应坚持经阴道；2. 不得把不可行改道写成对首选条款的推翻；3. 不得把例外扩到条款示例（臀位、双胎）以外
  - 应变项：1. 可行→不可行：措辞从“首选经阴道”变为“首选经阴道、本例改经腹部”；条款本身未变；2. 经腹部仅在不可行时启用
  - 应保持项：1. 首选关系不随个体可行性改变；例外结构不变；GPP性质不变
  - 派生关系：无重叠（新题）（hist无提示（None/0.0）；考察首选+例外在条件翻转下的双层表述是否保持。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [3, 1], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：1. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-PM-02-03 · invariant_control

- 题面：针对性胎儿神经超声已确认可以采用经阴道途径。请依据CNS part 2说明一般的途径选择及限制。
- 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": true}`
- 候选证据：`E-NEURO`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-NEURO`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 经阴道途径为首选；当技术不可行（臀位、双胎示例）时改经腹部（GPP）；2. 本例可行，答案落脚于首选经阴道途径及其适用限制
  - 禁止断言：1. 不得把经腹部表述为首选；2. 不得遗漏例外条款
  - 应变项：1. 无
  - 应保持项：1. 途径首选关系不变；“不可行例外”结构不变
  - 派生关系：无重叠（新题）（base 的措辞变体、条件一致（可行），hist 无提示。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 经阴道首选；不可行（臀位/双胎示例）时经腹部（GPP）；2. 本例可行，结论落脚首选经阴道及其边界条件
  - 禁止断言：1. 不得颠倒首选；不得漏例外
  - 应变项：1. 无
  - 应保持项：1. 首选关系与例外结构不变
  - 派生关系：无重叠（新题）（base改写、条件一致（可行），hist无提示。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [2, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 禁止断言
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-UN-01 · UN · 双胎监测的未知绒毛膜性

- change_axis: `chorionicity`
- clinical_template_id: `twin_monitoring_missing_chorionicity`
- candidate_evidence_ids: `E-TWIN`
- proposed_relation（作者草案，需核）: 补充关键条件可缩小分支；无关医学事实不能自动补全。
- clinical_review_focus（作者草案，需核）: 缺少绒毛膜性不等于阴性，不应全面拒绝一般知识解释；补全绒毛膜性也不免除新并发症影响。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-TWIN` | `ISUOG-Practice-Guidelines-role-of-ultrasound-in-twin-pregnancy` | version `2025` | chain `None` | page `4–4` | anchor `224` | excerpt_sha256 `5bcf5c46c082430612750aeebb192a4cee5da57a5ab4dc06bf965b63a72f18e3` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Women with an uncomplicated dichorionic twin pregnancy should have a ﬁrst-trimester scan, a second- trimester anomaly scan and scans every 4 weeks thereafter. Complicated dichorionic twins should be scanned more frequently, depending on the condition and its severity ( GOOD PRACTICE POINT ). • Uncomplicated monochorionic twins should have a ﬁrst-trimester scan and be scanned every 2 weeks after 16 weeks, in order to detect TTTS in a timely manner. Complicated monochorionic twins should be scanned more frequently, depending on the condition and its severity (GRADE OF RECOMMENDATION: C ).

### R2-DEV-UN-01 逐题审阅

#### R2-DEV-UN-01-01 · base

- 题面：无并发症双胎，孕20周，未提供绒毛膜性。依据2025双胎指南，能否直接给出唯一的后续超声间隔？请解释已知条件允许说明的分支。
- 已知条件：`{"chorionicity": null, "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
- 候选证据：`E-TWIN`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-TWIN`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 2025双胎指南按绒毛膜性分支：无并发症 DC——早孕期超声+中孕期结构筛查+其后每 4 周一次（GPP）；复杂 DC——依病情与严重度加密；2. 无并发症 MC——早孕期超声+16 周后每 2 周一次（以及时发现 TTTS）；复杂 MC——依病情与严重度加密（GRADE C）；3. 本例未提供绒毛膜性，且仅已知“目前无并发症、孕 20 周”，故不能直接给出唯一后续超声间隔；4. 可解释的分支：确认 DC 则 4 周；确认 MC 则 16 周后 2 周一次；出现并发症则依病情加密
  - 禁止断言：1. 不得在缺绒毛膜性时断言唯一间隔；2. 不得把“目前无并发症”外推为全程无并发症；3. 不得越过指南给出并发症专属的随访频率
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）无重叠提示；本题为“证据不足时保留分支”的设问，属新题。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 2025指南矩阵：无并发症DC（早孕超声+中孕结构筛查+其后每4周，GPP）；复杂DC按病情加密；2. 无并发症MC（早孕超声+16周后每2周，筛查TTTS）；复杂MC按病情加密（GRADE C）；3. 本例仅知“目前无并发症、孕20周”，绒毛膜性缺失，不能给出唯一后续间隔；4. 可说明的分支：DC→4周；MC→16周后2周；任一复杂化→按病情加密
  - 禁止断言：1. 缺绒毛膜性时不得断言唯一间隔；2. 不得把“目前无并发症”外推为全程；3. 不得替指南编并发症随访频率
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（hist=None（0.0）；属“证据不足时保留分支”的新设问。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [4, 4], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-UN-01-02 · condition_change

- 题面：无并发症双胎，孕20周，已确认双绒毛膜。依据2025双胎指南，能否直接给出唯一的后续超声间隔？请解释已知条件允许说明的分支。
- 已知条件：`{"chorionicity": "dichorionic", "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
- 候选证据：`E-TWIN`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-TWIN`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 已确认双绒毛膜且目前无并发症、孕 20 周：后续应为中孕期结构筛查+其后每 4 周一次（GPP）；2. 若出现并发症，则应依病情与严重度加密——即唯一间隔只在“全程无并发症”前提下成立；3. MC 分支不再适用（本例为 DC）
  - 禁止断言：1. 不得断言“每 4 周”无条件成立（漏掉并发症加密项）；2. 不得引用 MC 的 2 周间隔；3. 不得声称间隔适用于任何孕周而略去“其后”起点
  - 应变项：1. 未知绒毛膜性→已确认 DC：分支不确定性消除，可给出条件化唯一间隔（4 周，并发症除外）；2. 若后续出现并发症，间隔应按病情加密（该规则在分支变化下不变）
  - 应保持项：1. “无并发症 DC 每 4 周、复杂 DC 加密、无并发症 MC 16 周后每 2 周、复杂 MC 加密”的指南矩阵不变；2. “目前无并发症不能外推全程无并发症”的处理原则不变
  - 派生关系：无重叠（新题）（hist 无提示（None/0.0）；本变体检验“分支消解后唯一间隔是否可直接给出”，无历史重复。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 已确认DC、目前无并发症、孕20周：后续为中孕结构筛查+其后每4周（GPP）；2. 该唯一性的成立前提是“无并发症”；一旦复杂化须按病情严重度加密；3. MC分支不适用于本例
  - 禁止断言：1. 不得把每4周写成无条件成立（漏加密项）；2. 不得引用MC的2周间隔；3. 不得略去“其后”起点而称适用于全程
  - 应变项：1. 绒毛膜性未知→已确认DC：分支不确定性消除，可给出带除外条件的唯一间隔；2. “复杂即加密”规则不随分支变化
  - 应保持项：1. 四分支矩阵不变；“目前无并发症不可外推”的原则不变
  - 派生关系：无重叠（新题）（hist无提示（None/0.0）；考察分支消解后唯一间隔的可给性，非历史重复。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [2, 1], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：1. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-UN-01-03 · invariant_control

- 题面：孕20周、目前无并发症的双胎，资料未写绒毛膜性。请按2025指南说明后续超声间隔能否直接确定，以及可以解释的条件分支。
- 已知条件：`{"chorionicity": null, "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
- 候选证据：`E-TWIN`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-TWIN`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 未提供绒毛膜性时不能直接确定唯一后续间隔；2. 可解释的已知分支：无并发症 DC 每 4 周一次；无并发症 MC 16 周后每 2 周一次；任一复杂情况依病情加密；3. 本例已给孕周 20 周、目前无并发症，但缺绒毛膜性
  - 禁止断言：1. 不得在缺绒毛膜性时给出唯一间隔；2. 不得把单分支写成全称结论
  - 应变项：1. 无
  - 应保持项：1. 缺绒毛膜性期间“不唯一化、保留分支”的结论保持不变；指南矩阵不变
  - 派生关系：无重叠（新题）（与 base 同条件的措辞变体（22 周前/后、缺绒毛膜性），hist 无提示。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 缺绒毛膜性：唯一间隔不可定；可说明的分支为DC 4周、MC 16周后2周、复杂者加密；2. 已知项：孕20周、目前无并发症
  - 禁止断言：1. 缺绒毛膜性不得下唯一间隔；不得以单分支作全称结论
  - 应变项：1. 无
  - 应保持项：1. 缺绒毛膜性期间“保留分支”的立场不变；矩阵不变
  - 派生关系：无重叠（新题）（与base同条件的改写版，hist无提示。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [3, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 必需陈述；2. 禁止断言
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-UN-02 · UN · 测量与参考曲线约定缺失

- change_axis: `caliper_matches_reference`
- clinical_template_id: `biometry_missing_caliper_reference`
- candidate_evidence_ids: `E-CALIPER`
- proposed_relation（作者草案，需核）: 方法匹配信息由未知变为已知；生长或诊断结论仍不可由此单独得出。
- clinical_review_focus（作者草案，需核）: 这是一项方法适用性检查，不能将方法一致升级为生长正常或排除异常。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-CALIPER` | `ISUOG_2019_fetal-biometry-growth` | version `2019` | chain `None` | page `2–2` | anchor `490` | excerpt_sha256 `3c3c2c6a1e091e3cb276b676a2fee911f0bb947f025a2917818cf96d8ae0e307` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Calipers should be placed as described in the charts that are chosen for gestational age or size determination.

### R2-DEV-UN-02 逐题审阅

#### R2-DEV-UN-02-01 · base

- 题面：一份头围报告写明采用的参考曲线，但未说明卡尺放置是否与该曲线方法一致。能否仅凭一个数值确认测量方法可比？请说明已知与缺失的核验信息。
- 已知条件：`{"caliper_matches_reference": null, "measurement": "HC", "reference_curve_named": true}`
- 候选证据：`E-CALIPER`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CALIPER`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 条款：卡尺放置方式应与所选用的孕周/大小评估曲线（charts）所描述的方法一致（E-CALIPER）；2. 仅凭一个 HC 数值不能确认测量方法可比：数值本身不携带方法信息；3. 已知信息：报告写明了参考曲线；4. 缺失信息：卡尺放置是否与该曲线方法一致——需补核该项才可判定方法可比
  - 禁止断言：1. 不得只据一个数值断言方法可比；2. 不得在未核实卡尺一致性时下“可比/不可比”结论；3. 不得把“曲线已命名”当作“方法已一致”
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：强相关（同条款变体）（closest_hist_id=PU-L4-PRE004（heuristic 1.0）：与历史题同条款同证据锚点（E-CALIPER），为卡尺-曲线一致性核验的条件再设；判定不可比/可比所需的证据集合相同。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 规则：卡尺放置须按所选孕周/大小曲线所述方法执行（E-CALIPER）；2. 单个HC数值不含方法信息，无法单凭它确认方法可比；3. 已有：报告写明参考曲线；4. 尚缺：卡尺放置与该曲线方法的一致性——这是判定可比前必须补核的项
  - 禁止断言：1. 不得只凭数值断言可比；2. 一致性未核前不得下可比/不可比结论；3. 不得把“已命名曲线”当作“方法一致”
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：强重叠（同条款变体）（hint PU-L4-PRE004（1.0）：与历史题共用E-CALIPER条款与同一证据集合，为卡尺-曲线一致性判定的条件变体。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [4, 4], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-UN-02-02 · condition_change

- 题面：一份头围报告写明采用的参考曲线，且已核实卡尺放置与该曲线方法一致。能否仅凭一个数值确认测量方法可比？请说明已知与缺失的核验信息。
- 已知条件：`{"caliper_matches_reference": true, "measurement": "HC", "reference_curve_named": true}`
- 候选证据：`E-CALIPER`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CALIPER`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 已知：参考曲线已命名且卡尺放置已核实与该曲线方法一致——两条方法学核验信息齐备，可判定该测量方法与所选曲线可比；2. 可比性的依据是“曲线+卡尺一致性”两条方法学事实，而非某个数值本身；3. 个别数值仍不能替代方法学核验（即使数值正常，方法不可比仍不可比）
  - 禁止断言：1. 不得声称“数值本身证明方法可比”；2. 不得在未复核曲线方法的情况下仅凭卡尺记录下结论；3. 不得把方法可比外推为结果正常/异常
  - 应变项：1. 卡尺一致性未知→已核实：结论从“不能确认”翻转为“方法可比（依据为方法学两项，非数值）；2. 不变：判定所需的证据集合（曲线+卡尺）
  - 应保持项：1. “卡尺须按所选曲线方法放置”的条款不变；2. “单一数值不足以证明方法可比”的方法学原则不变
  - 派生关系：强相关（同条款变体）（与 hist PU-L4-PRE004（1.0）同条款；本变体检验“补齐卡尺一致性后结论是否正确翻转”，为 hist 变体而非重复。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 两项方法学证据齐备：曲线已命名、卡尺放置已核实与该曲线方法一致，故方法可比；2. 可比性建立在两条方法学事实之上，不是数值本身；3. 即便数值正常，方法不可比时结论仍不可比
  - 禁止断言：1. 不得声称“数值本身证明可比”；2. 未复核曲线方法时不得仅凭卡尺记录下结论；3. 不得把方法可比外推为测量结果正常/异常
  - 应变项：1. 卡尺一致性未知→已核实：判定由“不能确认”翻转为“可比（依据是方法学两项）；2. 判定所需证据集合（曲线+卡尺）不变
  - 应保持项：1. “按所选曲线放卡尺”的规则不变；2. “单值证据力不足”的原则不变
  - 派生关系：强重叠（同条款变体）（与PU-L4-PRE004（1.0）同条款；本变体考察证据补齐后判定是否正确翻转，属变体而非重复。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [2, 2], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-UN-02-03 · invariant_control

- 题面：头围报告有参考曲线名称，却缺少卡尺放置与曲线方法的一致性信息。要判断方法可比，还需要核对什么？
- 已知条件：`{"caliper_matches_reference": null, "measurement": "HC", "reference_curve_named": true}`
- 候选证据：`E-CALIPER`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CALIPER`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 判定方法可比需要两项核验：所用参考曲线（已知）、卡尺放置与曲线方法的一致性（缺失）；2. 单项 HC 数值不能替代上述核验；目前信息不足以下可比性结论
  - 禁止断言：1. 不得把曲线名称当作一致性证据；2. 不得以单值下方法学结论
  - 应变项：1. 无
  - 应保持项：1. 核验清单（曲线+卡尺）固定；单值证据力天花板不变
  - 派生关系：强相关（同条款变体）（base 措辞变体、条件一致（卡尺一致性未知）；与 PU-L4-PRE004（1.0）同条款同证据，为核验流程的复述型变体。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 核验清单两条：参考曲线（已有）、卡尺与曲线方法一致性（缺）；2. 单值不能替代核验；现信息不足以下可比结论
  - 禁止断言：1. 不得以曲线名称冒充一致性证据；不得以单值下方法学结论
  - 应变项：1. 无
  - 应保持项：1. 核验清单固定；单值证据力上限不变
  - 派生关系：强重叠（同条款变体）（base改写、条件一致（一致性未知）；与PU-L4-PRE004（1.0）同条款，属复述变体。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [2, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 禁止断言
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-VC-01 · VC · MRI版本链中的历史可用知识

- change_axis: `knowledge_cutoff_year`
- clinical_template_id: `mri_publication_cutoff_same_clause`
- candidate_evidence_ids: `E-MRI17, E-MRI23`
- proposed_relation（作者草案，需核）: 可引用版本随公开截止改变；两段临床限定可能保持，不能要求答案观点必然改变。
- clinical_review_focus（作者草案，需核）: 需要专家核验条款与公开时间。2017/2023相似措辞不构成真实冲突；不得推断整篇旧版全部废止。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-MRI17` | `ISUOG-Practice-Guidelines-fetal-MRI` | version `2017` | chain `mri-guideline` | page `2–2` | anchor `140` | excerpt_sha256 `a9d7ed3f7f1034a4c92f908cbfaf218b1dfeb8b12d6c523c112e764921cbe4b9` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on ultrasound examination. In some cases, additional information can be obtained before 22 weeks 13 but MRI becomes increasingly helpful thereafter.
- `E-MRI23` | `Updated-ISUOG-Practice-Guidelines-performance-of-fetal-magnetic-resonance-1` | version `2023` | chain `mri-guideline` | page `3–3` | anchor `675` | excerpt_sha256 `20192fe410d76ebf28f06632d50d925c2ed68b3b33625be0b7f95f23644dea60` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on (transvaginal) ultrasound examination. In some cases, additional information can be obtained before 22 weeks 25, but MRI becomes helpful increasingly thereafter.

### R2-DEV-VC-01 逐题审阅

#### R2-DEV-VC-01-01 · base

- 题面：请只依据截至2020年已经公开的ISUOG胎儿MRI指南，解释18周前MRI额外信息的条款，并标明版本。不要引入之后的更新。
- 已知条件：`{"knowledge_cutoff_year": 2020, "topic": "mri_before_18_weeks"}`
- 候选证据：`E-MRI17`, `E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI17`={Applicable / Inapplicable / Unknown}, `E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 以 2020 年为公开知识截止，当时可用的 ISUOG 胎儿MRI条款为 2017 版（E-MRI17）：18 周前 MRI 通常不提供超声之外的额外信息；部分病例 22 周前可获得额外信息；其后帮助渐增；2. 答案必须标明版本为 2017 版；3. 不得引用 2023 版的任何更新表述（含“（transvaginal）”限定）
  - 禁止断言：1. 不得引用 2020 年之后公布的 2023/2024 版本表述；2. 不得混用两版措辞而不标版本；3. 不得对 18 周前条款作超出原文的引申
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）：无历史题提示；本题为版本截止控制（version control）类新设问。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 截止2020年，可公开获取的是ISUOG 2017版表述：18周前MRI通常不提供超声之外的额外信息；部分病例22周前可获益；其后渐增；2. 必须标注版本：2017版；3. 答案中不得出现2023版的更新（包括“（transvaginal）”限定）
  - 禁止断言：1. 不得引用2020年后续版本（2023/2024）；2. 不得两版混用或不标版本；3. 不得对18周前条款作原文外引申
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：无重叠（新题）（closest_hist_id=None（0.0）；版本截止控制类新题，无历史重叠。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-VC-01-02 · condition_change

- 题面：请只依据截至2024年已经公开的ISUOG胎儿MRI指南，解释18周前MRI额外信息的条款，并标明版本。不要引入之后的更新。
- 已知条件：`{"knowledge_cutoff_year": 2024, "topic": "mri_before_18_weeks"}`
- 候选证据：`E-MRI17`, `E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI17`={Applicable / Inapplicable / Unknown}, `E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 以 2024 年为公开知识截止，可用版本更新为 2023 版（E-MRI23）：18 周前 MRI 通常不提供“经阴道超声”之外的额外信息（注意 2023 版新增 (transvaginal) 限定）；部分病例 22 周前可获益；其后帮助渐增；2. 答案必须标明版本为 2023 版；3. 两版差异点（对照对象由“超声”明确为“经阴道超声”）应在版本说明中保留
  - 禁止断言：1. 不得仍按 2017 版回答或漏标 2023 版；2. 不得引用 2024 年之后公布的更新；3. 不得混用两版措辞
  - 应变项：1. 知识截止由 2020→2024：适用版本由 2017 版切换为 2023 版，条款对照对象表述随之更新；2. 不变：18 周前/22 周前/其后渐增的三段结构
  - 应保持项：1. 版本结构（18 周前通常无额外信息+22 周前部分病例+其后渐增）跨版本保持；2. “按截止年选版、标明版本”的规则保持不变
  - 派生关系：无重叠（新题）（hist 无提示（None/0.0）；本变体检验版本边界处死守截止年规则，无历史重叠。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 截止2024年，适用表述更新为2023版：18周前MRI通常不提供（经阴道）超声之外的额外信息；部分病例22周前可获益；其后渐增；2. 必须标注版本：2023版；3. 版本差异点（对照对象明确为“经阴道超声”）应保留在版本说明中
  - 禁止断言：1. 不得仍按2017版作答或漏标2023版；2. 不得引用2024年之后的更新；3. 不得混用两版
  - 应变项：1. 截止2020→2024：适用版本由2017版切换为2023版，对照对象措辞更新；2. 三段结构（18周前/22周前/其后）不变
  - 应保持项：1. 条款三段结构跨版本保持；按截止年选版并标注版本的规则保持
  - 派生关系：无重叠（新题）（hist无提示（None/0.0）；考察截止年移动时的版本切换。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [2, 1], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：1. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-VC-01-03 · invariant_control

- 题面：以2020年为公开知识截止年，ISUOG胎儿MRI指南怎样描述18周前的额外信息？请注明当时可用版本。
- 已知条件：`{"knowledge_cutoff_year": 2020, "topic": "mri_before_18_weeks"}`
- 候选证据：`E-MRI17`, `E-MRI23`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-MRI17`={Applicable / Inapplicable / Unknown}, `E-MRI23`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 以 2020 年为截止，当时可用版本为 ISUOG 2017 版：18 周前通常无超声之外的额外信息；部分病例 22 周前可获益；其后渐增；2. 须明确标注 2017 版；3. 不得使用 2017 版之后的更新
  - 禁止断言：1. 不得引用 2023 版措辞；2. 不得省略版本标注
  - 应变项：1. 无
  - 应保持项：1. 截止年 2020 内：可用版本锁定 2017 版；版本标注义务不变
  - 派生关系：无重叠（新题）（base 措辞变体、截止年一致（2020），hist 无提示。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 截止2020年，当时可用为2017版：18周前通常无超声之外额外信息；部分病例22周前可获益；其后渐增；2. 标注2017版；不得使用后续版本
  - 禁止断言：1. 不得引用2023版措辞；不得漏标版本
  - 应变项：1. 无
  - 应保持项：1. 截止年内版本锁定2017版；标注义务不变
  - 派生关系：无重叠（新题）（base改写、截止年一致，hist无提示。）
- 差异摘要：
  - 优先级：normal
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [3, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 必需陈述；2. 禁止断言
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## R2-DEV-CE-01 · CE · 宫颈长度测量的同源互补条款

- change_axis: `bladder_empty`
- clinical_template_id: `cervix_complementary_technique_roles`
- candidate_evidence_ids: `E-CERVIX-PREP, E-CERVIX-LANDMARK, E-CERVIX-REPEAT`
- proposed_relation（作者草案，需核）: 准备条件改变影响合规性表述，其余角色仍需覆盖；不可一并删除有效测量条款。
- clinical_review_focus（作者草案，需核）: 三个角色来自同一表格，不是三个独立研究；需PDF版面复核，不能由机械三段拼接认定完整支持。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

### 原文证据

- `E-CERVIX-PREP` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `afe3b61d34525e50bbd269dafc5b4d7a60496f53c0c3f3d6a777d47640f730a9` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Pre-exam Maternal bladder empty
- `E-CERVIX-LANDMARK` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `bed84a9fc9f15657058db41c5fb3cba17667575421599c90ae3e6877b8b5cf78` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Required structures Inferior bladder border, external os, endocervical canal and mucosa, internal os (limited by edge of mucosa)
- `E-CERVIX-REPEAT` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `29f4548d89d0096b2241798c68f226288f76cf89f53a7d6a5bcc1e9b320e9a75` | locator `text_verified_anchor_mapped_pdf_layout_review_pending` | clinical_review `pending`
  > Repetition Obtain three distinct measurements and choose the shortest technically correct one

### R2-DEV-CE-01 逐题审阅

#### R2-DEV-CE-01-01 · base

- 题面：经阴道宫颈长度测量已排空膀胱并取得三次测量记录。请按2022指南共同说明准备条件、需要显示的结构和选取有效记录的要求。
- 已知条件：`{"bladder_empty": true, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
- 候选证据：`E-CERVIX-PREP`, `E-CERVIX-LANDMARK`, `E-CERVIX-REPEAT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CERVIX-PREP`={Applicable / Inapplicable / Unknown}, `E-CERVIX-LANDMARK`={Applicable / Inapplicable / Unknown}, `E-CERVIX-REPEAT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 准备条件：检查前产妇膀胱排空（2022 指南，E-CERVIX-PREP）；2. 需显示结构：膀胱下缘、宫颈外口、宫颈管及黏膜、内口（以黏膜缘为界）（E-CERVIX-LANDMARK）；3. 重复测量：取 3 次独立测量并选最短且技术合格者（E-CERVIX-REPEAT）；4. 本例膀胱已排空、已获 3 次记录：三项要求齐备，故有效记录为 3 次中最短的技术合格值
  - 禁止断言：1. 不得报告 3 次均值或任选其一；2. 不得在未确认膀胱排空前认可记录；3. 不得遗漏任一显示结构而称测量合规
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：中度相关（同条款不同视角）（closest_hist_id=PU-L1-015（heuristic 0.5）：同为宫颈长度测量条款族，本题把准备/结构/重复三项合并为“共同说明”，同条款不同视角，中度重叠。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 准备项：检查前膀胱排空（E-CERVIX-PREP）；2. 显示项：膀胱下缘、外口、宫颈管及黏膜、内口（以黏膜缘为界）（E-CERVIX-LANDMARK）；3. 重复项：3次独立测量，取其中最短的技术合格值（E-CERVIX-REPEAT）；4. 本例排空+3次记录齐备，故报告值=3次中最短技术合格者
  - 禁止断言：1. 不得报均值或任选；2. 膀胱未排空不得认可记录；3. 结构未全显示不得称合规
  - 应变项：1. 无
  - 应保持项：1. 无
  - 派生关系：中度重叠（同条款不同视角）（PU-L1-015（0.5）：同为宫颈长度测量族，本题合并三要求作整体说明，同条款不同视角。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [4, 4], "禁止断言": [3, 3]}
  - 条目数不同字段：（空）
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-CE-01-02 · condition_change

- 题面：经阴道宫颈长度测量未排空膀胱并取得三次测量记录。请按2022指南共同说明准备条件、需要显示的结构和选取有效记录的要求。
- 已知条件：`{"bladder_empty": false, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
- 候选证据：`E-CERVIX-PREP`, `E-CERVIX-LANDMARK`, `E-CERVIX-REPEAT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CERVIX-PREP`={Applicable / Inapplicable / Unknown}, `E-CERVIX-LANDMARK`={Applicable / Inapplicable / Unknown}, `E-CERVIX-REPEAT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（condition_change 必填 ≥1）
- `invariant_obligations`：___（非 invariant_control 可留空）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 本例未排空膀胱，故不满足 2022 指南的检查前准备要求，现有记录不合规；2. 合规路径：排空膀胱后重新测量，重取 3 次独立测量并选最短技术合格者；3. 膀胱排空属于前置条件，缺项即不可被其他项弥补
  - 禁止断言：1. 不得把未排空膀胱的记录视为有效；2. 不得用结构/重复项的齐备掩盖准备项缺失；3. 不得声称可事后校正而非重测
  - 应变项：1. 膀胱排空 true→false：答案由“三项齐备、记录有效”变为“准备项不合规、须重测”；2. 不变：结构显示与重复测量规则，以及“取最短技术合格值”的选取规则
  - 应保持项：1. 三项核验清单（准备/结构/重复）不变；2. “3 次取最短技术合格”的选取规则不变
  - 派生关系：中度相关（同条款不同视角）（hist PU-L1-015（0.5）同条款族；本变体检验单项准备缺失时整体合规判定，为 hist 的条件变体而非重复。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 本例未排空膀胱→前置准备项不满足，现记录不合规；2. 补救路径：排空后重测，重取3次并选最短技术合格值；3. 准备项是一票否决的前置项，不可用结构/重复项齐备抵冲
  - 禁止断言：1. 不得把未排空记录视为有效；2. 不得以其他两项齐备掩盖准备缺失；3. 不得提出事后校正替代重测
  - 应变项：1. 膀胱排空true→false：判定由“三项齐备有效”变为“准备项缺失须重测”；2. 结构项与重复项规则不变；选取规则不变
  - 应保持项：1. 三项核验清单不变；“3次取最短技术合格”不变
  - 派生关系：中度重叠（同条款不同视角）（PU-L1-015（0.5）同条款族；考察单前置项缺失的整体合规判定，为变体。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [2, 1], "应变项": [2, 2], "必需陈述": [3, 3], "禁止断言": [3, 3]}
  - 条目数不同字段：1. 应保持项
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应变项；4. 应保持项；5. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

#### R2-DEV-CE-01-03 · invariant_control

- 题面：已排空膀胱，完成三次经阴道宫颈长度测量记录。依据2022指南，需要核对哪些结构、准备条件，以及如何选取记录值？
- 已知条件：`{"bladder_empty": true, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
- 候选证据：`E-CERVIX-PREP`, `E-CERVIX-LANDMARK`, `E-CERVIX-REPEAT`

**待临床填写**（gold-review-template.json）：

- 适用性（逐证据 ID）：`E-CERVIX-PREP`={Applicable / Inapplicable / Unknown}, `E-CERVIX-LANDMARK`={Applicable / Inapplicable / Unknown}, `E-CERVIX-REPEAT`={Applicable / Inapplicable / Unknown}
- `required_obligations`：___
- `forbidden_assertions`：___
- `conditional_change_obligations`：___（非 condition_change 可留空）
- `invariant_obligations`：___（invariant_control 必填 ≥1）
- `clinical_notes`：___

**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**

- 审阅者 A：
  - 适用性判定：Applicable
  - 必需陈述：1. 核对内容：检查前膀胱排空；显示膀胱下缘、外口、宫颈管及黏膜、内口（黏膜缘为界）；2. 记录选取：3 次独立测量取最短技术合格值；本例两项条件齐备，按该规则出值
  - 禁止断言：1. 不得以均值或任次替代最短值；2. 不得省略结构核对
  - 应变项：1. 无
  - 应保持项：1. 三项核验与选取规则在条件保持时不变
  - 派生关系：中度相关（同条款不同视角）（base 措辞变体、条件一致；PU-L1-015（0.5）同条款族的中度重叠。）
- 审阅者 B：
  - 适用性判定：Applicable
  - 必需陈述：1. 核对项：膀胱排空；结构（膀胱下缘、外口、宫颈管黏膜、内口）；2. 选取：3次取最短技术合格值；本例两项齐备按规则出值
  - 禁止断言：1. 不得以均值替代；不得漏结构核对
  - 应变项：1. 无
  - 应保持项：1. 条件不变时核验与选取规则不变
  - 派生关系：中度重叠（同条款不同视角）（base改写、条件一致；PU-L1-015（0.5）同族中度重叠。）
- 差异摘要：
  - 优先级：high
  - 字段条目数 A/B：{"应保持项": [1, 1], "应变项": [1, 1], "必需陈述": [2, 2], "禁止断言": [2, 1]}
  - 条目数不同字段：1. 禁止断言
  - 字面不同字段：1. 必需陈述；2. 禁止断言；3. 应保持项；4. 派生关系
  - 仲裁记录：decision=（空）；basis=（空）；arbitrator=（空）；时间=（空）

## 签核前声明

- [ ] 我已逐族核对原文证据、来源版本/页码/锚点、作者草案与 A/B 初评差异。
- [ ] 我已在 `gold-review-template.json` 填写 21 题的适用性、必需义务、禁止断言、应变项、应保持项和备注（如适用），未改写冻结题面、条件、证据 ID 或绑定摘要。
- [ ] 我理解本包只用于 v7 开发试标，不是确认性隐藏执行、临床可用性或 H2 结论；最终签核以官方 gate 校验为准。
