# PACE-COORD-INTEGRATION-01-R1 独立验收：退回 R2

证据：`benchmark/results/pace_research/runtime/pace-coord-integration01-r1-review-20261103-v1/`。原交付、历史与既有验收不改。当前25项测试在隔离环境重复通过，仍未覆盖以下反例，不能作为整体关闭依据。

1. `validate_and_build` 对合法B1 + repeats=0的B2返回成功并创建协调目录。顶层manifest的B2题号不符、metadata schema哈希置零、protocol哈希置零也均成功。均用真实当前代码/材料/报告绑定生成验收，无生产HTTP。入口未调用完整规格行为校验，也未交叉绑定顶层与块规格。
2. 直接使用公共ValidatedContext调用run_gated：评分异常后2个stub HTTP，local hard_stop=true但global=open，下一预留成功；persist_hook异常后1个HTTP，global仍open，下一预留成功。不能依赖外层driver事后halt。report_writer异常后6个HTTP，返回hard_stop=false、三单元completed，global=open；当前下一预留只因前块未封存被拒绝，未由report异常停机。详见probes-v2-output.json。
3. 缓存明细混合反例：6 HTTP/3完成，本地3 exact+3 upper，全局6 exact+0 upper。金额虽相同，精确/上界含义被改变。_settle_into返回detail丢失upper_bound，协调适配层按缺字段默认精确。
4. 原交付309条request_model/response_model/remote id/endpoint已补齐，此项不再退回。完整数量闭环仍作为本地数量证据保留；不证明上述异常契约或真实效果。

评审脚本首版out_dir放在注册blocks目录外，导致bind_invalid，未触达评分/落盘注入。这是评审夹具错误，已用probes-v2纠正，首版保留且不计为产品失败。原库只读守卫与network strace已归档，生产模型请求0。

下一步只修公共门禁/立即停机/费用分类与反例测试。纯账本及其22测试继续冻结；本评审未扩大其既有验收范围。B/c/S、生产批次、专家/原文/余量标定状态保持未完成。
