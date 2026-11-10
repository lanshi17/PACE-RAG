# PACE-COORD-INTEGRATION-01-R1：公共协调入口与逐笔来源绑定

DSH实施/Codex验收。先读pace-coord-integration-01-review.md、pace-coord-integration01-inputs/release及v1b交付。LEDGER-02-R2账本和测试冻结；v1/v1b及失败证据冻结。

仅可改pace_eval.py、run_gate.py、coord01_local.py，可新增公共coordinator模块和集成测试；不得改coord_ledger.py、BudgetLedger/官方价/qa_unit/选择/评分/只读库。新交付`runtime/pace-coord-integration01-r1-20261102-v1/`。

1. 公共入口构造不可伪造的 validated context：验证全局manifest、所有块spec/acceptance/material/code/metadata/cache/policy/report、请求计划和固定顺序后注册全部块；坏后块、重复键、cap/报告/代码漂移、生产未授权在创建任何执行目录/ledger/HTTP前拒绝。run_gated只能接受该context（不要相信调用方手工设置bool属性）；直接单块调用、伪造标记、未注册块都有零目录/ledger/HTTP测试。
2. 每笔global settle明确保存 request_model（请求发送模型，正常应为gpt-5）、response_model、endpoint、远端request_id、local request_key、usage、sent三态、HTTP/error和exact/upper。异常三态允许缺失但需标unknown及证据。修复正常309条request_model空值。
3. 在driver交付`full/messages-check.json`或等价明确产物，逐笔309条：block/local batch/request key/kind/index、global handle、global messages_sha256、local reserve seq/local ledger entry、body/canonical/system/user摘要、remote request_id/response_model/endpoint，并逐字段核对；非仅多重集合。
4. 补集成测试报告（guard+strace）覆盖直接run_gated、伪造context、坏后块零目录、重复/漂移/生产路由；再跑新的small15/full309/故障矩阵（或证明旧v1b证据与当前代码未漂移且新增产物绑定当前代码）。exit仅在严格检查通过时0。零生产/付费/嵌入/探针，无commit/push。
