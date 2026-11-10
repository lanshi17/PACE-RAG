# PACE-DIAG-02B-R2 交付与更正记录（命题级引用 / 完整引文 / 额外事实）

状态：**R2 限定返修已实现并自测通过，等待 Codex 独立原文验收。** 执行方不宣布验收通过。R1 的不通过/部分通过记录、初次与 R1 交付目录、说明、报告全部保持原样。

日期：2026-11-01。PACE 外部生成/Judge/嵌入请求 **0**、生产 batch **0**、未重开旧批次/补跑、未提交推送；DSH 实现助手的已授权 Qwen 调用单列。

## 1. 命题级引用与整份答案引用分离（v3）

新阅读版本 `pace-f4-reading-3.0.0`，每份记录 `supersedes` 指向 v2 路径/hash 并声明 `previous_version`。

- **整份答案层** `answer_citations[arm]`：`cited_indices`、实际引用的 `anchors`、以及每个 `[En]` 标签在答案中的全部出现 span/quote/hash。
- **命题层** `items[].arms[arm]`：`expression`、已核对答案 span、`claim_used` 与 `claim_citation_links`。每条 link 含：标签与标签 span/hash、标签到原包的 anchor 映射、引用作用范围 `scope`、引用支撑对象、命题表达 span，以及对应源文 source/anchor/page/char span/quote/hash。
- **absent 命题**：36 条全部 `claim_used=false`、无链接、无表达 span；不再从整份答案的 `cited_indices` 复制“已使用”。
- **partial**：只在已表达部分建链；未表达部分不链接。
- **未引用的明确表达**：允许 `claim_used=false`（如 PU-L1-004 的四项参数列表未与标签同行），不硬凑引用。
- 验证器机械校验：标签必须在答案中真实出现且未被该臂引用则拒绝；标签 span 必须逐字为 `[En]`；标签→包 anchor 必须一致；源文 quote/span/hash 必须落在该 anchor 内且属于本命题证据；命题 span 必须落在已核对表达范围内；`scope` 非空；遗留字段 `used_by_answer/used_anchors/citation_labels` 一律拒绝。

本轮共 **114 条命题级链接**；36 条 absent 误标全部归零。

## 2. 残句与标题证据修复

- **PU-L1-008 准确性**：拆成两段——anchor 264 的 `HC alone or HC plus FL may be`（三臂入选，止于 may be）与 anchor 265 的 `the most accurate predictor of gestational age after 14 weeks`（已召回、三臂未入选）。不再把 264 当成完整准确性证据；support 标 `supported_pending_next_page`。
- **PU-L1-003 丘脑**：主证据改为 ISUOG-cns-2020 **正文**（anchor 511，page 4）`The anatomic landmarks include … the thalami …`；常规中孕期指南的 `Two axial planes … transthalamic planes` 只作 `related_context`，不再用图注/标题单独支撑。S_mmr 的附加事实另记：其 E2（269）只列结构名称、未给平面归属，标 `citation_scope_mismatch`。
- **PU-L1-001 研究入组窗口**：`US scans performed between 11+0 and 13+6 weeks` 改为 `related_context`，明确不是 NT 临床要求；图注窗口、CRL/NT 正文窗口、研究入组窗口三类分开，仍不判断 gold 对错。
- 其余 40 项逐条复核：需要组合的跨页证据分开登记；同一来源的多个同义片段不因一个锚点遗漏而推及全部。

## 3. 补充的额外事实（逐臂定位 + 原文 + 限定）

共 **20 条** extra claims（v3），均 `agent_authored=true / agent_reviewed=true / expert_reviewed=false`，带答案 span 与源文 span/hash：

- **PU-L1-007**：S_mmr 的“保存图像”（E4→anchor 264 的 `image should be obtained to document each measurement.`）；A11“骨化干骺端”括注与原文 `ossified diaphysis` 的术语差异（同答案他处又正确写“骨化骨干”，只记括注不精确）；A11 与 S_mmr 各自的入射角 45–90°、旧曲线可能高估 FL；并保留 004 EFW、006 肋骨孕期限定、009 双胎范围。
- **PU-L1-010**：A11 的条件性宫颈测量（E1→262，保留同意/培训/审计条件）；S_mmr 的展开解剖按颅脑、面部、颈部、胸部、腹部五组逐项对齐 anchor 269/270；腹部一句的 E4（270）只含胸腹过渡、不含胃位点/形态，标 `citation_scope_mismatch`，不因缺专家而机械 unknown。

## 4. 完整 Judge payload

`answers.json` 的 `judge_payload` 改为**完整原对象**（scores/rationale/model），并保存 `judge_payload_sha256` 与 `judge_payload_sha256_recomputed`（按 `sha256(str(sorted(payload.items())))` 复算）；30 个单元全部 `judge_payload_matches=true`。另存 `judge_rationale_sha256`、`judge_request_id/request_model/response_model/endpoint/messages_sha256`，可独立回查原 rationale/分项/response 身份。

## 5. 反例闭环

- 评审 12 个旧损坏方式在 v3 合法记录上重放：**12/12 拒绝**。
- 新增 11 个命题引用反例：absent+claim_used、absent+link、标签未被引用、标签 span 篡改、anchor 映射错、源文 hash 篡改、命题 span 越界、scope 为空、挪用别命题 anchor、answer_citations anchor 伪造、遗留字段复活。
- 合计 **44/44 拒绝，0 个损坏输入被接受**（`validator-replay.json`）。
- 开发阶段确有一次 `judge_rationale_hash_wrong` 被接受（v3 重写漏检），已恢复校验并复跑；失败阶段如实记录在 `metering/development-attempts.json`，未覆盖任何报告。

## 6. 保护与验证

- **1459 项冻结输入** 0 缺失 0 不一致；**54 项生产运行代码**全部匹配、未改；数据库仅 `mode=ro`、`quick_check=ok`、无旁文件、字节不变；127 项原探针哈希一致；R1 与初次交付未改。
- 令牌缓存复用、零下载；入口硬网络阻断、无 sender、无账本创建；损坏输入 CLI 退出码 1 且零有效输出；目录冲突退出码 2、零写入。
- 完整回归 **775 passed / 0 failed / 0 skipped，退出码 0**（`metering/pytest-report-20261101-diag02br2.txt`），与 `development-attempts.json` 分开保存。

## 7. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02br2-20261101-v1/`：`inputs-check.json`、`freeze-blocker-check.json`、`probes-preservation.json`、`questions.json`、`candidate-pool.jsonl`、`candidate-texts.jsonl`、`packages.json`、`answers.json`、`score-decomposition.json`、`paired-decomposition.json`、`diag01-comparison.json`、`analysis-eval03/04.json`、`analysis-inputs.json`、`reading-records/`（v3 + index）、`reading-validation.json`、`timeline-64.json`、`history-annotation.json`、`candidate-protocol.json`、`protocol-validation.json`、`validator-replay.json`、`run-summary.json`、`metering/`（含 development-attempts）、`runtime/tiktoken-cache/`、`acceptance-table.json`、`manifest.json`。

代码：`benchmark/pace_research/diag02b_offline.py`、`benchmark/pace_research/diag02b_r1_probes.py`、`tests/test_pace_diag_02b.py`。

## 8. 局限

未由执行方宣布验收；专家裁定仍未完成，120 条 must_have 与 20 条额外事实均为 agent 阅读。机械校验只能证明标签/span/哈希/包映射一致，不能证明引用在语义上真的支持该命题；语义关联仍需 Codex 逐条复核。完整 50 题真实开发评估、真实中国原文、16-token 标定未完成，B/c/S 不冻结。
