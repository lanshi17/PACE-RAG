# PACE-COORD-INTEGRATION-01：公共编排、全局门禁与跨块异常传播

状态：发布。PACE-COORD-LEDGER-02-R2 账本层已独立通过，证据见pace-coord-ledger02-r2-acceptance.md。DSH实施，Codex独立验收；生产仍无授权。

## 冻结与权限

仅可修改`benchmark/pace_research/pace_eval.py`、`benchmark/pace_research/run_gate.py`、`benchmark/pace_research/coord01_local.py`，可新增公共coordinator/driver和新测试。已通过账本`coord_ledger.py`及其22项测试冻结，不能改账本迁就集成；其他52运行源码、BudgetLedger/官方价/qa_unit/选择/评分/只读库、所有历史/失败/封存/评审产物冻结。新代码和新依赖完整登记。新产物`runtime/pace-coord-integration01-20261102-v1/`，说明同名delivery。

## 必须关闭

1. **公共入口与完整规格门禁**：新公共 coordinator 只接受已注册、manifest 完整且代码/材料/metadata/cache/policy/报告绑定一致的块。先验证所有块和所有 acceptance，再创建任何执行目录、账本或HTTP；坏后块、重复题/请求键、cap/请求数/顺序不一致、spec/hash/报告漂移、生产非loopback或未授权均零执行目录/ledger/HTTP。不得只在local driver中实现；直接调用`run_gated(coordination=...)`也必须经过公共preflight和停机。
2. **真实双账本来源透传**：每笔 global reserve→local BudgetLedger reserve→实际loopback stub HTTP→local settle→global settle，顺序不可绕过。settle传入并持久保存真实remote request_id、response/request model、endpoint、HTTP状态、usage、sent三态、error证据、exact/upper标签；本地request key单列。完整正常运行的global events逐笔不可有response_model/endpoint/request_id空值（仅stub协议明确无值的异常才可unknown）。消息/本地seq/ledger路径绑定可回放，body、canonical、两个账本摘要309/309一致。
3. **全局首异常传播**：生成429、答案Judge解析/usage、Safety解析/usage、unknown发送、超预留、local/global reserve/settle真实IO、评分、partial/report写失败，任一首异常立即协调halt；当前块保留答案/usage/payload/占用并异常封存；未来块`not_started`且不创建本地ledger/不发HTTP。合法负面安全仍completed/final0。直接调用run_gated注入score_fn失败后，下一reserve必须拒绝（LEDGER已保证halt，集成不得吞掉）。故障至少两个块，实际hook而非只看最终units。
4. **块顺序/封存/全局分析**：前块完整正常封存后才开始后块；失败块以后均不启动。正常小闭环两块PU-L1-001/PU-L4-001为15 HTTP/6 completed；完整本地50题5块为309 HTTP/150 completed、60/60/60/60/69、600 canonical hash、统一paired-analysis/Holm。完整成功只能在真实计数、全部双账本事件、body/summary绑定和hash检查均满足时exit0；仅status=closed不算成功。
5. **报告/守卫/边界**：每个场景报告HTTP、global/local event、completed/not_started/block、pending/known/unknown、首异常、封存和后续块无ledger；完整代码/driver/guard/tests/report hash绑定，strace-f仅loopback、原库mode=ro/query_only。不要调用旧preflight写fixture；新ID/新目录，不删失败。只跑本地stub，零生产模型/嵌入/探针/付费。

## 交付与测试

新增独立集成测试覆盖公共直接调用、坏后块零目录、评分失败后续reserve拒绝、真实响应标识/endpoint、两块异常传播、body↔canonical↔global/local关联和exit计数。先跑这些小测试，再新唯一目录运行small15/full309（只有代码完成且小故障均通过才运行full）。本轮不自评真实效果，不冻结B/c/S，不声称中国原文/专家/16-token完成。失败保留。结束退出待Codex验收。
