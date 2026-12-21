# PACE-REVIEW-PACKET-01-R1 独立验收：退回

R1 外部答案/证据主干绑定和120槽结构进步有效；基线40行/120槽通过，原11反例已有针对性拒绝。但仍不足以完成审核包。

独立复测在合法完整包上重算manifest：CSV答案、CSV专家判词、slot.question_id、difficulty、artifact_path、evidence_index、空schema、空manifest、伪造integrity明细、额外arm，10例均误接受。slot_id单独改动被CSV集合不一致拒绝。这些反例都没有破坏40行及120槽前置。源代码哈希fb1cbbc3cc9afcd3423c273ac079e022c5e72edf80170f389d2ad38893536c72。反例、报告、原代码与真实运行guard/strace已存档。

代码逐字段白名单遗漏了身份与来源字段，CSV仅检查slot_id集合；schema仅检查review_slots存在；manifest可为{"files":{}}；完整性报告只验ok/错误数。CSV还遗漏must_have原文和审核者依据字段。无公开validate CLI，缺映射未统计，交付guard为写死0的描述而非运行记录。

保留有效791摘录与历史输入，不重开原F4诊断。R2只补审核包合同，不改生产链。
