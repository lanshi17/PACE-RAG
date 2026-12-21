# PACE-RAG 当前状态摘要（2026-12-01）

## 已确认

- PACE 与 ReMe 的职责边界已写入架构文档：PACE 是知识库与证据真值服务，ReMe 是问答阶段的上下文窗口优化器。
- 默认 `run_qa` 已切换为真实 ReMe 异步入口（同 `run_qa_with_reme`）；旧同步路径现明确命名为 `run_qa_local_experiment`，旧 `create_answer_workflow` 拒绝调用。通用 `AnswerWorkflow` 可注入任意优化器，不能单独保证 ReMe 必经。
- PACE verify 的生产 claim binding 使用证据显式 `index`；历史配对审计保留按渲染顺序的兼容入口。
- 两种 claim binding 入口已明确分开，并完成源码 AST 与文档一致性静态审计。
- 新 head-reserve preflight 在冻结前校验渲染 E 标签与锚点/来源/文本哈希；离线 verifier 支持严格校验后的相同消息复用，并拒绝错位编号。
- 跨框架配对条件比较现在按规范 JSON 校验，缺失字段与显式 null、布尔值与整数不会再被误判为相同实验条件；相关协议与配对门的 11 项离线回归已通过。
- PACE KB schema v2 现为每个 query facet 记录已选证据编号，ReMe 按这些编号判断上下文压缩后的覆盖变化，避免把无关文本中的共享词误当成分面证据；该指标是检索归属，不代表语义蕴含。v2 缺少映射时 fail-closed，仅显式 v1 响应使用兼容词面回退。空证据路径会校验归属、清除残留文本并记录 ReMe trace。对应工作流、分片锚点、localhost HTTP 与 RRF 本地回归 37 项通过。
- ReMe 生成提示要求逐行确认未覆盖分面、缺少角色和比较方；默认 `run_qa` 的 PACE 发布检查拒绝缺少确认的答案。旧 ReMePlus 提示、抽取式回退和 finalizer 使用相同的精确分面标记；旧 finalizer 只报告本地审计，`publication_ready=false`。通用 `AnswerWorkflow` 仍必须显式注入发布检查；旧 `create_answer_workflow` 已拒绝调用，本地实验使用显式兼容工厂。相关本地回归 135 项通过。
- 新增 v2 分面路由门：每个有候选的分面必须引用其归属证据之一，或明确标成证据不足；v2 映射缺失/损坏时拒绝发布。逐行路由词项大小写、引用标签和停用词处理已修正，相关离线回归现为 140 项通过；它只验证引用路由，不证明答案完整或语义成立。
- `incomplete_view_retrieval_experiment` CLI 默认加载经审核的 PACE 版本 sidecar；preflight 检查 sidecar 和 120/120 查询缓存，但不读取 Gold。版本感知回放 v5 与不带 metadata 的 v3 在 50 题上的 query/channel/RRF 候选签名完全一致，确认版本规则只改变选择阶段。planned-facets 对 question-only 的 claim overlap 差值 +0.0102（95% CI [-0.0049,0.0264]）、来源召回 +0.01（CI [-0.02,0.04]），仍未证明整体 superiority。已审核关系链把 `#426` 标为 comparative、`#542` 保持 primary support。
- 版本感知 PU-L2-019 2×2 中，rank-cap 或 reserve 都能选回 `#542`，该题 claim overlap +0.0182、来源召回 0.5→1.0、tokens -378；但扩展到 50 题后 head-only 仅来源召回 +0.01（95% CI [0.00,0.03]），claim overlap -0.0049，未通过 superiority。tail-only 无收益，head+tail overlap -0.0068。未启用全局 reserve，也未更改生产策略。跨 ReMe、PACE service、Coverage gate、RRF、预检与 selector 离线回归 **173 项通过**，Ruff 与 diff 检查通过。细节见 `pace-version-aware-selection-audit.json`。
- 新的 50 题已审核版本链 2×2 消融显示：保护继任来源候选的 claim overlap +0.0039（95% CI [0,0.0096]），来源召回 +0.01（CI [0,0.03]），均未证明优势；在非比较题中排除已替代版本平均省 126.54 tokens，但 PU-L3-032 的词面覆盖从 1.0 降到 0.9047。此策略仅作事后实验，不改变保留 comparative 证据的生产契约。相关离线回归 178 项通过。
- 对 PU-L3-032 进一步核对原文发现，词面下降源于移除的旧版 `#292` 含 `requires` 一词；保留的 2023 版 `#542` 在胎儿超声心动图适应证表中仍列出了三个心律情形和数值阈值。该题下降不能直接证明遗漏临床内容，也不能据此推广旧版排除策略；词面指标会跨片段拼接匹配，不能证明语义支持。逐项结果见 `pace-pu-l3-032-lexical-regression-review.json`。
- 50 题冻结消融的词面指标审计发现：基线 180 条 claim 中 33 条含仅由子串匹配的词项，80 条的精确词项分散在多个锚点；原指标、精确词元并集、最佳单锚点均值分别为 0.8731、0.8377、0.7511（按 claim 加权）。词形变化及多来源支持会影响这些数字，不能当作语义正确率。详情见 `pace-lexical-metric-audit.json`。
- 同一消融按题等权做三种词面代理的配对敏感性分析，所有策略的 bootstrap 区间都包含 0；保护继任来源的平均差分别为 +0.0039、+0.0029、+0.0050。PU-L2-028 在最佳单锚点代理下回落而在词元并集上升，需原文核验。分析见 `pace-lexical-metric-sensitivity.json`。
- PU-L2-028 原文复核发现指标分歧来自 LVOT/3VTV 词项从旧版 `#297` 的单锚点匹配转为分散在 `#538/#541`，这不足以判断临床支持。另有 gold 表述“常规孕早期扫描不应使用 Doppler”与 `#397` 关于 11+0–14+0 周在特定临床指征下可常规使用的表述存在适用范围差异，需临床专家裁决；未修改 gold。见 `pace-pu-l2-028-metric-disagreement-review.json`。
- 生产 reviewer release 目录不存在，因此没有已登记的生产发布。
- 当前没有 pytest、Judge、配对框架或其他 benchmark 后台进程。

