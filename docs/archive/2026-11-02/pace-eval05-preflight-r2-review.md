# PACE-EVAL-05-PREFLIGHT-R2 独立验收：部分通过，四项限定返修

独立保护测试18 passed / exit0，源代码与送审指纹一致；1947冻结输入、54生产文件、127探针与原库状态不变。父进程SQLite审计仅mode=ro，strace覆盖子进程的原库打开均O_RDONLY、无connect系统调用。29登记产物hash一致；总+5块门禁schema均兼容。

150完整消息生成估算/双摘要与独立只读重建逐项一致，600canonical哈希无差异；原v3 per_question字节一致。历史70重建/69 usage差−6/1未知/安全0样本保留通过。预算块累计、非法金额占用与超预留actual足额入账已通过独立反例。上述实质修复不重开。

仍不接受完成，见[机器证据](pace-eval05-preflight-r2-review-evidence.json)：

1. 最终失败未拒绝：在真实bound_schedule后只把首笔input改0，schedule_errors明确报错，但run仍return0、创建输出目录并写出27个有效执行包文件（readiness中计划还标pass）。late-failure.py/json含复现与原输出，未发送请求。需要最终验证统一失败且零有效输出，不能仅入口hash坏协议才拒绝。
2. 调度漏验：最终绑定数据上step顶层output_cap_tokens=1、unit.generate_step=WRONG均接受；调用者把protocol/计划/输入映射中的同题一致重命名为不存在题，也接受。schedule_errors须自己校验冻结protocol身份，并逐字段验证单元/步骤/绑定一致，不能依spec_errors调用顺序才安全。
3. 规格漏验：总/B1/B5的selection_config_version=WRONG均接受；n_questions/n_safety/n_units的同值float被当整数接受（B1 n_safety=false同理）。这些是R1/R2要求固定字段与严格整数的剩余部分，原模型/端点/metadata等反例已拒绝。
4. 未知handle/重复结算只抛错不halt，同一状态后续仍可reserve。R2说明称异常后当前/后续均不能预留，与实际不符；非法结算必须锁止并保留金额，新增跨当前/下一块反例。

由DSH执行R3，只修这四项与相应测试/报告绑定。生产只读/全局协调/本地15仍blocked；20USD候选未授权，无生产批次/模型/嵌入/探针/补跑、无提交推送。原R2交付与负面反例封存不改。
