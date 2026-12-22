# v6 复核与文件索引

[实验方案](../pace-confirmatory-protocol-v6.md) · [三轮复审](../pace-experiment-design-review-v6.md) · [执行表](field-guide.md) · [统计附录](analysis-plan.md) · [机器稿](../pace-confirmatory-protocol-v6.draft.json) · [冻结记录](freeze.json)

**状态**　2026-12-21 设计冻结。冻结不含预注册、临床或统计签核、隐藏执行许可或 H2 支持。

复审针对方案的可判别性。以下程序只核对公开材料的一致性和离线反例。人员独立性、临床定标、真实抽样、运行先后和签核均须按研究流程另存。运行程序不会给研究发放许可。

## 复算

在仓库根目录使用项目现有环境和本地缓存。常规命令核对 v3–v5 已绑定的材料、v6 方案和程序摘要，并重新计算五项 v6 诊断。它不连接标注平台，也不调用生成服务。

~~~sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 LITELLM_LOCAL_MODEL_COST_MAP=True
export TIKTOKEN_CACHE_DIR="$PWD/eval/benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/runtime/tiktoken-cache"
.venv/bin/python -m benchmark.pace_research.design_v6.verify
.venv/bin/python -m pytest -o addopts= -q tests/test_pace_design_*.py \
  tests/test_pace_custody_validation.py tests/test_pace_prospective_schedule.py \
  tests/test_pace_review_export.py tests/test_r2_scaffold.py tests/test_pace_arm_selection.py \
  tests/test_pace_budget_metering.py tests/test_pace_joint_selection.py tests/test_native_qa.py
~~~

`--full` 另重放上版既有的离线开发分析，需要历史本地输入、证据库、PDF、缓存向量和分词文件。可选 `--custody "$CUSTODY"` 仅在保管机使用，变量指向已封存的项目 59 根目录，需同级项目 60 原始 SQL 存档。未提供该参数时，只验已归档的建议摘要，不声称复核了私有原件。

~~~sh
.venv/bin/python -m benchmark.pace_research.design_v6.verify --full --custody "$CUSTODY"
~~~

| 材料 | 复核什么 | 不能据此声称 |
| --- | --- | --- |
| [审查前提](review-plan.md) · [项目 60](arbitration.json) | 提交状态与原始位置回接，区分初读、建议和终裁 | 人工金标准、审核耗时或双渠道独立读取 |
| [容量](frame.json) | 来源库存、跨层竞争和有限框精确零界 | 隐藏组已建成，或共享文档自然满足无干扰 |
| [排程](schedule.json) | 先锁全框再取子集。公开示例种子只供合成核查 | 已分派真实评审或实际服务无漂移 |
| [工作量](planning.json) · [模拟](simulation.json) | 算术上界、假计数校验和人工有限总体，分别独立 | 人力已落实、真实功效或最终 N |
| [交接](controls.json) | 同边际分布不同配对、漏评、技术故障和严重告警 | 获得真实患者、题面或答案标签 |
| [本版测试](../../../tests/test_pace_design_v6.py) | 暴露桥接、抽样重放、错层、参数漂移、单端点零界和状态保护 | 研究已经获批或 H2 已支持 |

## 如何接到现场记录