## 未确认

- 此前较宽的 ReMe/PACE 相邻回归报告 57 项通过；本轮空上下文与分面归属针对性回归报告 37 项通过。运行包 wheel 构建及隔离导入已验证，但生产发布仍未登记。
- head-reserve Judge 已停止于 17/48，无法支持完整答案级晋升判断。
- 24 条生成答案的 gold-blind claim-binding 筛查中，两臂各有 6/12 题出现至少一个风险主张，配对无不一致题；按主张条数计 head-only 16、baseline 14 的差额受答案长度影响，不能据此判定质量差异。
- 上下文效率审计显示 12 题中 10 题 token 数持平、2 题减少，平均减少 40.67 tokens、中位数 0；仅是描述性压缩信号，不代表质量提升。
- 没有 reviewer release 登记，不能宣称生产部署已批准。

## 约束

本地离线测试已获授权并完成；不启动模型请求、外部 HTTP、配对评分或发布流程。生产默认检索和上下文策略保持不变。

- HTTP PACE verify 的 `claim_binding` 序列化、客户端恢复和 ReMe 发布门消费已通过 localhost 往返测试。
- ReMe 重排 SearchResponse 后会基于实际优化证据、coverage、budget 和 trace 重算 fingerprint，避免沿用重排前快照摘要；本地上下文优化回归测试验证了指纹稳定性。

- 此前 ReMe Coverage/角色/预算相邻回归报告 57 tests passed，Ruff 和 diff 检查通过；EvidenceStore 稀疏编号、重复编号 fail-closed 和 localhost HTTP 往返均已覆盖；完整 head-reserve 配对 Judge 仍未完成。
