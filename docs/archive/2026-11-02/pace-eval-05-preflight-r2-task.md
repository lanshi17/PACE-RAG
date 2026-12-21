# PACE-EVAL-05-PREFLIGHT-R2：只读边界、完整消息与状态占用修订

状态：已发布，DSH 单任务实现、Codex 独立验收；零付费额度。先读 R1 [独立验收](pace-eval05-preflight-r1-review.md)、[机器证据](pace-eval05-preflight-r1-review-evidence.json)及持久评审目录 `benchmark/results/pace_research/eval/pace-eval05-preflight-r1-review-20261102-v1/`。R1 初始源码已在该目录 r1-source/ 封存，旧产物、失败报告、原探针均保留。

只可改 `benchmark/pace_research/eval05_preflight.py`、`tests/test_pace_eval05_preflight.py` 及必要新独立离线依赖/相关测试。54 生产 runtime、已验收诊断代码/测试不改。不运行旧全套，无 PACE 生产/嵌入请求、探针、新生产批次、旧批次重开/补跑、commit/push。DSH 助手推理沿用已授权 Qwen 路由。原库只允许 SQLite URI mode=ro，不执行原 EvidenceStore 构造、不改权限/锁/旁文件。

新输出 `benchmark/results/pace_research/eval/pace-eval05-preflight-r2-20261102-v1/`；说明 `docs/2026-11-02/pace-eval-05-preflight-r2-delivery.md`。冻结范围由本轮 inputs.json 实际确定，不能读旧1828版本再声称核查新版。

## 1. 先修离线/测试的真实只读边界

R1相关测试虽仅14项，仍通过 rebuild_offline→pace_metadata_rerun.run→load_metadata(store=None)→EvidenceStore(original)走读写初始化。独立审查守卫实际得到13 passed/1 error，失败和栈在评审档案 pytest.txt。不能只声明“不跑旧fixture”或以DB hash未变作通过。

本轮独立离线实现可利用 load_metadata 已有 store= 接缝，传显式mode=ro/query_only查询对象；metadata_run.run没有store参数，不可仍默认调用它。须覆盖两个加载点及CLI/测试/子进程；不得改冻结生产文件、不得假称生产只读已就绪。新实现请用SQLite audit hook在连接前拒绝原库一切非URI mode=ro打开，记录实参；对子进程同样保护或用跟踪证明原库仅O_RDONLY、无DDL。只读查询原库/原文均可。独立只读重建参考 `rebuild50-tokens-ro-independent.py`，其150/600已与冻结基线一致。

## 2. 草案完整字段/类型与实际门禁兼容

B1–B4安全题单为空，safety_judge必须false；总规格/B5为true。不得改冻结题单。实际run_gate._check_spec对总+5块逐一兼容核验，只审schema、不生成真实验收/账本。

spec_errors须完整验证总/每块冻结行为字段（模型/端点/价格/输出cap/参数/repeats/元数据/材料哈希/安全/未授权/题数与请求数等），不是只验证total或少数块字段。严格区分bool与int，repeats=true不得冒充1。候选cap授权标志也必须false。API不能接受调用者改protocol再同步改spec绕过冻结身份；默认或显式protocol都要对固定源验证，不能只CLI文件hash校验。

真实重放R1档案反例：块假model/错endpoint/错output cap/空metadata/安全开关、total题数1/repeats=true/删frozen_inputs/cost_cap_is_authorization=true以及调用者fake protocol。测试应独立替换块字段，避免build_specs共享嵌套dict导致同时改total而假装覆盖块检查。保留之前11反例的有效新API测试。

## 3. 全消息生成估算与调度绑定

生成输入必须从本次重建 package.canonical_messages() 逐段count_tokens求和+16，不能evidence_block_tokens+16。所有150笔都要正确；参考首笔B1/PU-L1-001/P raw8018、输入8034、完整4096输出cap/官方价金额0.0510025。150笔独立期望在评审档案 `rebuild50-tokens-ro-independent.json` / artifact-review.json；不能读评审期望直接抄成实现输出。

保留600个canonical哈希；区分canonical JSON摘要与reserve用join文本摘要，字段命名与说明清楚；金额用Decimal精确重算。生成仍是候选发送前估算非真实预留，两个Judge runtime_required、实际发送前才有动态预留，不填空答案。

计划最终校验必须拒绝生成input=0/假hash/cost=0/缺binding、Judge缺runtime_required、output cap错；完整验证unit字段与其逻辑键/step的一致性（arm=EXTRA不能只因unit_key正确就通过）。省略protocol也不能跳过身份校验。可显式区分原始计划与最终绑定阶段，最终CLI与验收不得用弱检查；任意最终验证失败不得写有效输出，不能readiness写死pass。有效输入仍150/309、块60/60/60/60/69、顺序不变。

## 4. 预算异常不能丢失占用

每块与全局均累计pending+known+unknown。cap全局2、B1=1：reserve .8→settle actual .8→再reserve .8必须拒绝；已结算金额不得从块上限消失。未知金额同样保留。

非法/超预留settle要原子维护状态并硬停，不能先pending-=amount再抛出而使occupied/total归零。保留原预留或显式异常占用；若已知actual大于reserve，实际已知费用不可伪装为0/低于actual，需记录已知actual并显式over_cap/over_reservation、停机。NaN/Inf/bool/负值、未知handle/重复结算、同键重试、pending闭块/闭块重开均有清晰拒绝/硬停契约，事件能重算，不只手填all_hold。异常后的当前块与后续块均不能再预留。

## 5. 真正绑定本轮材料并保存准确报告

模块CLI/检查/指纹/manifest使用同一本轮inputs，记录它的path/hash/实际count，与本轮release一致；R1当时实际只查1828且manifest路径指向1884的局限保留不改写。新报告只跑受影响模块/新增依赖测试，带实际退出码、报告hash、代码hash、守卫/跟踪材料；旧14/791及失败报告不覆盖。

1884及新增冻结材料、54生产文件、127探针、原库hash/权限/旁文件核对；150选择/token与600canonical哈希不变，v3 per_question逐字节一致。历史70重建、69差值−6/1unknown/安全分母0保留实质通过，可复核但不要再改变口径；16估算、无标定。

生产只读/跨块协调/本地新15请求仍允许且必须明确blocked，本轮不改生产runner、不借测试补丁宣称就绪。20USD候选不是花费授权。完成所有上述实际反例/保护运行后再自测交付退出，Codex独立验收。
