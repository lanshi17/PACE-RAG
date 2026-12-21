# PACE-CORE-02 交付：联合选择修复与问答链路接线

状态：**已实现、本地验证完成、零外部 API。** CORE-01 的 F1/F2 已关闭；生成/引用/版本/安全后检已接通本地 HTTP 端到端。真实模型质量、临床有效性与真实成功计量不在本项范围。

## 1. 修复与新增

| 文件 | 作用 |
| --- | --- |
| `prenatal_rag/evidence/joint_selection.py` | v2 选择器：`(group, side)` 比较覆盖、单一目标 `F`、穷举含空集 |
| `prenatal_rag/evidence/pace_package.py` | 证据包 + canonical messages（标签、哈希、预算校验同一来源） |
| `prenatal_rag/citations/backref.py` | `[E#] → anchor → source → page/span → 原文哈希`，fail-closed |
| `prenatal_rag/postcheck/version_safety.py` | 条款/整文版本后检、L4 安全状态折算 |
| `prenatal_rag/pipeline/qa_unit.py` | 可注入客户端编排：生成 → 答案 Judge → 引用/版本 → 安全 |
| `benchmark/pace_research/pace_core02_offline.py` | 50 题 v2 离线重跑 + 与 CORE-01 差异 |
| `benchmark/pace_research/pace_core02_e2e.py` | 本地 HTTP stub + 真实客户端 + 真实账本 |
| `benchmark/pace_research/pool_cache.py` | 向量池缓存（材料指纹守卫），把 11 分钟重算变成一次性 |

旧 `select_evidence`、既有两臂与计量链路的 18 项指纹未改动。

### 1.1 F1：比较覆盖按 `(group, side)`

- 覆盖身份是二元组，g1/g2 复用 A/B 不再互相代替；
- 显式登记 `ComparisonRequirement(groups, relations_verified)`；预期方不能从已召回候选反推；
- 分别记录 required / retrieved / selected / missing，并区分 `missing_not_retrieved` 与 `missing_retrieved_not_selected`；
- 状态：`not_requested` / `unknown_metadata` / `incomplete` / `complete_unverified` / `complete_verified`；只有 `complete_verified` 才 `complete=true`。

### 1.2 F2：目标与贪心一致

唯一目标：

```text
F(S) = Σ relevance
     + primary_bonus·|direct|
     + role_weight·|covered_roles|            # 角色按集合大小，一个候选两个角色计两次
     + source_diversity_weight·|sources|
     + comparison_bonus·|covered group-sides|
     − source_penalty·Σ(C_s−1)
     − similarity_penalty·Σ pairwise similarity
     − missing_role_penalty·|缺角色|
     − missing_comparison_penalty·|缺预期比较方|
```

贪心取 `F(S∪{x}) − F(S)`；轨迹记录同一差值；穷举复用同一 `config`/比较需求/相似度，并把空集计入可行域。

评审反例现在的结果：

- 多样性权重 10、a/b 同源、c 异源：`F(a)=18.0`、`F(a,b)=19.4`、`F(a,c)=29.1`，选中 **a+c**；
- 轨迹边际 `F(a,c)−F(a)=11.1`，与登记目标一致。

## 2. 50 题离线重跑

配置：`pace-joint-selection-20261029-v2`、k=16、B=8192、角色规则 `pace-dev-role-template-20261028-v1`。CORE-01 产物未覆盖。

| 指标 | CORE-02 |
| --- | --- |
| 题数 | 50 |
| 比较请求 | 1（`PU-L3-026`，状态 `unknown_metadata`） |
| 缺失角色 | 1（`PU-L2-029`，observation） |
| 不完整题 | 2 |
| 平均入选 | 6.78 |
| 平均证据块 token | 7959.5（最大 8175 ≤ 8192） |
| 预算绑定 | 50 |
| 版本关系 | 全部 unknown（无已核实关系） |
| 与 CORE-01 选择不同 | 25 题 |
| 平均目标差 | +19.195（同一 F 下） |
| 选取后 gold recall | 0.82（仅评估层） |

小池穷举（`gap-report.json`，含空集）：

