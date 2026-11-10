# PACE-REVIEW-PACKET-01 独立验收：退回修订

验收对象：`diagnostics/pace-review-packet01-20261103-v1d/`，不改动已有交付。

基线保留：40 条 must_have / 10 题 / 三臂均有历史真实答案；791 次证据引用（46 个唯一 source/anchor）的 quote 均与源文本 span 相符；manifest 已列出的文件哈希一致。没有生成专家判断。

未通过：完整 40 行反例中，改 span、伪造 source、改 quote 并重算哈希、改 answer 并重算哈希、伪造全文哈希、改 must_have、重复行键、quote=null、删除证据、伪造 artifact/unit 哈希，11 类均被 validate_packet 接受。当前测试只写入一行，拒绝可能来自行数错误，不能证明篡改校验。另有28次证据引用（7个唯一题/臂/锚点）缺全文来源字段；JSONL只有命题级专家槽位，未区分三臂；缺 package 哈希及严格历史选择绑定。

证据：本目录 counterexamples/audit.py、audit.json、11份完整行数反例，以及实现/测试快照。原始 F4 助手原文诊断已验收，本次是新增的外部专家审核准备，不重开已关闭诊断。真实专家审核仍待外部输入。
