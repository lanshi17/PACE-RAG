# PACE-EXTERNAL-INTAKE-01-R1：接收字段和来源更正

用户确认暂未具备真实外部输入，只整理接收清单。DSH实施，Codex验收。只新增 benchmark/results/pace_research/data/pace-external-intake01r1-20261105-v1/ 和 docs/2026-11-05/pace-external-intake01r1-delivery.md；旧交付/代码/测试/审核包/DB/历史/批准均不改。继承父任务全部零请求/无判断/无消息/无私钥/不提交/不推送约束。

先读pace-external-intake01-review.md与review目录audit.json。父版120槽索引已独立通过，保持逐字节相同。修订：

F1：required-inputs.slot_reviews精确列当前expert_sidecar.REQUIRED全部14字段，字段名必须reviewer_signature_or_attestation；清楚写schema/version及包hash。新增signing-contract.json与README说明：UTF-8 json.dumps(ensure_ascii=False,sort_keys=True,separators=(',',':'))完整record去唯一签名字段后字节，Ed25519标准签名，签名值为ed25519:加base64签名字节，公钥格式为base64编码32字节raw Ed25519公钥；绑定完整record、包/槽/答案/证据/判词/依据/身份/时间；不得把完整record外的字段排除签名或以摘要替代。仅描述合同，不生成任何密钥/签名/判词样例。身份和授权须独立确认。区分可以收集材料与当前生产导入关闭；当前无信任根/包created_at，不能接受，外部签名前须先确认未来可信包/固定身份/签名协议，不让旧包签名自动迁移。六类判词简短定义，明确未表达/措辞差异/证据不足/无法判断由真实专家阅读判断，不由关键词/分数决定。

F2：PDF issuing_body未知改null，journal字段仅从已核实identity-review.json逐字取值，引用记录路径/sha/JSON位置；勿从期刊推发布机构。PDF身份记录加入实际冻结索引；不联网猜字段。

F3：source-gaps完整登记source-family-review.missing_sources三项（ISPD 2015 statement、China screening 2022、ISUOG mid-trimester prior version），未知正式题名/机构/原件保持null，所有依据均有路径/真实sha/JSON指针或段落定位；区分确认存在的心脏三版与未知临床命题/当前有效性。中国占位ID的dataset定位给真实question_id与JSON路径，不凭空声称出现在题目中。

保留父版time-binding-proposal的proposal/null/不迁移边界；补readiness中可信未来包时间/签名合同确认前置。只新增新目录，先安装guard再导入；strace network/openat。重做当前全部冻结核对，manifest完整哈希、代码/sidecar/schema绑定、机器复算与命令保存。verify脚本实际读取落盘json对比完整字段集合、来源hash/位置、签名合同和判词enum，不能仅从内存构造即写ok。无必要新增pytest/功能代码。临时文件用/data，不清理已有guard/旧探针。完成退出独立验收。
