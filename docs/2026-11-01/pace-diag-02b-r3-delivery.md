# PACE-DIAG-02B-R3 交付与更正记录（链接源文 fail-closed / 胃部假阴性 / 四腔层次）

状态：**R3 限定返修已实现并自测通过，等待 Codex 独立原文验收。** 执行方不宣布验收通过。R2/R1/初次交付及全部评审、报告、探针保持原样。

日期：2026-11-01。PACE 外部生成/Judge/嵌入 **0**、生产批次 **0**、未重开/补跑、未提交推送。

## A. 链接源文身份与范围 fail-closed

R2 评审四例在 R2 代码上确被接受：改真实 source_id、有效引文置于 anchor 外、负 char_start、伪造 source_text_sha256。根因是 `_check_link` 只看 anchor ID/quote hash，越界时**跳过**切片比较。

现改为逐项 fail-closed：

- `source.source_id` 必须等于 label→package→anchor 的真实 source_id，不得借用另一真实来源；
- 以 SQLite（`mode=ro`）`evidence_anchors` 复核 anchor 真实范围/页，`source_documents` 复核 `source_text_sha256`；
- `char_start/end` 必须是**严格 int（拒绝 bool）**，`0 ≤ start < end ≤ len(source)` 且 `anchor.char_start ≤ start < end ≤ anchor.char_end`；越界/负值/倒序**直接拒绝**，不再跳过；
- 切片必须与 quote 逐字一致、quote SHA 一致、`page_start/end` 与 DB anchor 一致；
- 同一 `_check_link` 同时服务 must_have 与 extra 的每条链接；不再依赖旁边 evidence 清单“代证”；
- 新增重复链接拒绝：完全相同的（label/标签 span/anchor/claim span）不得重复充当覆盖；
- evidence 的 span 也改为严格 int。

结果：**52/52 反例拒绝**（评审 12 旧例 12/12 + R2 四例 + 错页/bool span/extra 位置/重复链接等边界），正向 v3.1 记录通过（`validator-replay.json`）。

## B. 第 10 题胃部假阴性更正

R2 曾称 E4（anchor 270）不含胃内容。实际该 chunk 末尾（page 9）明确写：

`The presence, situs and shape of the stomach should be\nexamined (GOOD PRACTICE POINT ).`

span `[39019,39106)`，quote SHA `2106361c282fb823e327cf34d5a149de8b6245dac011b16ecc3b53bcb1e89a15`。R3 以该真实片段作为 evidence 与 link 源，assessment 改为“直接覆盖”，causes 清空；不再用 anchor 266 的 `- stomach visible;` 替代。其余 010 附加事实（A11 条件宫颈、S 颅脑/面部/颈部/胸部）保持。

## C. 第 2 题四腔层次与链接位置

- 原文三层：整体心脏面积（270）、两心室相近（538）、两心房近似等大（536，未入选）。
- **P** 改 `partial`：写整体≤1/3 与两心室相近，未写心房近似等大；span 仅覆盖整体大小部分。
- **A11** 改 `partial`：开头“四个腔室及其相对大小”是概括表述，保存该原句 span；后续只逐项写心室/房室瓣/室间隔，未逐项写心房，故该概括句 `claim_used=false`，不再把心室段 E1 挂到整体 1/3 的 span 上。
- **S** 保持 `partial`（仅两心室相近）。
- 移除完全重复链接；全量链接由 114 降为 **60** 条，重复不再充当覆盖。

## D. 保持与边界

- 已通过的 285 候选/F、30 包四哈希、20 行配对分解、64 请求时间线、候选协议、完整 Judge payload、008 跨页、003 丘脑正文、001 研究时窗、007/010 其他附加事实**未重做**，仅随 v3.1 重新绑定。
- 冻结输入 **1558**、生产代码 **54** 全部匹配；库 `mode=ro`、字节不变、无旁文件；127 探针持久副本一致；缓存复用、硬网络阻断、无 sender。
- 完整回归 **777 passed / 0 failed，退出码 0**；实现阶段 4 次失败/返工如实写入 `metering/development-attempts.json`，与最终报告分开，未覆盖任何旧报告。

## E. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/`：questions、candidate-pool/texts、packages、answers、paired-decomposition、diag01-comparison、reading-records(v3.1.0)+index、reading-validation、timeline-64、history-annotation、candidate-protocol、protocol-validation、validator-replay、freeze/probes、metering（含 attempts 与回归报告）、acceptance-table、manifest。

代码：`diag02b_offline.py`、`diag02b_r1_probes.py`、`tests/test_pace_diag_02b.py`。

## F. 局限

未自称验收通过；专家裁定未完成。机械校验证明标签/span/哈希/DB 身份/范围一致，**不证明引用在语义上支持命题**；60 条链接与 20 条额外事实仍需 Codex 逐条原文复核。50 题完整评估、中国原文、16-token 标定未完成，B/c/S 不冻结。
