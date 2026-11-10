# PACE-DATA-01 交付：原文可核验的元数据与接线

版本：`pace-metadata-20261029-v1`。状态：**工程接线完成；原文核对部分完成（角色 24/30、替代关系 2 条已核实但旧版缺源、冲突关系仍 unknown）。零模型/嵌入请求。**

## 1. 数据产物

目录：`benchmark/results/pace_research/data/pace-data01-20261029-v1/`

| 文件 | 内容 |
| --- | --- |
| `sample-manifest.json` | 30 个锚点抽样清单（EVAL-01C 三臂已选并集，按 `(source_id, anchor_id)` 排序、每来源轮取一；未用 gold/分数） |
| `source-catalog.jsonl` | 26 个来源的 DOI/PDF/文本哈希与已知缺口 |
| `anchor-metadata.jsonl` | 30 条锚点标签：角色、依据 span/引文/哈希、`agent_authored=true`、`expert_reviewed=false` |
| `relations.jsonl` | 4 条版本/比较关系（2 条原文核实、1 条未核实、1 条冲突 unknown） |
| `coverage.json` | 角色/关系覆盖与缺源清单 |
| `metadata-impact.json` | 接线前后选择变化与预算 |
| `per_question.jsonl` / `summary.json` | 50 题三臂重跑 |
| `manifest.json` | 全部哈希与复现命令 |

## 2. 原文核对结果

- **角色**：30 个抽样锚点中 24 个找到正文依据（推荐/指南措辞或队列/观察措辞），逐条保存 span、引文与哈希；6 个无充分依据记 `unknown`，不按来源名推断。
- **替代关系**：
  1. `ISPD-nipt-2023` 原文：“This new position statement **replaces** the 2015 statement” → 旧版为 ISPD 2015，**不在语料**，状态 `verified_target_missing`。
  2. `ISUOG-fetal-cardiac-screening-2023` 原文：“updated from previously published Guidelines 1”，参考文献 1 = ISUOG 2013 guideline（UOG 2013;41:348–359），**不在语料**，状态 `verified_target_missing`。
- **未核实**：`ISUOG_2005_basic-cardiac-screening` 与 2023 版之间没有原文直接声明；中间 2013 版缺源，不按年份/标题推断替代 → `unknown`。
- **冲突**：PU-L3-026 比较的中国 2022 指南原文不在语料，无法核对强制切面与严格程度 → 继续 `unknown`，不造真实冲突。
- **缺源清单**：ISPD 2015 statement、ISUOG cardiac 2013、China screening 2022、ISUOG mid-trimester 前版。

因此“至少一个真实版本家族双方原文核对”**未完成**，按任务约定关系数据标部分完成。

## 3. 接线

- 新增 `prenatal_rag/evidence/metadata.py`：严格加载（锚点存在性、source 一致、文本哈希、依据 span 哈希、非法状态均显式失败），默认 `unknown`。
- `pace_eval.build_candidates(metadata=...)`：角色与版本来自 sidecar；无 sidecar 保持旧开发规则。
- `run_gated(metadata_dir=...)` 已接线，三臂共享同一材料与标签。
- 未改 P v2 权重、k/B/c/λ、prompt、评分或官方价。

## 4. 影响（50 题三臂，零 API）

| 指标 | 值 |
| --- | --- |
| 记录数 | 150 |
| 选择变化 | 19（P 19、A11 0、S_mmr 0） |
| 原因 | 仅 P 的选择目标使用角色覆盖；差异为完整配置差 |
| 平均证据块 token | 7965.6 |
| 最大证据块 token | 8177（≤8192） |
| 预算 | 全部通过 |
| 版本状态 | 语料内锚点全部 `unknown`（旧版缺源） |
| 比较状态 | 147 `not_requested`、3 `unknown_metadata` |

## 5. 测试与验证

- **704 passed in 45.63s**，退出码 0。
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-data01.txt`
- SHA256：`295319c958e4fba3512ab3e25154c0dedaed1decdf4c1062183857cad5122dd3`
- 覆盖：sidecar 哈希绑定、文本/依据篡改拒绝、gold 扰动不变、P-only 选择变化与预算、本地 HTTP stub 单元（生成+答案 Judge+完整 final）。

## 6. 验收表

| 验收面 | 结果 |
| --- | --- |
| 逐条可回指真实文本 | **通过**：30 条锚点、24 条角色依据含 span/引文/哈希 |
| 抽样规则 | **通过**：确定性并集抽样，未用 gold/分数 |
| 版本家族双方核对 | **部分完成**：2 条替代声明原文核实，旧版均缺源；语料内无可配对家族 |
| 冲突核对 | **未完成**：对方原文缺源，保持 unknown |
| 接线（选择/标签/后检） | **通过**：三臂共用 sidecar；无 sidecar 兼容 |
| 50 题重跑与影响 | **通过**：19 处 P 选择变化，预算内 |
| 本地完整单元 | **通过**：stub 下生成+Judge+完整 final |
| 无外部请求 | **通过**：0 模型、0 嵌入 |

## 7. 未完成与后续

- 专家审核、真实冲突、完整版本家族双方核对仍缺数据；需补入 ISPD 2015、ISUOG 2013、China 2022 等来源。
- 本任务未调整选择算法；新元数据下的真实评估需另行发布固定批次。
- B/c/S 与临床结论保持未冻结。
