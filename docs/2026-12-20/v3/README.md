# v3 材料、保管与复现手册

[研究方案](../pace-confirmatory-protocol-v3.md) · [复审结论](../pace-experiment-design-review-v3.md) · [机器稿](../pace-confirmatory-protocol-v3.draft.json)

**当前可以分派的材料只有开发题。** 给第三位临床专家的首批文件为[独立初判单](third-reader.md)和有权查阅的完整原始 PDF。此页及其他文件留给保管者。不要将本目录整体交给初判人。原始导出、人员映射、填过的表、私有种子、封存名册和真实隐藏题均留在受控位置。

## 1　第三人如何接手

1. 保管者依据[页码与区域](pdf-locations.json)和[候选来源表](../../../eval/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json)核实 DOI、文件指纹和原文。区域坐标为相对页面左上角的 PDF 点，按左、上、右、下排列，多个框按阅读顺序拼合。原始文本位置按 Unicode 字符计数，左闭右开。页码为 PDF 物理页。导航不替代完整原文。
2. 初判单的十位码是开发题 ID 的 SHA-256 前十位，仅供回接。文件内包含所有 27 题，题间相似仍可能被识别。评审者独立填完并锁定整批后，保管者才打开[两份恢复包与原审工作单](../../../eval/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/README.md)。不要用旧截断文件。先保留原审原文，再做概念裁决。
3. 用下面的命令在保管者指定的新私有目录生成逐项空表。将 CUSTODY 设为该目录。设置防覆盖后再写，保留各轮原件。空表没有专家意见正文，映射键依次为 A 或 B、字段名、原列表从 1 起算的序号。必需、禁止、应变、保持四类共 449 个位置。整族状态为 pending、resolved 或 excluded。排除或已裁决写 rationale，未决不转为通过。

```sh
set -C
umask 077
.venv/bin/python -m benchmark.pace_research.design_review.pilot_materials --ledger > "${CUSTODY:?}/r2-empty.json"
.venv/bin/python -m benchmark.pace_research.design_review.pilot_materials --check-ledger "${CUSTODY:?}/r2-empty.json"
```

4. 在新副本填写。家族 concepts 按概念编号存 statement 和 basis，写清对象、时间、来源页和位置。每题 intent 取 answer、clarify 或 withhold_judgment，scope_and_use 记录范围与用途。required、forbidden 列概念编号。每个 mapping 位置填对应 concepts 列表，未映射时填 reason。允许多对多。显式“无”保留位置，在理由中解释。另存分歧裁定、应变与保持对照、初评互盲和原文核对记录。
5. 用同一检查命令指向填写副本。结构检查核对原审包、题号、原始条目位置、概念引用和等义一致性。空表输出应为 9 族 pending，449 个位置。即使全为 resolved，检查也不会建立 gold 或证明临床判断正确。由临床负责人独立签定可试标的版本。

## 2　抽样与盲评的数据契约

以下函数均是受控环境中的离线工具，不连接平台，不提供执行或签核入口。可运行的纯合成输入见[回归测试](../../../tests/test_pace_design_v3.py)。

**抽样框。** [sampling.py](../../../eval/benchmark/pace_research/design_review/sampling.py) 的 exposure_inventory 返回私有比对键和可以公开的汇总。复核[汇总指纹](exposure.json)后仍须并入其他已知调参、衍生案例和人工审核结果。确切重复按规范化文本再去空白筛查。模板、情境和语义重叠由保管者编码。同文档复用单独登记，不能一概视为同题或视为独立。

- 每行 family、stratum、eligible、isolation、links、sources、version_chains、axis、variants。isolation 取 clear、exposed 或 unresolved。links 至少含 template: 与 scenario: 两类标识，并入已确认的派生、共享推理模板与跨组关系。未入选项也提供所有已知题干与链接，排除时填 exclusion_reason。真实冲突另需两个不同原文定位 conflict_sides、same_scope_confirmed 与 conflict_record。
- 每个合格家族在 variants 下有 base、condition_change、invariant_control，各含 id、question、facts。未知用 null。预先封存事实键，等义题的事实完全一致，条件变体只改变 axis 指定的一个值。screen 先做全图连通，再移除开发关联组。未决或混层先终裁。核对每层独立组容量。
- 见证人保管 frame_digest、私有随机种子承诺、规模倍数、源文件清单和时间戳。draw 先抽组内代表，再按层无放回取样。保留抽选顺序。封存的 gold 记录每行只有 family、frame_row_sha256 和 gold。后者以题号为键，逐题含 id、required、forbidden、definitions。definitions 用概念编号映射到精确量表文本。等义题使用相同定义。运行前另存 fingerprint(records)。
- bind_roster 复演抽样并核对原题、来源、模板、概念和义务。输出仅用于保管与分析，不把计分量表传给模型。外部封存是必要的，程序无法证明提交者没有同时更换文件与摘要。

