# PACE-DIAG-02B-R2：命题引用、完整引文与额外事实的最后限定修订

状态：已发布，只补 DIAG-02B/R1 原有验收义务。DSH 实现，Codex 独立验收。依据 [R1 评审](../2026-10-31/pace-diag02br1-review.md)、[机器证据](../2026-10-31/pace-diag02br1-review-evidence.json)。新目录 `benchmark/results/pace_research/diagnostics/pace-diag02br2-20261101-v1/`，说明 `docs/2026-11-01/pace-diag-02b-r2-delivery.md`。先前两个交付目录、文档、报告、阅读版本不改。

R1 已关闭的通过项保持：原 12 例在合法 v2 阅读格式上独立重放均拒绝；30 包四哈希/选集/F、20 配对分解、64 时间线实际核对；两条原文假阴性已更正；候选协议补齐 Judge 时序和数值验证。不重新改生产代码、选择、评分、预算、gold、源文、v3 元数据或价格。

## 1. 明确区分整份答案的引用与命题级表达/引用

R1 有 36 条 expression=absent 却 used_by_answer=true，因为从整份答案的 cited_indices 生成了每个命题的 used_anchors/labels。例：PU-L1-001 中立位和 PU-L1-008 准确性都未表达，却标为使用；PU-L1-004/P 未提图像，甚至列出与该项 evidence 无关的 266/489。验证器还强制接受这种错误关系。

新阅读 schema 将两层分开：

- 整份答案层保存 `answer_cited_anchors`、实际引用标签与全文 span/quote/hash；只表示答案确实引用过这个块。
- 命题层保存表达（explicit/partial/absent）、已核对的答案 span，及 agent 判读的 `claim_citation_links`。每条 link 包含实际答案引用标签及标签的精确 span/quote/hash、原 claim 表达位置、引用作用范围说明、对应源文/anchor/quote 身份。机械验证标签存在且映射原包，不冒称代码能证明引用真的支持语义。
- absent 命题没有表达/引用链接，命题级 used=false；不能从全答案引用自动推导已使用。partial 只链接实际表达部分，不能把缺失部分也算被引用。即使相同 chunk 被答案用于另一句话，也不能据此把当前命题记为已使用。未引用的明确表达可独立记录，不能硬凑引用。
- 验证器拒绝 absent+claim_used=true、错标签/错引用 span/错包映射、把别的命题引用移来冒用、无作用范围说明及新旧同名含义混淆。使用标签的语义关联由 agent 判读并经 Codex 阅读复核。

## 2. 补齐实际支持句，不能用标题或未完成句证明结论

- PU-L1-008 准确性项当前只引 `...HC alone or HC plus FL may be`，句子在页 4 才接 `the most accurate predictor of gestational age after 14 weeks`。以两个精确片段或包含页间内容的 span 关联完整句，分别注明 pool/selection；anchor 264 三臂入选，265 已召回但三臂未入选。不能把残句在包内说成完整准确性证据已进入包。
- PU-L1-003 丘脑项的 `transthalamic (c) scanning` 与 `Transthalamic plane` 仅为图注/标题，补实际把 thalami 列为该切面 landmark 的正文或图中可核对文字。解释已选 269 的列表描述脑部多个平面，不能把一串名称当作已经明确逐结构平面归属。
- PU-L1-001 精确窗口项将研究入组时窗标为相关上下文，不冒充 NT 临床要求；当前已找到 ISUOG 正文的 11+0–14+0/CRL 45–84，保持有限判断并区分图注/CRL/NT 段落。不得声称已证明 gold 错误或临床正确。
- 检查全部 40 项其余引用是否同样有残句/标题/主体省略；需组合的证据明确组合，而非让读者猜到下页。重复来源同要求可列多个，入池/选集不能由某一遗漏锚点推及全部同义片段。

## 3. 补齐 R1 已明确要求、仍漏掉的额外事实

不重新评价评分，只对保存答案中的原句作来源核对：

- PU-L1-007：S_mmr 的“保存图像”对应 anchor 264；A11 的“骨化干骺端”用词与 ossified diaphysis 区别（理由中区分答案其他位置又写骨干，不武断把整份答案判错）；A11/S 两臂都包含的入射角/旧曲线表述分别登记或共享语义输入并逐臂定位。
- PU-L1-010：A11 同样有条件宫颈测量；S_mmr 有展开的颅脑、面部、颈部、胸部、心脏、腹部描述，逐项/可合理分组核对 actual cited 269/270 等原文，含相应范围、是否属于常规/条件项。原 120 must_have 判断不替代这些附加事实审阅。
- PU-L1-004 EFW、PU-L1-006 肋骨的孕期限定、PU-L1-009 双胎范围已正确补上的内容保留，按新版命题链接再验。

每条额外事实和 must_have 同样标 agent-authored/agent_reviewed=true/expert_reviewed=false，答案与源文定位完整。使用 related-context/support/insufficient 等有限结论，不因没有专家而机械 unknown，不改临床 gold。

## 4. 交付和反例闭环

`answers.json` 的 `judge_payload` 现在只放四分项，实际 payload 还含 scores/rationale/model。改为完整原对象并核对原 payload 哈希；若另存 scores，清楚命名，不能把缩减对象配原完整哈希。原 rationale/分项/response 身份可独立回查。

R1 全部产物、初次评审脚本/源码已冻结；可修改当前独立诊断模块、诊断 probes 和其测试，新增离线依赖。新阅读版本明确 supersedes v2 路径/hash。新入口、manifest、当前指纹、报告和反例均在新目录，失败报告保留不能覆盖后伪装首轮通过。只用 readonly URI、缓存资产、硬网络阻断、无生产发送路径，原探针/历史哈希前后核查。不要清理、覆盖旧临时探针或失败输出。

自动测试必须包括上述命题误用与引用反例；独立正向 v3 阅读和 12 旧损坏方式都测试，CLI 非零/零有效输出/目录冲突零写入保持。Codex 逐项审阅文本关联并复验当前代码/完整回归后才关闭。PACE 外部生成/Judge/嵌入 0，无生产批次，不重开补跑，不提交推送；DSH 实现助手的已授权调用单列。完整 50 题真实开发评估、专家、中国原文、16-token 标定继续未完成，B/c/S 不冻结。
