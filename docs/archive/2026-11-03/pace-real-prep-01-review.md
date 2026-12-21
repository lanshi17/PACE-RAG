# 真实运行准备核查与FINAL-01验收范围更正

原FINAL-01交付和验收不修改。本补充更正其“18个故障均完整覆盖”的过宽表述；309/150本地数量、600摘要、309条独立消息重建及已实际验证的异常分支仍有效。

1. 原global_settle_fail实际HTTP=0，global events仅reserve、closed，halt=checkpoint_failure。fsync_fail_at=3触发首笔reserve后的checkpoint目录fsync，未进入global settle。真正的全局结算IO分支仍须补验。
2. 原driver exit checks只包含small/full/600/paired/two_block_429/messages，未将全部fault-matrix断言纳入退出条件。不能据exit0证明全部故障目标命中。
3. 当前coord_coordinator公开入口只接受local_fixture=true、production_authorized=false及loopback。真实五块协调入口尚未实现；不能把local验收写成真实路径已就绪。
4. 原real-50-candidate把source_spec（旧EVAL-04规格）当protocol引用；缺完整五块spec、路由/元数据/消息预算/凭据变量名等。新版本须绑定固定50题协议4f54c76a…，旧候选保留。
5. coordinator调用coord01_local的request_order/load_protocol，但CODE_FILES未登记该依赖。新指纹清单必须覆盖真实执行入口和这些实际依赖，不能只登记模块而漏被调用的driver。

独立基线证据：benchmark/results/pace_research/runtime/pace-real-prep-baseline-20261103-v1/。继续推进真实路径的零发送准备；真实付费批次仍未授权。本次不新增数据治理、签署等未经用户要求的审批条件；源文身份/专家真实审核/固定批次与额度是现有缺口，M8和16-token继续unknown。