**运行与双审。** [schedule.py](../../../eval/benchmark/pace_research/design_review/schedule.py) 生成九轮调度。每个已交付槽由保管者将实际输出与冻结题面、义务及来源回接。核对实际消息与证据后锁定分派记录。阅读码使用受控位置独立生成的无语义随机码，不用开发题的回接码。第一阶段仅展示答案和题面，锁定断言与表达判断后才展示其余材料。

- 分派之前，从独立封存的执行日志按实际顺序提取每槽 wave、family、variant、repeat、arm、state、reason 及五个摘要。runtime_sha256 绑定预定全局运行环境和两个实现。pool_sha256 覆盖题面、事实、快照、分面与完整有序池。selection_sha256 覆盖有序材料和可见缺口，first_prompt_sha256 覆盖原始首次提示。未到达的阶段留 null。delivered_sha256 对实际交付的 question、answer、sources 三键对象取 fingerprint，无交付留 null。来源是逐号回指的原始内容，遮蔽显示与脱敏过程独立留存。
- 保管者将该执行清单与原始记录核对，单独封存清单指纹。audit_handoff 依据预定调度、运行环境和这份清单核查同题池、同臂重复选材、相同材料的首次提示，返回 sealed_delivery。它与后续 sealed_assignment 分开保存。不得从已分派的评审包倒制执行记录。出现偏离先保存原件并复核，原排定分母不变。
- [ratings.py](../../../eval/benchmark/pace_research/design_review/ratings.py) 的 assignments 每行含 family、variant、repeat、arm、state。未运行必须有 reason。已交付槽另有 codes 和 packet。codes 中 A、B、C 分别为不同阅读码，C 仅在分歧或未决时使用。packet 只含 question、answer、sources、required、forbidden，后三项均为编号到内容的映射。审查是否有文字或文件名泄漏。保管者私存 fingerprint(assignments)，不得给评审看键表。
- blank_form(code, packet) 绑定该次完整材料。每个 claims 条目以原子断言 ID 为键，记录 span、use、source_ids、basis、supported、misuse。span 须能回到答案原文，重复文字另在依据中记具体位置。use 取 current、scope、history、comparison、clarification、other。逐项记录引用出现位置、条件与版本。临床事实无有效引文不能给支持分，澄清可用题面与缺口记录核实。无引用也要录入。拆分不一致须仲裁。
- 每个 required 条目用 result 记录 incorrect_or_absent、correct 或 grounded，claims 列出对应断言 ID。逐个填写 forbidden 布尔值，另填 major_error、severe 和 rationale。任一禁止断言触发 major_error。未决或缺评在 unresolved 记录原因，保留原始信息，不补零。严重风险单独立即报告。
- join_reviews 只接受完整排定名册、两次封存的指纹、分派记录和原审表，拒绝错题、跨臂交换、重复码、漏行和擅自替换共识。返回 A、B、adjudicated 三套结果及仲裁与严重事件计数。agreement 在仲裁前逐个二元指标列双阳、仅 A、仅 B、双阴和未决槽数。存在无定义重抽时保留其次数并不显示该区间。程序不能鉴定专家资质、识别一切漏拆断言、判断引用含义或证明盲法成立。
- 依次运行 [analysis.analyze](../../../eval/benchmark/pace_research/design_review/analysis.py) 和 [stress.evaluate](../../../eval/benchmark/pace_research/design_review/stress.py)。后者要求完整 16 层配额。开发试标按实际层数记录，层数不足时只作描述，不得混入合成家族来满足接口。

