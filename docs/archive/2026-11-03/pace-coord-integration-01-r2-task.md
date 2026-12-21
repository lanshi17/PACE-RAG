# PACE-COORD-INTEGRATION-01-R2：先关闭公共入口反例

状态：发布，DSH实施，Codex独立验收。先读本日r1-review及其证据脚本。承接原INTEGRATION-01任务，历史失败不覆盖、不删改；不得自评父任务完成。

允许修改pace_eval.py、run_gate.py、coord01_local.py、coord_coordinator.py、test_pace_coord_integration.py；可新增专用集成测试。coord_ledger.py及test_pace_coord01.py冻结（3cc70495…/e9561a87…）；BudgetLedger/官方价/qa_unit/选择/评分/数据库及文本保持冻结。若发现冻结代码阻塞，交付反例并停下该依赖，不绕过。

## 本轮必须关闭

1. validate_and_build在创建协调执行目录/registry claim/账本前验证**所有**块完整行为规格，统一现有_validate_run_spec和verify_run_gate，交叉核对manifest block_questions、请求逐笔顺序、arms/repeats/safety、模型/价格、metadata/cache/policy/protocol与spec/固定输入。顶层非法生产标志也拒绝。spec/manifest深复制，后续调用不得因外部可变引用绕过。合法B1+坏B2（repeat0/不支持模型/重复或未知题/顺序变化/安全缺失）、顶层题号/metadata/protocol/cache漂移分别证明零协调目录/claim/ledger/HTTP。每个反例先构造可通过的基线，再只改一项；不要用同时缺验收+空spec的宽泛raises掩盖目标路径。
2. 协调模式run_gated在创建块目录前校验context仍open、block执行顺序、spec/acceptance绑定、out_dir为注册coordination/blocks/block路径、request_index_base与累计计划一致；halted/closed/错误块/错index/伪造bool/裸CoordRun均零新块目录/ledger/HTTP拒绝。保留既有不带coordination的兼容契约，不要借改动重开旧批次。
3. **直接run_gated自身**在评分、任何partial/persist、report写入、local reserve/settle、readonly/state/seal等首异常立即halt；失败留存也可能失败，halt必须先于失败报告写入且不能被吞掉。外层driver不是安全边界。三种请求位置local settle异常都保留未知占用/答案与usage、全局不可再reserve；故障返回状态/封存/driver退出一致，report失败不得正常成功封存下一块。至少两个合法块，B1注入后B2无目录/ledger/HTTP；直接入口返回/抛出后再调用reserve验证拒绝。
4. global exact/upper/unknown必须与local官方折算结果逐笔一致，不从缺字段默认exact。复用官方函数或透传真实detail，不改官方计价。混合场景至少3 exact+3 upper，另含unknown变体，金额及标签语义一致；正常响应来源保留。HTTP异常无远端id时不得把本地request_key冒充远端id（账本层若阻塞，单独报告）。
5. 有效、可重复、无污染的反例测试；registry根只在fixture范围monkeypatch并恢复，不借其他测试全局泄漏获得通过。独立运行集成测试两次均通过。新增检查不能靠bool标记自证，失败用例不能同时因无关前置失败。

## 执行与交付

新目录`benchmark/results/pace_research/runtime/pace-coord-integration01-r2-20261103-v1/`，交付source hashes、focused-tests与每个反例JSON（当前代码/完整规格/acceptance/HTTP/两个账本/下一预留结果）、guard/strace、manifest、delivery。**先只跑小反例和两块15请求，所有项通过后才跑新full309；任何未闭合项不跑full，列明阻塞退出。**full仍须150完成、600 canonical hashes、50配对、309逐笔body/canonical/global/local/来源绑定；生成和两个Judge均核对，不把缺canonical字段当已核。异常至少两个块，未来块not_started可在协调报告体现，不创建块账本。

只允许loopback stub/假key。生产模型/Judge/嵌入/路由探针/付费批次0；不commit/push，不改旧封存/探针，不重新绑定旧批次。US$20候选不是授权。完成退出待独立验收，无人为时间限制，不省略必要反例测试。
