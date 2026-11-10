# PACE-DIAG-02阶段验收：未完成，转限定补交

日期：2026-10-31。结论：**整体未通过，不关闭DIAG-02。** 执行方如实列出缺口，可作为进度报告接受；不能作为工程验收通过记录。

依据：[原任务](../2026-10-30/pace-diag-02-task.md)、[未完成交付](../2026-10-30/pace-diag-02-delivery.md)、[独立核验](pace-diag02-review-evidence.json)。评审只核查与发布任务，未修改实现、未调用外部模型或嵌入服务。

## 已确认的进展

- 原317个固定输入哈希全部一致；本轮收到的57个局部产物单独登记哈希，保持原样，不补写其旧验收或报告。
- 当前门禁清单50项，已包含transport.py。独立调用旧49项验收的run_gated，因清单不一致被拒绝，运行目录未创建，零发送；该项可确认通过。
- q/EXTRA与未配对题中的completed/null现在确实拒绝。EVAL-04以原v4协议重算与DIAG-01保存分析一致。
- 默认发送状态对普通异常、RuntimeError、ValueError、内置连接/超时异常均为unknown。显式preflight与默认send的区分已有实现。
- 已交付本地正常15请求/6completed；生成429/500各1请求停，答案Judge429/500各2请求停，安全Judge429/500各3请求停；这些本地单元没有冒充生产成功。

## 仍阻止验收的事项

| 项 | 独立发现 | 判定 |
|---|---|---|
| F1旧协议 | 原EVAL-03 v3的完整test文本为`two-sided paired test (Wilcoxon signed-rank where n>=10, otherwise exact sign test)`，当前入口直接拒绝 | 不能接受“EVAL-03/04都以原协议重算不变”的声明；EVAL-04已确认，EVAL-03须修复兼容后复算 |
| F1准入与失败语义 | `two-sided Wilcoxon when n>=10; UNREGISTERED METHOD`仍被startswith准入；protocol.repeats=1.5经int截断后获准；运行时真实状态generation_metering_failed被当未声明状态拒绝 | 仍需严格协议校验及合法基础设施失败排除回归 |
| F1/F2测试 | 仅复跑现有`tests/test_pace_diag_01.py`：8 passed、1 failed，退出码1 | 未进行全套复跑；不能沿用历史736通过声明代表当前实现 |
| F2合成码 | 隔离无网络反例：外层InternalServerError(status_code=500,response=None)、cause=RemoteProtocolError，答案Judge返回error_kind=unknown，却返回http_status=500；其error_evidence.http_status实际为null | SDK合成码再次进入实际HTTP状态字段，必须修复并覆盖适配/结算链路 |
| F2端到端留存 | 生成错误的上游ID只在unit.error_evidence，unit.request_id/账本request_id仍null；生成与两个Judge的错误账本均无error_evidence；安全Judge真实429/500的状态、ID与依据均缺失 | 不只缺安全分支，还须贯通三个位置到账本 |
| F3报告绑定 | 7份本地验收与当前50项代码一致、只读门禁通过，但均绑定旧DIAG-01测试报告；另一份probe验收已代码漂移而被拒 | 清单已补，当前本轮报告、阶段/最终证据及helper漂移回归仍缺 |
| F4及后续材料 | 未执行命题级阅读；本轮未提交独立64次时间线、结构化候选协议 | 不关闭，转后续阶段；不把unknown当已核对 |

单测失败的具体原因是旧测试仍要求默认`ValueError("bad config")→not_sent`。新任务要求默认send阶段无响应依据为unknown，只有明确preflight才not_sent。应更新这一旧断言并增加两阶段行为用例，不能为使旧测试通过恢复不保守分类。

原EVAL-03协议没有改动；评审直接加载冻结文件复现了拒绝。不得为使当前实现通过而改写历史协议，也不得手改test文本后将重算称为“原协议重算”。

本次集中核验在进程内阻止非loopback连接，连接尝试为0；没有执行新的SDK HTTP请求。测试日志摘要为`1 failed, 8 passed in 0.53s`。必要反例均保存于独立证据，不以测试数量代替验收。

## 后续执行安排

立即发布[PACE-DIAG-02A](pace-diag-02a-task.md)，只补齐F1–F3工程与本地验收：恢复原协议、修正合成状态与安全分支、三位置依据到账本、当前测试报告和完整指纹绑定。继续**零外部模型/嵌入请求、零付费额度**。

F4十题/40项must_have/三臂答案的原文核对、64次时间线和下一次研究候选协议保留为待发布阶段；本次拆分只改变执行顺序，不取消原DIAG-02义务，不把父任务标完成。02A通过后再发布下一阶段，不自动执行付费评估。

“DIAG-01已有只读时间线”尚无可核对的独立产物路径/hash：其冻结manifest未登记该文件。原EVAL-04账本是时间线原始输入，不等于已经完成整理；后续若引用既有产物需给出确切路径/hash，否则保持未完成。

历史封存批次与官方价口径不变。完整50题真实开发评估、专家审核、真实中国原文、16-token标定仍未完成，B/c/S不冻结。
