# PACE-DIAG-02B-R1 独立验收：部分通过，保留四项限定缺口

DSH 已正常退出。初次交付的两条原文假阴性均已更正；原 12 种损坏方式在新版合法记录上独立施加并重放，**正向通过、12/12 反例拒绝**。未用旧格式不兼容冒充校验修复。

独立重建 285 候选、30 包、三臂选集、四种 canonical 哈希及 F 均一致；20 行配对分解与从原单元 Decimal 重算一致，最大存储分解残差 4.24e-7。64 请求逐笔时间、保存 request ID、费用和 usage 与原 ledger 一致，末笔 ID=null、usage_missing=true，原 sent/error_kind 保留；历史未知不倒填。候选协议 Judge 时序、固定题目/安全清单、块顺序/算术和有限预算校验已修复。36 项 manifest 登记哈希一致。

仍不关闭 F4/DIAG-02B/父任务，原因是以下实际交付问题：

1. **36 条“未表达”命题仍被标 used_by_answer=true。** 每条命题复制整份答案的 cited_indices，不能证明这条命题被使用。例：001 中立位、008 准确性、004 图像记录；后者 P 甚至引用与该 evidence 无关的 266/489。需要分清答案引用过块与命题表达及对应引用，验证器也必须相应修订。
2. **引用有残句/标题。** 008 准确性只引 `may be`，真正“most accurate predictor...after 14 weeks”在下一页的 265；已选 264 不包含完整断言。003 的 `transthalamic (c) scanning` 和 `Transthalamic plane` 是图注片段/标题，不能单独支持丘脑归属。001 的研究入组时窗仍标支持临床命题，需要改为相关上下文并限制判断。
3. **已要求的附加事实尚未完整核对。** 007 S 的图像保存、A11 的“骨化干骺端”用词及两臂 FL 附加信息、010 A11 的条件宫颈测量和 S 的展开解剖没有逐项来源对齐。120 条 must_have 已有结构不替代这些内容。
4. **30 个 judge_payload 字段只含四分项。** 实际原 payload 含 scores/rationale/model，却配原完整 payload 哈希，需要保存完整原对象或明确缩减字段名与单独哈希。

机器证据：[pace-diag02br1-review-evidence.json](pace-diag02br1-review-evidence.json)。[R2 限定修订](../2026-11-01/pace-diag-02b-r2-task.md)只修以上残余，不重新改已经通过的生产链路。已完成的独立全套测试及冻结/网络审计结果以机器证据为准；即使全绿，也不能替代上述语义验收。

历史产物与负面评审保留，Codex 未修改实现。PACE 外部模型/嵌入请求无授权，新付费批次未发布，B/c/S 不冻结。