| 题 | 预算 | 贪心 | 穷举 | gap |
| --- | --- | --- | --- | --- |
| PU-L1-001 (n=3) | 8192 | -90.4333 | -90.4333 | 0 |
| PU-L1-005 (n=4) | 8192 | 16.05 | 16.05 | 0 |
| PU-L1-012 (n=5) | 2000 | -98.6 | -98.4 | **0.2** |
| PU-L2-033 (n=5) | 2000 | 8.4 | 8.8 | **0.4** |

非零 gap 是启发式误差，如实保留；不声称全局最优。

## 3. 本地端到端（真实客户端 + stub + 真实账本）

| 场景 | 单元状态 | 引用 | 安全 | HTTP 请求 |
| --- | --- | --- | --- | --- |
| normal | completed | mapped | safety_skipped | 2（生成 + 答案 Judge） |
| l4 | completed | mapped | safety_checked | 3（+ 安全 Judge） |
| l4_bad_verdict | **safety_failed** | mapped | safety_failed | 3（不重试） |
| generation_error | generation_failed | — | safety_skipped | 1（后续不发送） |

- 生成走 `llm_client.complete_once`（openai SDK，`max_retries=0`，`POST /v1/responses`）；
- 答案/安全 Judge 走 `litellm.responses`（`num_retries=0`）；
- 每次请求前 `BudgetLedger.reserve`，返回后 `response` 结算 usage 与官方价成本；
- 账本：normal 2 预留/2 结算、成本 US$0.0037（1 笔精确 + 1 笔未扣缓存折扣上界）；l4 3 预留。

**消息一致性**：stub 捕获的实际请求体中，`system`/`user` 哈希与 `canonical_messages` 完全一致；`model=gpt-5`、`max_output_tokens=4096`、路径 `/v1/responses` 逐项相符。

**引用回指**：`PU-L1-001` 的 `E1` 解析到真实锚点 398（ISUOG-11-14w-2023），page 3、char span `[9502,13570)`，span 哈希 `47345f90…` 与数据库 `text_sha256` 一致；`source_file` 来自来源文档记录。

**版本后检**：被引证据全部 `version_status=unknown` → 状态 `unknown_relations`，`temporary_verified=false`，不声称时点核验通过。条款/整文作用域与替代分支由 fixture 测试覆盖（`test_version_postcheck_*`）。

**安全**：规则命中只是复核信号；`violates_flags="false"` 这类字符串被判 `safety_failed`，缺字段同理；未执行 → `safety_pending`，均不返回“安全已通过”。

### 3.1 真实模式边界

本项没有新增任何真实发送路径：

- 本地入口只允许 `127.0.0.1`（`StubServer` 绑定随机本地端口）；
- 真实批次仍走既有 `run_three_arm_smoke.py`，保留批次验收、官方价校验与持久预算的发送前门禁；
- `prenatal_rag.pipeline.run_unit` 只接受注入回调，自身不建立网络客户端、不复制账本；
- 未来真实运行若加入安全 Judge，必须作为独立请求预留——本地 l4 场景已按 3 笔预留验证。

`pool-cache.json`（约 27 MB）是向量池的可复现缓存，键为材料指纹 + 政策版本；材料变化会自动重建。

## 4. 测试

```bash
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
.venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py \
  -o addopts='' -q
```