**规划。** 在固定的开发面板上，先向 [stress.eligibility_screen](../../../eval/benchmark/pace_research/design_review/stress.py) 传入每族 S 具备首次生成资格的题数，取 0、1、2 或 3。保留零题家族，重复调用不增加题数。输出中的 minimum_definite_S_misuses_if_P_perfect 为仅考虑点差和方向乘积时的乐观下限。null 表示即使 P 完美也不可达。这个检查不能用于筛除隐藏样本。

[feasibility.py](../../../eval/benchmark/pace_research/design_review/feasibility.py) 的 pilot_blocks 提取每族六项不利差和 S 技术失败比例。pilot_simulation 按层重抽完整家族向量，缺层或单例拒绝经验模拟。它只反映给定经验分布。用另外预先规定的参数情景覆盖未观测层及参数不确定性。assess_grid 输入事先确定的规模倍数、备择情景名、每格 N／scenario／worlds／wins、独立组容量，以及每种资源同单位的固定开销 fixed、每族上限 per_family 和总量 limit。若成本随规模非线性，先按保守上界或另行核算。所有情景和候选规模必须齐全。返回候选值供统计复核，永不返回已批准 N。

## 3　复现本轮离线证据

在仓库根目录使用项目环境。常规核对验证 v1、v2、v3 配置、脚本与报告指纹、恢复包和合成反例。完整核对另需本地原始语料、PDF、历史补源库、元数据、向量缓存、分面缓存和 PDF 文本工具。缺材料时不能声称已复算。整个过程不请求模型，也不修改历史库。

```sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 LITELLM_LOCAL_MODEL_COST_MAP=True
export TIKTOKEN_CACHE_DIR="$PWD/eval/benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/runtime/tiktoken-cache"
.venv/bin/python -m benchmark.pace_research.design_review.verify_v3
.venv/bin/python -m benchmark.pace_research.design_review.verify_v3 --full
.venv/bin/python -m pytest -o addopts='' -q tests/test_pace_design_v3.py tests/test_pace_design_review.py tests/test_pace_review_export.py tests/test_native_qa.py tests/test_prenatal_conditions*.py tests/test_prenatal_version_citations.py tests/test_pace_joint_selection.py tests/test_pace_arm_selection.py tests/test_expert_review_aggregate.py tests/test_experiment_execution_gate.py tests/test_r2_scaffold.py
.venv/bin/python -m pytest -o addopts='' -q tests/test_experiment_protocol_audit.py tests/test_experiment_protocol_mutation_audit.py tests/test_experiment_readiness_summary.py tests/test_holdout_candidate_inventory.py tests/test_holdout_registration_preflight.py tests/test_prenatal_evidence.py tests/test_prenatal_evidence_store.py tests/test_service_boundary.py tests/test_service_facet_channel_comparison_integrity.py tests/test_evidence_level.py tests/test_evidence_fragmentation.py
ruff check eval/benchmark/pace_research/design_review tests/test_pace_design_v3.py
git diff --check
```

| 归档 | 生成模块 | 检查了什么 |
| --- | --- | --- |
| [原页坐标](pdf-locations.json)与[初判单](third-reader.md) | pilot_materials，初判单加 --first-read | 12 段原文的逐字切片与版面定位、27 个题码 |
| [暴露汇总](exposure.json) | sampling | 已知旧题、开发题、分面缓存和案例 |
| [同池干预](fidelity.json) | fidelity | 临时重建、空输入对照、角色与排序、50+12 题本地服务复验。位串为 1 表示该策略选中至少一个可直接支持的候选。五位依次为 P、S、取消限额、直接前移、前移且取消限额。三位依次为 P、S、直接前移 |
| [反例](counterexamples.json) | stress | 全分母、故障、选择性回答、重复配对和严重事件 |
| [模拟](calibration.json) | calibration | 47 个假设场景。概率表按 S→P 排列，C 完整、L 部分、M 误用、W 弃答、B 重大错误、V 额外无依据断言、U 有未获支持的义务。反例文件中的 U 另指漏评，按各自图例读取 |

验证器没有注册、临床签署、更新运行许可或执行隐藏比较的功能。真实材料发生变动时另存版本并重新审查，不覆盖此快照。