1. [建议回接](../../../eval/benchmark/pace_research/design_v6/arbitration.py)的 `worksheet` 同时返回可发布的计数和受控原文引用。只可发布前者。若保管人要制作工作单，`prepare` 只允许在受控目录同级新建私有参考件和全空表。不能预填决定、将私有对象写到日志或仓库。本轮只核对封存材料。
2. [建框](../../../eval/benchmark/pace_research/design_v6/frame.py)在原候选记录外要求 `decision_keys`，拒绝桥接项也须保留。额外暴露使用带命名空间的键，例如 `decision:`、`template:`、`scenario:`。已知文本键由代码补入。缺源层的 `sources` 和 `version_chains` 可登记已核实的范围清单和快照编号，真冲突层必须列两份实际来源。程序不能辨认自然语言同义或判断真冲突。
3. [抽样](../../../eval/benchmark/pace_research/design_v6/draw.py)先用 `capacity` 给出的框摘要重放 `freeze_representatives`。代表、排程、最终抽样分别使用独立产生并预先承诺的私有随机种子。每个代表保留原始候选行摘要，三个题号下分别存必需义务、禁项和完整定义。事前独立保管 `commitment`。运行 `draw` 只获取原日程对应行，另存第一次抽取的名单与摘要。种子不同只能验证未直接复用，不能证明随机性或首次抽签。
4. [交接](../../../eval/benchmark/pace_research/design_v6/handoff.py)使用已锁的受限排程、名册、逐题池和资格、运行版本与另行封存的实跑日志。分别重算摘要并与事先保管件核对。选择摘要须包含有序材料、归属、完整标签和核验输入。摘要不含臂名，以便判相同输入。仅有自报散列不能证明对应真实请求。日志异常时另存原记录，不通过改写运行表消除偏离。
5. [评分连接](../../../eval/benchmark/pace_research/design_validation/judgments.py)核对所有盲评及交付摘要。[原始统计](../../../eval/benchmark/pace_research/design_review/analysis.py)、[技术压力](../../../eval/benchmark/pace_research/design_review/stress.py)、[资格分解](../../../eval/benchmark/pace_research/design_followup/pilot.py)、[逐来源删除](../../../eval/benchmark/pace_research/design_validation/dependence.py)分别生成完整表。v6 的 `decompose` 核对两套分解能否还原实际与最不利误用总差。`evaluate` 给出数值交集、保守区间和结论上限，不能替代完整表。旧版自动重建排程的交接函数不适用于新日程。
6. [规划](../../../eval/benchmark/pace_research/design_v6/planning.py)先用 `grid` 确定候选格与世界数，再给[有限框模拟](../../../eval/benchmark/pace_research/design_v6/simulation.py)传入各层联合分布产生的完整世界。保留全部参数、种子、格名、完整性偏离、区间宽度和联合次数。给每格结果加上 `alternative` 字段交 `propose`。它只核计数与选择规则，不替人判断备择是否有依据。

## 单列的历史回放

[边界保留](../../../tests/test_facet_boundary_reserve_ablation.py)和[首尾保留](../../../tests/test_facet_endpoint_reserve_factorial.py)是两个旧的 50 题选择器实验，独立于上述复算。当前工作区运行共 4 项通过、3 项因历史基线不匹配失败，第一处分歧为 PU-L1-004，末项锚点从 263 变为 273。检查了[旧无元数据面板](../../archive/2026-11-30/pace-incomplete-view-retrieval-replay-v1.json)及[带元数据面板](../../archive/2026-12-01/pace-incomplete-view-retrieval-replay-v4-metadata.json)。固定各自池序与现用元数据，在隔离解释器中交叉切换选择器逻辑和 `render_candidate_line`，包括用于预算计量的渲染。下表是入包 ID 与顺序均等于存档的题数。

| 选择逻辑 | 标签渲染 | 无元数据 | 带元数据 |
| --- | --- | ---: | ---: |
| 历史 | 历史 | 50/50 | 50/50 |
| 当前 | 历史 | 50/50 | 48/50 |
| 历史 | 当前 | 39/50 | 41/50 |
| 当前 | 当前 | 39/50 | 40/50 |

历史选择器摘要以[存档结果](../../archive/2026-11-30/pace-facet-endpoint-reserve-factorial-v1.json)为准。独立复验时用 `git archive` 从提交 `b01815ec80d7b736422c189ac7d6f9681828d361` 提取当时的 Python 源码与两份原测试，复用本地旧输入。元数据须与[带元数据结果](../../archive/2026-12-01/pace-facet-endpoint-reserve-factorial-metadata-aware-v2.json)中记录的文件摘要一致。旧角色名为 observation，现用表有 3 行的 6 处已更新为 case_data。只在隔离目录使用旧表。历史环境 7 项通过。这个复验不修订旧基线，也不将旧池用于 v6。
