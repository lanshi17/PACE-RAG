# PACE-COORD-INTEGRATION-01 独立验收：退回 R1

v1首轮退出码1且保留；v1b数量闭环通过：small 15 HTTP/6 completed，full 309 HTTP/150 completed，块60/60/60/60/69，600 selection hash，50 paired/0 excluded，two_block_429后B2无HTTP/无本地ledger。body capture 309条，独立多重集合核对capture reserve_sha256与global reserve messages_sha256完全一致。所有请求均loopback stub，原库守卫无写。

独立审计目录待生成于`benchmark/results/pace_research/runtime/pace-coord-integration01-review-20261102-v1/`，旧v1/v1b不改。

未通过：

1. `full/coordination/global-ledger.jsonl` 309条settle中，`request_model` 309/309为空；response_model、endpoint、remote request_id和本地request_key存在，但交付任务要求真实request/response来源标识逐笔透传，不能把空request_model当完整来源。
2. 交付没有独立集成测试报告证明公共入口不可绕过。driver在`run_blocks`中直接设置`coord.public_validated=True`；应有公共coordinator入口先验证所有块并注册，再由run_gated接受不可伪造的validated context，直接构造协调对象/手工属性/单块注册不能创建执行目录。坏后块、重复键、代码/材料漂移应先于任何执行目录/ledger/HTTP拒绝并有测试报告。
3. 交付未生成要求中的逐笔`messages-check`摘要产物；虽然capture与global reserve摘要多重集合独立一致，但需要正式逐笔（request key、kind、body/canonical、local seq、global handle、local seq、remote id）绑定报告，不能只靠散落文件和driver后处理。

父COORD/R1及LEDGER账本状态保持；真实生产/付费/效果仍未执行。下一R1只修上述集成缺口，不重跑无关历史。
