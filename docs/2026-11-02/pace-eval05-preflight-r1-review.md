# PACE-EVAL-05-PREFLIGHT-R1 独立验收：部分通过，不接受完成

已独立通过：1884冻结输入/54生产文件/原库哈希与旁文件核对；27登记产物完整；150选集与600 canonical哈希一致；70笔历史消息（含35笔生成的4种canonical哈希）与原账本逐笔一致，69 usage差值均为actual−reserved=−6，1未知；安全历史样本0，16-token不标定。上一轮11反例在传入冻结protocol的有效新接口上均拒绝。

仍须返修，机器反例见[证据](pace-eval05-preflight-r1-review-evidence.json)：

1. 实际run_gate._check_spec拒绝B1–B4：safety_judge=true但安全题单为空。spec_errors仍接受块假模型/错endpoint/错输出cap/空metadata/false安全开关，repeats=true冒充1、总题数1、删除frozen_inputs、cost_cap_is_authorization=true；更改caller protocol配合假模型也绕过。
2. 150个生成估算全部只算evidence_block_tokens+16，遗漏system/问题：首笔B1/PU-L1-001/P为7721，实际canonical消息逐段计数+16为8034，候选金额应0.0510025。schedule_errors接受输入0、假hash、金额0、删生成/Judge binding；单元arm与key不符也接受，省略protocol时跳过身份校验。
3. 块cap=1、全局cap=2：B1预留0.8并结算0.8后，再预留0.8被允许，块占用达1.6。NaN/超预留结算虽halt，却先减pending后抛异常，0.8占用消失为0、total=0，不能代表异常已知费用。
4. INPUTS常量和freeze-check仍读首轮1828清单；manifest写R1输入路径但declared/checked=1828。独立另查1884未漂移，不能替代实现应绑定正确版本。
5. 独立只读守卫下13 passed、1 error（退出1）：test_offline_equivalence经rebuild_offline→pace_metadata_rerun→load_metadata(store=None)仍构造原EvidenceStore读写+DDL路径。仅缩小测试范围不等于原库只读；旧14 passed报告保留但不足验收。生产文件继续不改，应修本轮离线加载/测试接缝并用守卫覆盖CLI与子进程。

评审边界更正：此前继承的独立重建脚本也调用load_metadata默认store，首次R1 token重建未加DB守卫，不能作为只读证据。保留这些尝试；本轮已用显式mode=ro、query_only查询store注入重新独立重建150/600，结果一致。原库字节/权限/旁文件未变不能反推没有写初始化。

历史70笔重建的实质修复保留通过；生产只读/全局协调/本地15请求仍blocked。候选20USD未授权，无PACE生产/嵌入请求、无批次重开/补跑、无提交推送。下一步由DSH执行限定R2，Codex独立验收。
