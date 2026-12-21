# PACE-EXTERNAL-INTAKE-01：真实外部输入接收包

DSH 单任务整理，Codex 独立验收。先读2026-11-04 tracker-r5、sidecar R3验收、2026-11-02 methodology-reference-plan、PDF身份记录。此任务只完成外部输入交接材料，不能把材料准备写成真实审核完成。

只允许新增唯一交付目录 benchmark/results/pace_research/data/pace-external-intake01-20261105-v1/ 和 docs/2026-11-05/pace-external-intake01-delivery.md。不改任何现有代码/测试/材料、R4包、数据库/26全文、历史账本/生产批准；不创建生产目录/账本/claim，不运行模型/嵌入/网络/路由探针，不发送邮件或消息，不提交推送。无需新增功能/代码或pytest；可用新目录中的只读本地脚本生成与自检材料。先装guard再导入本项目模块，全程strace network/openat；临时文件放项目tmp或/data，不清理共享guard/旧探针。

交付：
1. README.md：交接顺序、真实专家独立性/职责/利益冲突/分歧仲裁，明确身份、公钥及授权应经独立渠道核对；绝不索取/生成/保存真实私钥，不把调用方自报roster或公开摘要当认证。只准备材料，不向任何人发送。说明收到真实资料后另发信任接入工程任务，当前validate_sidecar/import-preview仍accepted=0。
2. slot-index.jsonl：从固定R4生成完整120槽索引；每项精确包含slot_id/question_id/must_have_index/arm、package_manifest_sha256、answer_sha256、当前evidence_digest与原包相对引用；不得添加verdict、reviewer、审核时间或agent_reviewed等判断字段，不复制填充审核表。按R4原顺序；10题/40must_have/3臂各40精确复算。
3. required-inputs.json：真实外部审核者身份/资质/角色/利益冲突/独立确认公钥、资格授权与确认记录，真实逐槽判断/原文basis与时间/完整签名，缺失中国原文身份及原件，服务方M8材料，逐项登记purpose/required_fields/status=awaiting_external_input/acceptance_boundary；所有真实值null、不造姓名公钥或外部证明。不得保存私钥。枚举六类R4 verdict，区分表述差异/未表达/证据不足/无法判断；分数不能替代判断。
4. time-binding-proposal.json：R4 manifest无created_at事实，不能用mtime猜历史创建时间，不能改旧包。给未来新唯一包的设计提案：与旧包sha及槽/答案/证据绑定，可信固定发行时间及来源待确认；发行时间不冒充旧包创建时间，旧时间审核记录不可自动迁移，需明确另行审核/批准协议。status=proposal_only，trusted_time=null，new_package_id=null，不创建新审核包或信任根。
5. source-gaps.json：从已有本地缺源记录提取有依据的缺口与原记录路径/哈希；至少China-screening-2022身份未确定，20250725163640.pdf是2022方法学原则而非中国产前筛查指南；正式题名/机构/原文身份不确定处null/unknown。不得联网或用年份猜源，不把两条已核实替代关系解释为版本双方原文都齐备。可区分家族缺源与R4已有可追溯原文。
6. readiness.json：prepared_for_external_handoff=true、expert_reviews_completed=0、pending_slots=120、production_ready=false、production_authorized=false、production_requests=0；依赖与下一任务触发条件明确。不把US$20候选当授权，不把50题本地309请求当真实评估。
7. verification.json、freeze-audit.json、guard-run.json、strace、manifest.json：机器复算120唯一槽/10题/40命题/三臂各40/逐项原包hash和evidence摘要，所有新文件哈希、冻结索引全部无漂移、当前代码/sidecar/schema绑定；记录真实执行脚本和命令、guard先于导入，未发请求。自检输出为完整机器结果而非自称通过；manifest不自包含哈希。保留网络/写入安全失败证据。完成退出由Codex独立验收。
