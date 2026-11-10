# PACE-REAL-PREP-01-R1：先完成真实入口与完整预检

DSH 实施，Codex 独立验收。attempt32 已由评审方 SIGINT 停止，退出130，非完成交付。其目录与全部失败记录保留，不续跑任何旧身份。原父任务 A（故障矩阵）保留为下一限定任务，本次只完成 B/C 与冻结测试恢复，禁止重复跑309。

## 已证实的反例

独立证据：runtime/pace-real-prep01-rejected-review-20261103-v1/。不修改这些证据。

1. 原6个 integration 测试文件被追加成9个，违反冻结要求。恢复 tests/test_pace_coord_integration.py 至 R3 独立归档原文件（SHA256 26d3e85efb950af4639d21b43b968f208d3df7cdc0b60f909fa0364b2b96b469）；新增测试放新文件。原22与原6测试均继续冻结。
2. load_release 只比较记录自带 registry_digest 与公开常量，攻击者复制常量、自算release_sha256即可通过；独立反例还使用错route、20.9预算、假report也通过。不能用自报摘要认证自报JSON，不能int截断预算，不能缺report时回退到自己。
3. preview 将B5改成未知题号、k=1/B=1/output=1仍ok=true；未校验真实metadata/cache/material/report/acceptance等。是字段清点，不是完整性验证。
4. 生产spec仅设置production_authorized=true，直接run_gated无context就进入_resolve_api_key；必须先于凭据/目录/网络拒绝。
5. CLI把manifest.blocks字符串当dict索引；正向测试只调用函数，没经过CLI。候选所有production_authorized=false但validate真实模式要求true，批准后还得改spec/hash，当前不可直接批准并运行。

## 先修边界，再跑任何HTTP

允许父任务四个源码与新增production_release/real_candidate/real_cli/专用测试；coord01_local本轮除必要帮助函数不继续改故障驱动。冻结ledger840f76、计量/选择/消息/Judge/评分、原库26文本、原22+6测试与既有产物。只授权恢复上述被改测试至原哈希。

审批实现用**固定源码绑定的评审登记位置**，不开放调用方路径覆盖或approve命令。推荐固定 reviewer index（run_id -> 实际release文件内容SHA256）与独立release文件；index是评审信任根，调用方candidate/CLI不能替换；运行代码只读，不自动创建或登记。实际index保持不存在/空，测试只monkeypatch隔离index/root。release记录自带registry_digest/selfhash不能充当登记。若选择源码allowlist，不得形成“改allowlist代码hash -> manifest hash -> release hash -> 再改allowlist”循环；固定信任根路径可避免这个循环，无需签名服务。

负向必须证明：隔离空index下，仅复制公开常量并自行生成approved release不能通过；未登记/错内容hash/错ID/错route/Decimal额度或请求数/任一spec/报告变化均在claim/目录/凭据/网络之前拒绝。批准绑定精确完整manifest+全部spec、acceptance、当前报告/代码/材料及路线，不用字段缺失回退。context在每块preflight与reserve检查release/index未变；撤销或替换后不得发送。

候选、审批、运行授权分开：候选 spec/manifest 的proposed与production_authorized=false是不可改写的事实记录；未来评审登记授权后，以外部已验证context表达运行权限，**同一候选字节/ID/代码/材料/报告即可执行**，无需先修改spec布尔值或源码。production_authorized=true的spec也不能单独授权。nonlocal spec（包括真实模式的loopback fixture）一律需要已批准公开context；direct run_gated必须先拒绝，不能先解析凭据。

## 完整候选与纯只读preview

输出新身份新目录 runtime/pace-real-prep01-r1-20261103-v1/。修正全五块候选、完整spec、全部准备验收文件、当前通过的本地报告/hash与完整代码清单。生产路线https://linxi.chat/v1，凭据仅变量名，不读取值。协议固定4f54c76a…下50题、五块、60/60/60/60/69、309；所有k/B/c/lambda/repeat/model/endpoints/output/safety/预算/动态Judge/+16估算/不重试停止封存字段必须实际一致，v3 metadata/cache/policy/真实材料文件内容hash有效。20美元只是官方折算候选，不是服务账单或花费授权。

preview复用实际公共验证的纯只读部分；不能把目录创建/CoordRun实例化夹在里面。验证所有spec/acceptance、实际引用文件与固定协议；不返回可执行context，不读凭据/DNS/HTTP，无执行目录/claim/ledger。坏后块、顺序、题号、k/B/输出、安全清单、价格、metadata实际文件/hash、cache参数或hash、protocol、报告hash/退出码、代码清单/当前代码、材料、路由、额度各有反例；逐一变体不可因另一个先决条件失败冒充目标命中。preview返回ok=false时CLI退出非零。CLI读取blocks按真实schema字符串，不偷换入口。

## 正向与独立可复核证据

先完成全部无HTTP反例和原22+6回归，再运行本轮新的local15以及**同一个公开CLI**在隔离假审批登记、假环境凭据、local_fixture=false的loopback fixture下15HTTP/6completed；与生产候选明确分开，fixture可以两块两题。调用CLI main(argv)并捕获exit是可以的，不得只测底层函数声称CLI通过。经共同run_gated/双账本/全局预算/封存，留存实际HTTP body、完整spec/acceptance/假审批记录、units/partial/global与local账本/closed，原始数与hash，全部进manifest。封存后不可重开。

guard和strace硬禁非loopback网络/原库写；生产registry仍空，生产候选只preview或无授权拒绝。所有实际依赖入CODE_FILES，包含coord01_local调用的runtime_ro01_local等实际代码，不漏新CLI/验证器/候选模块。报告和候选必须绑定最终稳定代码，最后一次源码变更后旧hash不能冒充当前。不得重复full309或重绑旧309证据。失败保留，用新身份；本次没有真实生产/嵌入/探针/付费授权，无commit/push。完成退出，等待Codex独立验收；父任务A仍明确未关闭。
