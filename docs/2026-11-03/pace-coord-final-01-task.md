# PACE-COORD-FINAL-01：当前版本最终本地闭环

状态：发布。前置R3 focused已由Codex独立验收，见pace-coord-integration-01-r3-acceptance.md。DSH实施，Codex独立验收。所有历史失败/探针/封存继续保留。

## 权限与材料

只允许修改benchmark/pace_research/coord01_local.py的报告、验证、故障驱动和专用测试，可新增独立本地验证模块（加入完整代码指纹清单需改run_gate.py的CODE_FILES条目时，仅允许清单登记，不改门禁逻辑）。其余运行源码，包括新账本840f76dd…、coordinator223ec9b1…、pace_eval e1b9ec2e…、原22测试及集成6测试均冻结。原库、26文本、固定协议、metadata/cache/policy/选择/评分/Judge/计价不改。若遇冻结实现阻塞先提供小反例，不为通过最终闭环修改它。

参考独立现成检查：R2-review/independent-messages.json与messages.py提供309（含159Judge）重建办法；R3-review/final-settlement.py提供真实IO nth=1/2/3，不用不存在kind字段；R3-review/tests.py记录有效2/1/6 HTTP spy。复制或改进报告代码需注明来源，不能把旧运行改绑到新代码。

## 按顺序执行

1. 固定实现后跑原22账本、有效6集成及run_gated/settlement/Judge/只读store涉及的必要回归，当前代码/报告/driver/guard哈希绑定。优先test_pace_eval_01c、test_pace_runtime_ro01、test_pace_budget_metering、test_official_pricing、test_pace_endpoint_binding等相关模块；若旧测试fixture默认RW打开原库，禁止放行写原库或改冻结测试迁就，使用明确记录哈希的隔离副本/测试wrapper或报告阻塞并选择覆盖同契约的现行只读测试。退出码与实际断言一致。
2. 两块small PU-L1-001与PU-L4-001：实际15 HTTP/6完成、双账本逐笔一致；合法负面安全仍completed/final0。使用新ID/新目录。
3. 每种异常至少两个合法块：生成429/未知发送、答案与安全Judge解析/usage、local/global reserve/settle IO、超预留、评分、partial、report写入，以及现有预算拒绝场景。目标hook有命中计数，真实HTTP增量明确；首异常后直接reserve拒绝，B2 not_started且无目录/ledger/HTTP。保留pending/unknown、答案/payload/usage/来源三态。保存场景spec/acceptance、HTTP capture、两账本、partial/units/失败记录/closed；全部收入本交付manifest，不仅留在tmp或只报计数。首次失败保留，新场景用新身份。
4. 所有小检查通过后，才执行新完整五块60/60/60/60/69：50题、150completed、309实际loopback HTTP、global/local各309reserve/settle、600生成canonical摘要与固定只读基线一致、统一配对50/0排除、正常完整封存。
5. full/messages-check逐笔覆盖150生成+150答案Judge+9安全Judge。Judge根据冻结题目/gold、已生成答案、包全文上下文或flags重建canonical，直接比body system/user，再关联global handle、local seq、两账本、request_key/远端id、request/response model、endpoint、usage、exact/upper。不能把capture自身复制为canonical自证。任一错误必须令driver非零退出。
6. 最终exit0需要以上全部检查真，不能仅closed或数量对。guard禁止原证据树写和非loopback请求；strace-f、数据库mode/uid/gid/哈希/无sidefiles、26文本哈希、完整冻结核对、完整代码清单、测试报告路径/hash/exit、manifest输出哈希均归档。未执行项如实报告，不自评父目标完成。

新交付：`benchmark/results/pace_research/runtime/pace-coord-final01-20261103-v1/`，同日delivery说明。其内prerequisite、small、fault-matrix与各原始场景、full、messages-check、paired-analysis、闭账、manifest、current-code、guard/strace、报告齐全。若预计脚本验证有缺口，先小测修报告，不要反复跑309。

最后整理**待批准**材料：固定50题真实开发评估候选规格（完整当前代码/材料/报告/五块顺序/309上限与候选预算US$20，身份可给唯一proposed值，但不建生产账本/claim、不执行）；外部缺源/专家/16-token/B/c/S事项清单。说明官方价折算与服务方实际账单/M8未知状态，候选额度不是支出授权。

零生产生成/Judge/嵌入/路由探针/付费，无commit/push。只允loopback假key。本地stub不证明效果或临床正确性，无人工时间限制，完成退出待独立验收。
