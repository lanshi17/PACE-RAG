# PACE-DATA-02 交付：真实版本家族与元数据接线收口

版本：`pace-metadata-20261030-v2`。状态：**真实 2006→2013→2023 家族在库内打通；30 条角色重审；严格加载与运行绑定完成；50 题离线回放与本地 15 请求闭环通过。零模型/嵌入请求。**

## 1. 真实家族（D1 关闭）

| 版本 | source_id | 首页锚点 | DOI | 出版 |
|---|---|---|---|---|
| 2006 | `ISUOG_2005_basic-cardiac-screening` | 420 | 10.1002/uog.2677 | UOG 2006;27:107–113 |
| 2013 | `ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart` | 291 | 10.1002/uog.12403 | UOG 2013;41:348–359 |
| 2023 | `ISUOG-fetal-cardiac-screening-2023` | 533 | 10.1002/uog.26224 | UOG 2023;61:788–803 |

- 2013 原文：“This document constitutes a revised and updated version of the previously published ISUOG guidelines…”；参考文献 1 = 2006 指南。
- 2023 原文：“updated from previously published Guidelines 1”；参考文献 1 = 2013 指南。
- 两条 `whole_source` 替代关系均 `verified_in_corpus`，保存两端锚点、DOI、文本哈希、依据 span/引文/哈希。
- `current_validity=unknown`：不声称 2023 是截至今日最新版本；不把“文档更新”推成“每个旧医学命题变错”。

DATA-01 的 `ISUOG-cardiac-2013 / in_corpus=false` 是占位身份未解析，已在 `source-family-review.json` 更正为实际 source_id。

## 2. 角色重审（D2 关闭）

- 30 条固定样本全部重审；**26 条 reviewed_verified / 4 条 reviewed_unknown / 0 未审阅**。
- 排除标题页、版权、委员会名单、参考文献、图注与否定句。
- 锚点 119：原以 “There is no consensus” 作依据；改用实质推荐句 “The surveillance frequency should be based on the severity of FGR and UA abnormalities.”
- 锚点 515：原以参考文献标题作依据；改用 “It is therefore important that fetal brain MRI is performed only after, and to complement, a neurosonographic examination, and only if indicated by an expert.”
- `role-review-corrections.jsonl` 保留原值、更正值、依据与原因（10 条角色变化 + 2 条依据更正）。
- `reviewed_unknown` 进入候选后保持空角色，不回退为开发规则；未审阅锚点才使用开发规则，并在包中以 `role_status` 区分。

## 3. 严格加载与关系索引（D3 关闭）

- 新增 `schema.json`（版本化字段/枚举/类型）。
- 加载器拒绝：未知字段、字符串 bool、非法角色/关系枚举、重复锚点/关系 ID、悬空引用、`reviewed_unknown` 携带角色、`verified` 无依据、`verified_in_corpus` 缺来源/锚点、哈希不符、旧版本 sidecar。
- 关系索引方向：旧来源/旧条款 → 新来源/条款；整文覆盖该来源所有锚点，条款替代仅覆盖指定锚点。**不需在每条 anchor 记录重复写 version**。
- 比较配置的预期方独立登记并进入候选与选择；预期/已召回/已入选/已引用分别报告。
- 未把旧端 `relation_id` 当成 `current_verified`，也未把“新版声明更新”当成“未来未被替代”。

## 4. 真实文本闭环（`version-family-e2e.json`）

| 场景 | 结果 |
|---|---|
| 旧版被引、新版在包内未引 | `stale_only`（replacement_available=E1） |
| 旧/新都引用 | `mixed_comparison` |
| 替代项不在包内 | `current_unavailable` |
| 2006 被引、2013 在包内 | `stale_only` |
| reviewed_unknown 角色 | 空角色，不计入直接支持 |

真实原文 + 人工测试引用答案；无合成关系、无 stub 响应混入。

## 5. 运行绑定（D4 关闭）

- `run_gate` 新增：`_verify_referenced_files`（analysis_protocol、frozen_inputs 逐文件字节核验）与 `_verify_metadata`（sidecar 目录/版本/逐文件哈希/来源文本哈希，并实际加载）。
- `run_gated` 只接受 spec 声明的 sidecar；spec 未授权时注入 `metadata_dir` 直接拒绝；加载与校验均在建目录/发送前。
- 代码指纹清单加入 `metadata.py` 与 `pace_metadata_rerun.py`（当前 48 项）。

## 6. 本地完整链路

`local-run/`：PU-L1-001 + PU-L4-001 × 三臂 = **15 请求、6 completed**；含答案与安全 Judge、完整 `score_question` final、逐步留存、真实账本与封存。
- 合法负面安全判定：`completed`、`final=0`。
- 已知成本 US$0.1362075，15 预留/15 结算/0 错误。

## 7. 50 题离线回放

| 指标 | v2 |
|---|---|
| 选择改变（集合） | 42（P 39、A11 2、S_mmr 1） |
| 顺序改变 | 44 |
| 最大证据块 | 8173 ≤8192 |
| 角色条目 | reviewed_verified 379、unreviewed 591、reviewed_unknown 2 |
| 版本条目 | unknown 150、whole_source_superseded 39（共 972 条证据） |
| 比较状态 | not_requested 147、incomplete 3 |

A11/S_mmr 的少量变化来自标签长度改变装包代价（版本标签加入），不是选择目标改变。

## 8. 测试与产物

- **714 passed in 49.31s**，退出码 0
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-data02.txt`
- SHA256：`5f7874b36410d24dadb341b01984fb67afda3273dd650f792fb88eee4a13e467`
- 目录 `benchmark/results/pace_research/data/pace-data02-20261030-v1/`：`schema.json`、`source-family-review.json`、`source-catalog.jsonl`、`anchor-metadata.jsonl`、`role-review-corrections.jsonl`、`relations.jsonl`、`comparison-config.json`、`coverage.json`、`metadata-impact.json`、`version-family-e2e.json`、`offline/`、`local-run/`、`metadata-binding.json`、`manifest.json`。

## 9. 验收表

| 验收面 | 结果 |
|---|---|
| 原文身份/角色语义 | **通过**：三版身份解析；119/515 更正；unknown 保留 |
| 关系实际生效 | **通过**：关系索引驱动旧候选标记；四种后检状态取自真实文本 |
| 运行绑定 | **通过**：sidecar/协议/frozen 字节核验；拒绝 spec 外目录；先校验后建目录 |
| 真实文本闭环 | **通过**：sidecar→候选→三臂→证据包→引用回指→版本后检 |
| 离线预算/回归 | **通过**：42 处选择变化、预算 ≤8192、714 项测试 |

## 10. 未完成

- 专家审核标签、真实冲突（中国 2022 缺源）、条款级差异逐条核对仍未完成。
- 16-token 余量仍为估算；B/c/S 未冻结；本任务零外部模型请求，未发布付费批次。
