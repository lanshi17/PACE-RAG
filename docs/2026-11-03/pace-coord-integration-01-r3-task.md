# PACE-COORD-INTEGRATION-01-R3：绑定、未知远端标识与有效回归

DSH实施/Codex独立验收。先读本日r2-review及独立归档preflight.py、settlement.py、tests.py、independent-messages.json。R2已关闭的正确分支保留；本轮不跑full309，不改写历史交付/封存/探针。

允许改coord_coordinator.py、test_pace_coord_integration.py；如确有必要可改pace_eval.py、run_gate.py、coord01_local.py且逐项解释。**明确解除coord_ledger.py中settle事件request_id回退这一处冻结**：仅移除远端id缺失时用rec.request_id替代的逻辑，request_key仍保留本地身份；其余账本逻辑和既有22项test_pace_coord01.py保持冻结。新测试可放独立文件。旧LEDGER验收保留原范围，本次新增远端未知标识契约单独验收，源码新哈希如实登记。

1. 顶层pool_cache path/hash与实际参数文件resolve路径、sha256及policy一致；顶层metadata.dir与各块spec、实际文件目录一致。任一漂移（hash/path/dir）在创建registry claim/coord目录/ledger/HTTP前拒绝。顶层信息不能仅供展示。
2. 每块非空question_ids均存在于固定50题协议、默认数据集、当前检索快照；跨块题号不得重复。PU-L1-999一致修改spec+manifest+request_order+合法新acceptance后必须发送前拒绝；不能让未知题在run_gated建目录后才KeyError。保留合法小子集与50题协议全部合法题的基线。
3. unknown remote id持久化为null，同时request_key不空，异常三态和未知金额/保守占用不变；正常remote id仍来自响应。用真实loopback断连+双账本验证，另测传显式远端id及None的纯账本事件/inspect。不得加占位字符串，不把本地键当远端id。
4. 修正集成测试：先start stub，用它真实base_url构造spec/manifest/acceptance；异常hook有计数spy，并断言触发次数、实际HTTP数（scoring2/partial1/report6）、具体失败来源、global halted、下一reserve拒绝、B2无目录/ledger/HTTP。伪造context/裸CoordRun/未注册块等测试使用完整有效spec/acceptance并给block_id，确保拒绝来自目标检查。registry fixture用monkeypatch隔离并恢复；测试独立连续跑两次都通过，无真实registry污染。不要只改uuid掩盖隔离问题。
5. 本轮仅focused反例、三位置local settle IO、mixed/unknown、两块15 HTTP/6 completed与必要回归。先所有focused通过，再小15。每项材料绑定当前完整代码清单；guard+strace，退出码能反映断言失败。完整309历史证据以路径/hash引用，不能改旧manifest指纹伪装为当前重跑。完成退出待Codex验收，再单独发布最终闭环任务。

新目录`benchmark/results/pace_research/runtime/pace-coord-integration01-r3-20261103-v1/`，交付tests报告、逐场景反例JSON/HTTP/双账本、代码diff/哈希、完整冻结核对、manifest、同日delivery。新增冻结见r3-inputs/release。

零生产生成/Judge/嵌入/路由探针/付费，无commit/push。原库和26文本只读不变。真实50题/专家/中国原文/16-token/B/c/S仍单列，不自评全部完成。无人工时间限制，必要测试不可省略。
