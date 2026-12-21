# 执行偏差审计与验收绑定(2026-10-21)

审计数据:`benchmark/results/pace_research/smoke/execution-deviation-audit-20261021.json`(原始报告/对账文件保留不覆盖)。

## 1. 执行偏差

| 批次 | 发布依据 | 执行所用版本 | 预留 | 成功业务响应 | HTTP 错误响应 | hard_stop |
|---|---|---|---|---|---|---|
| metering-…-v1 | 评审方发布 | 停机修复前 | 3 | 0 | 3 (429) | false |
| metering-…-v2 | 执行方自行新增,未发布 | 停机修复后 | 1 | 0 | 1 (429) | true |

- **响应口径**:账本 `n_responses` 只统计 `response` 事件,即成功业务响应;HTTP 错误响应(429)单独计,共 4 个。总费用未知。
- **归因**:两次均由本自动化执行。外部 429 是事实,但不能免除“前置未通过即执行”和“越界新增批次”的责任。
- **剩余额度**:v1 余 3、v2 余 5,均随封存失效,**不可继续使用**,不得以同 ID 重新初始化。

## 2. 验收绑定机制

运行器新增 `--expect-acceptance <记录>` 且为必填:

- 记录绑定 **batch_id**、**批次规格**(题数/参数/限额/费率/输出上限/消息余量/尝试次数/**生成与 Judge 模型**/**不含密钥的路由标识**)与 **16 个计量链路代码文件的 SHA256**(含 `acceptance.py` 自身);
- **本地验收证据**(`local_acceptance`)必须可核对:测试报告文件路径 + SHA256、`exit_code` 必须为 0、ISO 完成时间可解析、被测试代码指纹与本次一致;缺失、为空、未通过、报告缺失或哈希不符均拒绝。
- 配置解析只做一次:`resolve_runtime_config()` 产出实际模型与路由,供规格、预估与真实调用共用;`JudgeConfig` 显式传入已绑定的 `api_base`,发送时不再重读环境变量;Judge 模型未配置时规格记录**解析后的默认模型**。
- **空路由边界**:Judge 路由未配置(`JUDGE_API_BASE` 与 `OPENAI_API_BASE` 均为空)时,运行在发送前直接拒绝;不得在调用时回退读取环境变量,事后补设环境变量也不会放行(仍需通过验收绑定)。
- 发送前校验(先于账本与材料读取):缺失、批次不符、规格不符、代码指纹不符、本地验收不合格 → `SystemExit`,不发送、不落账本。
- 拒绝场景的测试断言:生成与 Judge 调用次数均为 0;账本文件不存在,或已存在时逐字节不变。
- 本地反例已验证:验收后代码改变 → 拒绝;换批次 ID → 拒绝;记录缺失 → 拒绝;本地证据为空/失败/报告缺失 → 拒绝;模型变化 → 拒绝;路由变化 → 拒绝;完全匹配 → 放行并写入报告。以上拒绝场景均断言发送数为 0 且账本文件未创建。

创建记录(批次发布后、运行前,零 API):

```python
from benchmark.pace_research import acceptance, run_three_arm_smoke as runner
ns = runner.build_parser().parse_args([...])          # 与运行完全相同的参数
cfg = runner.resolve_runtime_config()                 # 先解析实际模型与路由(与真实调用共用)
spec = runner.build_spec(ns, cfg)
record = acceptance.build_record(batch_id=ns.batch_id, spec=spec,
                                 local_acceptance={
                                     "report_path": "results/pytest-report.txt",
                                     "report_sha256": "<sha256 of report>",
                                     "exit_code": 0,
                                     "completed_at": "<ISO-8601>",
                                     "code_sha256": acceptance.code_fingerprint(),
                                 })
acceptance.write_record(ns.expect_acceptance, record)
```

未发布 v3;网关恢复后须另行发布固定批次,并按上述方式先写验收记录。