- 结果：**634 passed in 12.27s**，退出码 0
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-core02.txt`
- SHA256：`584c81f54c397fc7df81cb37082e0c860d762d97558ed9d90569cec5959752c8`

`tests/` 全量包含 `tests/baseline/*` 的既有采集错误（缺 `ollama` 模块），与本次改动无关，未纳入本任务回归范围。

新增覆盖：

- F1：组复用反例、缺元数据、只召回一方、召回但预算放不下、双方完整且已/未核实；
- F2：评审反例数值、双角色计数、缺角色惩罚、自定义权重贯通贪心与穷举、空集可行、两组 gap；
- 引用：真实页/span/哈希回指、来源不符、文本篡改、无/越界/映射失败/映射成功；
- 版本：条款作用域不误伤同源其他条款、整文替代、关系未知、当前版本不可得；
- 安全：缺字段/字符串布尔/未执行/未发送/已发送失败；
- 编排：canonical messages 实际使用、生成失败不再发送、usage 缺失阻断 Judge、预算阻断、L4 待复核/失败、结算钩子；
- 端到端：4 个本地 HTTP 场景、请求体一致性、账本计数与 token。

## 5. 交付物

目录：`benchmark/results/pace_research/core/pace-core02-20261029-v1/`

| 文件 | SHA256 |
| --- | --- |
| `per_question.jsonl` | `f6c4ae8412a138705ac20f1f1a82af02829b85f95ceccbf83d33add63d81990b` |
| `summary.json` | `a47cafd23fcae0dabe2951d4879a9cc88a8799516b8c19ba4a566370510f1370` |
| `gap-report.json` | `a64d9d617d6b815f4690681b48af54c2664bf2f88a3285556fad8c048dd947d3` |
| `manifest.json` | `3fcba41b5db876944940ed9eecada3f31f6c2c3dc2c56d25b938eff2e03b5504` |
| `code-fingerprints.json` | `903db44f55ee676203de2b447f4e61e32c9e136a10c45ef96241ed152d2b8bf7` |
| `diff-vs-core01.json` | `2e8bbeb5372d9e99bd3fd45999c7a4d9d1c21594137fb879dffd0e49e60190b6` |
| `acceptance-table.json` | `4f8e396823ec4cfd735818280280c3e48560149ca46cc60ff621bbb609147f15` |
| `e2e/normal.json` | `b83515f100acdbce8477fee5285e2dbd7d1b5ed15e761c53e9f7002ff9db9b6a` |
| `e2e/l4.json` | `23b2deba85f4332eecd5821f790c2add806f9bbb8a88b139e898ae4bc0834d3a` |
| `e2e/l4_bad_verdict.json` | `4d5bb2bad884249091f732b7d70bd5083d3ad2b59cb37efbf8764f8ae0d14581` |
| `e2e/generation_error.json` | `43482659d797aa88af8265c0d88551f7ba1d9b291cd408f051a07ee4fb91b843` |
| `e2e/e2e-summary.json` | `4e868a64f9575ec2c6e3a854b66cf13e8448fb423b831d92e6e0225b057c8558` |

`code-fingerprints.json` 列 **30 个文件**，覆盖选择器、消息构造、引用/版本/安全后检、编排与计量适配；它不是批次批准，也不放行任何付费请求。

复现：

```bash
# 50 题离线（首次会计算向量池并写 pool-cache.json，约 11 分钟；之后命中缓存）
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
.venv/bin/python benchmark/pace_research/pace_core02_offline.py

# 本地端到端（每个场景都会清空 e2e 目录后重跑）
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
.venv/bin/python benchmark/pace_research/pace_core02_e2e.py \
  --out benchmark/results/pace_research/core/pace-core02-20261029-v1/e2e
```

## 6. 验收表

| 验收面 | 结果 |
| --- | --- |
| F1/F2 | **通过**：先复现评审反例，再以行为测试验证修复；目标/配置/比较覆盖一致 |
| 50 题离线 | **通过（含数据缺口）**：50 题齐全，差异/预算/角色缺失/版本与冲突未知全部报告 |
| 普通题全链路 | **通过（本地）**：生成 + 答案 Judge，答案/引用/后检留存 |
| L4 全链路 | **通过（本地）**：安全 Judge 严格 bool 契约；坏 verdict → `safety_failed` |
| 消息一致性 | **通过**：实际请求体与 canonical messages 哈希逐项一致 |
| 引用/版本 | **通过（工程）**：真实页/span/哈希回指；无/越界/不匹配；条款作用域；关系未知保留 |
| 缺失与失败 | **通过**：缺比较源/角色缺失/空包/生成异常/Judge 异常/预算阻断；无隐式补请求 |
| 标签与金标准隔离 | **通过**：篡改 gold 不改变选择、消息、trace |
| 可复现 | **通过**：634 passed；产物/代码/材料哈希与复现命令齐全 |

CORE-01 的 F1、F2 **已关闭**。

## 7. 未完成 / 未知

- 真实冲突关系与版本关系仍缺失：比较覆盖为 `unknown_metadata`，版本全为 `unknown`，未声称已核实；
- 角色为开发规则，非专家标注；
- 本地 stub 只证明链路与计量，不证明答案质量、医学有效性或优于 A11/S_mmr；
- 16-token 消息余量仍未一般标定；
- 未发布付费批次，真实成功计量（6/6 响应、3/3 单元）仍未达成；
- 历史封存账本、LIVE-01 封存与 CORE-01 产物哈希未变。
