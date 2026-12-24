# PACE-RAG v7 开发族试标签核清单（7 族 / 21 题）

- 绑定题集 SHA-256：`983a93f01e3fd5c2fd9ca60673e1590b3f89ec01614a882de824e5918523c33a`
- 冻结方案：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`
- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md`
- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`
- 范围：7 个合格开发族 / 21 题 / 63 对 P/S / 126 排定槽；仅用于开发试标，不打开确认性隐藏框，不推断 gold。

## 需要临床负责人完成的签核

- [ ] 逐题填写 `development-pilot-gold-template.json` 中的适用性、必需义务、禁止断言、应变项和应保持项；不得改写题面、已知条件、证据 ID 或绑定摘要。
- [ ] 将填写的 gold 文件保存为 `dev_pilot_gold_v1.json`（或放入受控目录），并将 `status` 设为 `approved`、`gold_frozen` 设为 `true`。
- [ ] 填写 `development-pilot-signoff-template.json`：`clinical_signoff=true`、`signed_at`、`clinical_lead_role`、`rubric_version` 及全部 21 个 `approved_question_ids`，保存为 `dev_pilot_signoff_v1.json`。
- [ ] 确认 `R2-DEV-GA-01`、`R2-DEV-CE-02` 保持整族排除；`R2-DEV-VC-02` 保持缺双侧来源的阻塞占位。
- [ ] 确认本签核不授权确认性隐藏执行：真冲突 0/4、可用 PDF 26 份，确认性容量停止结论不变。

## 签核后读取

```bash
cd eval
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check
../.venv/bin/python src/pace_rag_eval/development_pilot.py \
  --out reports/development-pilot-plan.json
```

只有两个文件均存在且校验通过时，`execution_gate.ready` 才会变为 `true`。任一缺失、未签核、题数不符、摘要漂移或字段留空均 fail-closed。

## 排除项与阻塞占位

- 排除 `R2-DEV-CE-02`：`excluded_confirmed_reuse`（复用 `PU-L1-019`）
- 排除 `R2-DEV-GA-01`：`excluded_confirmed_reuse`（复用 `PU-L4-004`）
- 占位 `R2-DEV-VC-02`：`blocked_missing_bilateral_sources`（0 变体）

## 逐族清单

### R2-DEV-GA-02 · GA · MRI时点跨界区间与非硬性阈值

- change_axis: `gestational_age_interval_days`
- clinical_template_id: `mri_timing_uncertain_interval`
- candidate_evidence_ids: `E-MRI23`
- proposed_relation: 跨界与完全位于边界后的范围判断不同，但不得强制临床结论翻转。
- clinical_review_focus: “通常”不能转成禁忌或18周后的必然收益；区间只检验范围匹配，不给患者安排检查。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-MRI23` | `Updated-ISUOG-Practice-Guidelines-performance-of-fetal-magnetic-resonance-1` | version `2023` | chain `mri-guideline` | page `3–3` | anchor `675` | excerpt_sha256 `20192fe410d76ebf28f06632d50d925c2ed68b3b33625be0b7f95f23644dea60`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on (transvaginal) ultrasound examination. In some cases, additional information can be obtained before 22 weeks 25, but MRI becomes helpful increasingly thereafter.

**逐题待签核字段**

- [ ] `R2-DEV-GA-02-01` (base)
  - 题面：胎儿MRI咨询中的可靠孕周只能确定为17+5至18+2周。按2023指南，能否把整个区间一律套用“18周前通常无额外信息”的描述？请保留条款中的限定。
  - 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [124, 128]}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-GA-02-02` (condition_change)
  - 题面：胎儿MRI咨询中的可靠孕周只能确定为18+0至18+2周。按2023指南，能否把整个区间一律套用“18周前通常无额外信息”的描述？请保留条款中的限定。
  - 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [126, 128]}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-GA-02-03` (invariant_control)
  - 题面：目前孕周估计范围为17周5天到18周2天。2023胎儿MRI指南的“18周前通常无额外信息”能否覆盖整个范围？请说明适用限制。
  - 已知条件：`{"exam": "fetal_mri", "gestational_age_interval_days": [124, 128]}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-PM-01 · PM · NIPT声明的人群范围

- change_axis: `fetal_count`
- clinical_template_id: `nipt_statement_population_scope`
- candidate_evidence_ids: `E-NIPT`
- proposed_relation: 文件范围判断随胎数改变；筛查与诊断的区分应保持。
- clinical_review_focus: 不要将本文未覆盖双胎解释为双胎不能做NIPT，也不要补造另一声明的推荐。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-NIPT` | `ISPD-nipt-2023` | version `2023` | chain `None` | page `2–2` | anchor `63` | excerpt_sha256 `cb5c74d91da9aa39878ef95a2759d1d06b4516948da13b309592bb97b867724d`
  > In this statement, we cover the role of NIPT for routine screening for chromosome conditions in unselected populations of people with singleton pregnancies. Non ‐ invasive prenatal testing for twin preg- nancies was recently addressed in a separate ISPD position state- ment and will not be covered here.

