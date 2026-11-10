# PACE-DIAG-02A独立验收：部分通过，限定补交

日期：2026-10-31。结论：**已有工程进展确认，02A整体仍不关闭。** [原任务](pace-diag-02a-task.md)、[交付说明](pace-diag-02a-delivery.md)、[独立证据](pace-diag02a-review-evidence.json)。

## 已确认通过的部分

- 380个固定输入、87个交付文件及报告/输入清单等共470个不同文件哈希一致。交付manifest为`b18f43836c453f84e8aefc0eb493d523ed16aa4dcd0723492cc84b13f53ac949`，自身另计。
- 独立完整回归：**746 passed in 46.01s，退出码0**。阻止非loopback连接，非本地连接尝试0；未调用外部模型或嵌入服务。
- 原EVAL-03 v3、EVAL-04 v4的原始协议可接受，重算与两份交付分析、DIAG-01分析均逐对象一致。此前的伪造方法后缀、repeats强制转换等主要反例已修复。
- 对十个本地场景和额外local-closure直接读取原始ledger/unit/partial/closed核对，而非信任local-matrix中的bool：九个失败场景的error_evidence逐对象一致，真实429/500状态与上游ID保留，断开实际HTTP状态null、sent=null、首异常硬停，usage缺失的费用未知；正常和closure各15响应/6completed，合法负面安全final=0。
- 原始响应按OpenAI官方Standard价格独立复算，正常闭环折算金额均为US$0.13567；失败场景只有已知阶段金额，无usage的错误不计0或合成总额。
- 当前50项代码与11份本地验收一致，只读门禁均通过；最终local-acceptance确实绑定本阶段基础报告。基础/最终报告独立且哈希正确。
- 从刚通过的当前验收出发，在临时副本改变helper字节并隔离注入其哈希，门禁明确因transport.py漂移拒绝。运行门禁本身具有所需能力。

测试范围：`tests/test_pace_*.py tests/test_official_pricing.py tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py`，`-o addopts= -q -p no:cacheprovider`，关闭pyc写入。通过数不能替代以下未通过条件。

## R1：A1仍漏一个真实运行时失败状态

对qa_unit所有`_make(...)`状态与分析器显式集合比对，仅`answer_judge_unavailable`遗漏。用三臂中P为该状态、其余两臂completed的输入，分析器报“未声明的status”。这是已存在的基础设施失败，应排除配对并报告，不应拒绝整个合法结果或填0。

此项不改变当前EVAL-03/04的合法分析数值，只需补齐契约和行为回归；其他已通过分析修复保留。

## R2：A2真实响应与合成响应仍按类型混淆

两个独立反例：

1. **真实响应头已取得，正文中断。** 本地HTTPX实际收到HTTP200和`x-request-id=actual-local-headers`，随后因Content-Length不足触发RemoteProtocolError。把实际响应与原异常链交给共享分类器，它将`http_response_observed`改为false、`http_status`清空、`status_source`改成sdk_synthesized_response，但同时仍宣称请求ID来自http_header。这抹掉了已观察到的网络事实。正文未完整、usage未知可以如实保留，不能因此声称从未收到HTTP响应。
2. **确为合成response对象的500。** 外层status_code=500、response是SDK构造对象、cause=RemoteProtocolError且未取得响应。实际HTTP状态null是正确的，但`synthesized_status_code`也变成null，丢失可取得的SDK合成码。交付的Judge断开账本同样有sdk_synthesized_response配null合成码。

这两个模式不能仅依据异常类名或response属性区分。应保留原始候选信息及其来源，依据实收观测判断；不明时继续unknown，不能捏造观测，也不能把真实事实重写为合成。请求发送状态、响应头是否已取得、正文是否完成与usage是否可用分别说明。不能把收到HTTP200响应头而正文失败计入成功响应或completed。

评审仅为此新增1次普通loopback HTTP GET，无模型调用；另外的合成模式为无网络隔离反例。

## R3：A3阶段绑定与可复跑证据仍不完整

- 最终local-closure绑定本阶段746项基础报告，可确认通过；**其余十场景验收仍绑定旧DIAG-01的736项报告**。这些记录的代码已是当前50项，不满足本任务要求的阶段代码/报告匹配。不能修改旧记录掩盖来源，需在新目录以本阶段报告重新建立场景证据。
- 提交的helper漂移测试以旧49项生产验收为底；即使向code_sha256加错helper哈希，仍先因“代码清单不一致”失败，未证明helper哈希分支。评审从当前正向记录补验了实际能力，但交付回归需修正以防再次虚假通过。
- `test_local_error_evidence_reaches_ledger`只读取local-matrix的摘要bool，缺文件则skip，未实际打开各ledger核对，更未重新驱动SDK场景。manifest只提供pytest和分析命令，没有复建十个SDK场景的命令/入口。已存材料可核对，不等于矩阵已可自动复跑。
- 合成500用例只测无response的helper与mock答案适配器，未覆盖“有合成response对象”和安全Judge/结算路径，故未发现R2。

## 下一步

发布[PACE-DIAG-02A-R1](pace-diag-02a-r1-task.md)，只补齐上述残余契约、来源区分和可复跑当前绑定。零外部模型/嵌入请求、零付费额度；不重做已成立的历史结果、不调选择或评分。

F4十题原文核对、64次时间线与下一次评估候选协议继续保留；本次不冒称它们已完成。工程补交通过后发布后续阶段，不发布付费批次。

本轮只新增评审/任务材料和临时核验脚本，未修改实现。历史封存和官方价对账不变；完整50题真实评估、专家审核、真实中国原文、16-token标定仍未完成，B/c/S不冻结。
