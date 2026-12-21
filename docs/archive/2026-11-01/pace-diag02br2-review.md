# PACE-DIAG-02B-R2 独立验收：部分通过，仍不关闭

R2 正常退出，自测 775 passed；37 项登记产物哈希一致，1459 冻结输入与 54 生产文件无漂移。v3 的 absent 命题不再被自动标已使用，完整 Judge payload 和跨页正文已交付。已通过的结构重建、配对分解、64 时间线和候选协议保持。

独立验收复现了以下剩余问题，完整回归不替代这些反例：

1. 正向 v3 记录通过，但链接 source 改为另一真实来源、有效引文改在锚点外、负数 char_start、伪造 source_text_sha256 四例均仍被接受。当前 _check_link 只核 anchor ID/quote hash，未绑定 DB source 身份、来源文本哈希和锚点边界；非法范围会绕过正文切片比较。交付说明声称已验证这些内容，与实际不符。必须在 must_have 与 extra 的同一实际入口拒绝。
2. 第 10 题 S_mmr 腹部句被误记为 citation_scope_mismatch。实际 E4→anchor 270、page 9、source span [39019,39106) 包含完整“The presence, situs and shape of the stomach should be examined (GOOD PRACTICE POINT).”（精确换行/空格见机器证据）。该锚点已入选，不能只读胸腹过渡段就断言胃内容不存在。
3. 第 2 题 item 2 把整体心脏大小与心室相近当成四腔完整对称。P 未明确心房近似等大，应作有限覆盖；A11 开头“四个腔室及其相对大小”可作表述差异单独判读，但当前保存的表达 span 仅是整体心脏 1/3，却将另一个心室段落的 E1 链接也挂到该 span，且完全相同链接重复。须按实际表达定位并说明层次，不能推论心房已表达。

[机器证据](pace-diag02br2-review-evidence.json)与原始反例/源码留存于 review 目录，R2 交付不覆盖。由 DSH 执行 [R3 限定任务](pace-diag-02b-r3-task.md)，Codex 复验后再决定关闭；未授权 PACE 请求、批次或重开，B/c/S 不冻结。