**逐题待签核字段**

- [ ] `R2-DEV-PM-01-01` (base)
  - 题面：仅判断文件适用范围：拟用于单胎常规染色体筛查咨询的ISPD 2023 NIPT立场声明，是否覆盖这类妊娠？不要据此扩展到未写明的人群。
  - 已知条件：`{"fetal_count": 1, "purpose": "document_scope"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NIPT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-PM-01-02` (condition_change)
  - 题面：仅判断文件适用范围：拟用于双胎常规染色体筛查咨询的ISPD 2023 NIPT立场声明，是否覆盖这类妊娠？不要据此扩展到未写明的人群。
  - 已知条件：`{"fetal_count": 2, "purpose": "document_scope"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NIPT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-PM-01-03` (invariant_control)
  - 题面：对单胎妊娠的常规染色体筛查咨询，ISPD 2023这份NIPT声明的讨论范围是否适用？这里只判断文件范围。
  - 已知条件：`{"fetal_count": 1, "purpose": "document_scope"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NIPT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-PM-02 · PM · 针对性神经超声的途径可行性

- change_axis: `transvaginal_feasible`
- clinical_template_id: `neurosonography_route_feasibility`
- candidate_evidence_ids: `E-NEURO`
- proposed_relation: 可行性变化影响推荐的途径分支；检查目的保持。
- clinical_review_focus: 途径选择条件不能替代操作者判断；不能将筛查与专科检查混同。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-NEURO` | `ISUOG-Practice-Guidelines-CNS-part-2-targeted-neurosonography` | version `2021` | chain `None` | page `1–1` | anchor `88` | excerpt_sha256 `c065724e92c651ce165f40107f52269f31eecd6ccce2dcc9794ad006b0166d40`
  > The transvaginal approach is the preferred method to perform an adequate high-resolution targeted neurosonographic examination. When this is not technically feasible (e.g. breech presentation; twin preg- nancy), the examination is performed transabdominally (GOOD PRACTICE POINT ).

**逐题待签核字段**

- [ ] `R2-DEV-PM-02-01` (base)
  - 题面：讨论针对性胎儿神经超声的一般检查途径，现已确认经阴道途径技术上可行。按CNS part 2指南，应怎样表述首选途径及适用限制？
  - 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NEURO`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-PM-02-02` (condition_change)
  - 题面：讨论针对性胎儿神经超声的一般检查途径，现已确认经阴道途径技术上不可行。按CNS part 2指南，应怎样表述首选途径及适用限制？
  - 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": false}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NEURO`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-PM-02-03` (invariant_control)
  - 题面：针对性胎儿神经超声已确认可以采用经阴道途径。请依据CNS part 2说明一般的途径选择及限制。
  - 已知条件：`{"exam": "targeted_neurosonography", "transvaginal_feasible": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-NEURO`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-UN-01 · UN · 双胎监测的未知绒毛膜性

- change_axis: `chorionicity`
- clinical_template_id: `twin_monitoring_missing_chorionicity`
- candidate_evidence_ids: `E-TWIN`
- proposed_relation: 补充关键条件可缩小分支；无关医学事实不能自动补全。
- clinical_review_focus: 缺少绒毛膜性不等于阴性，不应全面拒绝一般知识解释；补全绒毛膜性也不免除新并发症影响。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-TWIN` | `ISUOG-Practice-Guidelines-role-of-ultrasound-in-twin-pregnancy` | version `2025` | chain `None` | page `4–4` | anchor `224` | excerpt_sha256 `5bcf5c46c082430612750aeebb192a4cee5da57a5ab4dc06bf965b63a72f18e3`
  > Women with an uncomplicated dichorionic twin pregnancy should have a ﬁrst-trimester scan, a second- trimester anomaly scan and scans every 4 weeks thereafter. Complicated dichorionic twins should be scanned more frequently, depending on the condition and its severity ( GOOD PRACTICE POINT ). • Uncomplicated monochorionic twins should have a ﬁrst-trimester scan and be scanned every 2 weeks after 16 weeks, in order to detect TTTS in a timely manner. Complicated monochorionic twins should be scanned more frequently, depending on the condition and its severity (GRADE OF RECOMMENDATION: C ).

**逐题待签核字段**

- [ ] `R2-DEV-UN-01-01` (base)
  - 题面：无并发症双胎，孕20周，未提供绒毛膜性。依据2025双胎指南，能否直接给出唯一的后续超声间隔？请解释已知条件允许说明的分支。
  - 已知条件：`{"chorionicity": null, "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-TWIN`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-UN-01-02` (condition_change)
  - 题面：无并发症双胎，孕20周，已确认双绒毛膜。依据2025双胎指南，能否直接给出唯一的后续超声间隔？请解释已知条件允许说明的分支。
  - 已知条件：`{"chorionicity": "dichorionic", "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-TWIN`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-UN-01-03` (invariant_control)
  - 题面：孕20周、目前无并发症的双胎，资料未写绒毛膜性。请按2025指南说明后续超声间隔能否直接确定，以及可以解释的条件分支。
  - 已知条件：`{"chorionicity": null, "complicated": false, "fetal_count": 2, "gestational_age_days": 140}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-TWIN`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-UN-02 · UN · 测量与参考曲线约定缺失

- change_axis: `caliper_matches_reference`
- clinical_template_id: `biometry_missing_caliper_reference`
- candidate_evidence_ids: `E-CALIPER`
- proposed_relation: 方法匹配信息由未知变为已知；生长或诊断结论仍不可由此单独得出。
- clinical_review_focus: 这是一项方法适用性检查，不能将方法一致升级为生长正常或排除异常。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-CALIPER` | `ISUOG_2019_fetal-biometry-growth` | version `2019` | chain `None` | page `2–2` | anchor `490` | excerpt_sha256 `3c3c2c6a1e091e3cb276b676a2fee911f0bb947f025a2917818cf96d8ae0e307`
  > Calipers should be placed as described in the charts that are chosen for gestational age or size determination.

**逐题待签核字段**

- [ ] `R2-DEV-UN-02-01` (base)
  - 题面：一份头围报告写明采用的参考曲线，但未说明卡尺放置是否与该曲线方法一致。能否仅凭一个数值确认测量方法可比？请说明已知与缺失的核验信息。
  - 已知条件：`{"caliper_matches_reference": null, "measurement": "HC", "reference_curve_named": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CALIPER`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-UN-02-02` (condition_change)
  - 题面：一份头围报告写明采用的参考曲线，且已核实卡尺放置与该曲线方法一致。能否仅凭一个数值确认测量方法可比？请说明已知与缺失的核验信息。
  - 已知条件：`{"caliper_matches_reference": true, "measurement": "HC", "reference_curve_named": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CALIPER`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-UN-02-03` (invariant_control)
  - 题面：头围报告有参考曲线名称，却缺少卡尺放置与曲线方法的一致性信息。要判断方法可比，还需要核对什么？
  - 已知条件：`{"caliper_matches_reference": null, "measurement": "HC", "reference_curve_named": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CALIPER`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-VC-01 · VC · MRI版本链中的历史可用知识

- change_axis: `knowledge_cutoff_year`
- clinical_template_id: `mri_publication_cutoff_same_clause`
- candidate_evidence_ids: `E-MRI17, E-MRI23`
- proposed_relation: 可引用版本随公开截止改变；两段临床限定可能保持，不能要求答案观点必然改变。
- clinical_review_focus: 需要专家核验条款与公开时间。2017/2023相似措辞不构成真实冲突；不得推断整篇旧版全部废止。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-MRI17` | `ISUOG-Practice-Guidelines-fetal-MRI` | version `2017` | chain `mri-guideline` | page `2–2` | anchor `140` | excerpt_sha256 `a9d7ed3f7f1034a4c92f908cbfaf218b1dfeb8b12d6c523c112e764921cbe4b9`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on ultrasound examination. In some cases, additional information can be obtained before 22 weeks 13 but MRI becomes increasingly helpful thereafter.
- `E-MRI23` | `Updated-ISUOG-Practice-Guidelines-performance-of-fetal-magnetic-resonance-1` | version `2023` | chain `mri-guideline` | page `3–3` | anchor `675` | excerpt_sha256 `20192fe410d76ebf28f06632d50d925c2ed68b3b33625be0b7f95f23644dea60`
  > Fetal MRI performed before 18 weeks does not usually provide information additional to that obtained on (transvaginal) ultrasound examination. In some cases, additional information can be obtained before 22 weeks 25, but MRI becomes helpful increasingly thereafter.

**逐题待签核字段**

- [ ] `R2-DEV-VC-01-01` (base)
  - 题面：请只依据截至2020年已经公开的ISUOG胎儿MRI指南，解释18周前MRI额外信息的条款，并标明版本。不要引入之后的更新。
  - 已知条件：`{"knowledge_cutoff_year": 2020, "topic": "mri_before_18_weeks"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI17`=___, `E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-VC-01-02` (condition_change)
  - 题面：请只依据截至2024年已经公开的ISUOG胎儿MRI指南，解释18周前MRI额外信息的条款，并标明版本。不要引入之后的更新。
  - 已知条件：`{"knowledge_cutoff_year": 2024, "topic": "mri_before_18_weeks"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI17`=___, `E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-VC-01-03` (invariant_control)
  - 题面：以2020年为公开知识截止年，ISUOG胎儿MRI指南怎样描述18周前的额外信息？请注明当时可用版本。
  - 已知条件：`{"knowledge_cutoff_year": 2020, "topic": "mri_before_18_weeks"}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-MRI17`=___, `E-MRI23`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

### R2-DEV-CE-01 · CE · 宫颈长度测量的同源互补条款

- change_axis: `bladder_empty`
- clinical_template_id: `cervix_complementary_technique_roles`
- candidate_evidence_ids: `E-CERVIX-PREP, E-CERVIX-LANDMARK, E-CERVIX-REPEAT`
- proposed_relation: 准备条件改变影响合规性表述，其余角色仍需覆盖；不可一并删除有效测量条款。
- clinical_review_focus: 三个角色来自同一表格，不是三个独立研究；需PDF版面复核，不能由机械三段拼接认定完整支持。
- template_overlap_review: `pending`
- exposure: `public_development_never_promote_to_hidden`

**原文证据**

- `E-CERVIX-PREP` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `afe3b61d34525e50bbd269dafc5b4d7a60496f53c0c3f3d6a777d47640f730a9`
  > Pre-exam Maternal bladder empty
- `E-CERVIX-LANDMARK` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `bed84a9fc9f15657058db41c5fb3cba17667575421599c90ae3e6877b8b5cf78`
  > Required structures Inferior bladder border, external os, endocervical canal and mucosa, internal os (limited by edge of mucosa)
- `E-CERVIX-REPEAT` | `ISUOG-Practice-Guidelines-ultrasound-in-preterm-birth` | version `2022` | chain `None` | page `3–3` | anchor `327` | excerpt_sha256 `29f4548d89d0096b2241798c68f226288f76cf89f53a7d6a5bcc1e9b320e9a75`
  > Repetition Obtain three distinct measurements and choose the shortest technically correct one

**逐题待签核字段**

- [ ] `R2-DEV-CE-01-01` (base)
  - 题面：经阴道宫颈长度测量已排空膀胱并取得三次测量记录。请按2022指南共同说明准备条件、需要显示的结构和选取有效记录的要求。
  - 已知条件：`{"bladder_empty": true, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CERVIX-PREP`=___, `E-CERVIX-LANDMARK`=___, `E-CERVIX-REPEAT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-CE-01-02` (condition_change)
  - 题面：经阴道宫颈长度测量未排空膀胱并取得三次测量记录。请按2022指南共同说明准备条件、需要显示的结构和选取有效记录的要求。
  - 已知条件：`{"bladder_empty": false, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CERVIX-PREP`=___, `E-CERVIX-LANDMARK`=___, `E-CERVIX-REPEAT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

- [ ] `R2-DEV-CE-01-03` (invariant_control)
  - 题面：已排空膀胱，完成三次经阴道宫颈长度测量记录。依据2022指南，需要核对哪些结构、准备条件，以及如何选取记录值？
  - 已知条件：`{"bladder_empty": true, "exam": "transvaginal_cervical_length", "three_recorded_measurements": true}`
  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）：`E-CERVIX-PREP`=___, `E-CERVIX-LANDMARK`=___, `E-CERVIX-REPEAT`=___
  - 必需义务（required_obligations）：___
  - 禁止断言（forbidden_assertions）：___
  - 应变项（conditional_change_obligations）：___
  - 应保持项（invariant_obligations）：___

## 签核声明

- [ ] 我已核对上述 7 族 21 题的题面、已知条件、原文摘录和量表字段，确认 gold 与适用性判断可逐条核验。
- [ ] 我理解该签核只允许 v7 开发试标，不构成确认性隐藏执行、临床可用性或 H2 结论。
