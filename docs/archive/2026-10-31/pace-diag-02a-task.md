# PACE-DIAG-02A：F1–F3工程闭环与本地验收

发布日期：2026-10-31。状态：**已发布，可执行。外部模型请求0，嵌入请求0，付费额度0。** 评审方只发布并验收，执行方完成以下限定修复与本地证据。不等待服务方或专家输入。

依据：[DIAG-02阶段验收](pace-diag02-review.md)、[反例证据](pace-diag02-review-evidence.json)、[固定输入清单](pace-diag02a-inputs.json)。本任务接续DIAG-02的F1–F3工程部分；F4、64次时间线及候选协议本阶段不执行，仍列父任务未完成项。

输出新目录：`benchmark/results/pace_research/diagnostics/pace-diag02a-20261031-v1/`。说明：`docs/2026-10-31/pace-diag-02a-delivery.md`。旧DIAG-02的57个局部产物、状态与旧报告保持原样，不重开本地旧账本，不把旧验收改成新代码指纹。

## A1：F1合法协议、非法输入与失败状态

1. 恢复原始EVAL-03 v3与EVAL-04 v4协议的合法支持，分别只读重算，结果与DIAG-01保存分析一致；输入/协议必须使用冻结原文件，附路径/hash/命令。不得改写旧test文本、协议或统计数值。
2. 用严格、可说明的协议准入替代startswith：合法的历史完整文本/已支持配置获准，`two-sided Wilcoxon when n>=10; UNREGISTERED METHOD`等伪造后缀拒绝。允许必要的显式历史兼容映射，不引入新的检验方法。
3. protocol.repeats若声明，必须为整数1；拒绝1.5、True等通过int强制转换冒充1的值。既有未声明该字段的历史协议按原repeat1解释。未授权arm/repeat、未知comparison、重复记录、非法completed分数仍先于配对筛选拒绝。
4. 把当前运行时已声明的基础设施失败状态纳入输入契约，例如generation_metering_failed、各类settlement/persist_failed、budget_blocked；按协议排除并报告，不能填0、不能误拒为非法。仍拒绝真正未知或拼错的status，不以接受任意字符串代替显式契约。

必要自动反例：q/EXTRA；缺两臂题中的completed/null、NaN、越界；未知方法/有效前缀加伪造后缀；未知comparison；非法repeat/repeats；同内容及异内容重复；合法metering/settlement失败排除；负面安全final=0、零配对、全平局。CLI非法输入非零退出、不生成有效分析、不覆盖不同结果。将原EVAL-03/04协议与保存结果的回归写入测试。

## A2：F2三个位置同一错误证据契约

本阶段只修正发送状态、已取得标识及错误证据的传播与保存，不改调用次数、预算语义或生产连接参数。

- 默认send阶段缺实收响应依据→unknown；仅明确发送前preflight失败→not_sent。更新旧测试的ValueError断言，同时覆盖默认unknown与显式preflight/not_sent，不能为了通过旧断言回退保守语义。
- `http_status`只表示有依据的实际HTTP响应。答案Judge不得再直接复制SDK异常的status_code：无response且cause为RemoteProtocolError、外层合成500时，返回、单元、partial、账本均http_status=null，合成码仅在独立synthesized_status_code保存。
- 补齐安全Judge异常分支的HTTP状态、上游ID和error_evidence；生成和答案Judge的已有依据继续保留。对可取得的HTTP请求ID及来源沿途保存，不以本地逻辑请求键代替，不填造无法取得的ID。
- 三位置的结果对象→单元→partial→request_meta→结算→账本/汇总均携带相同error_evidence。现状生成/安全的request_meta漏该字段，结算extras也漏该字段，均需补齐。不得仅在单元保存后宣称端到端通过。
- 对已观察到的真实HTTP事实、无响应断开与SDK合成码使用一致解释；保留异常类型链和响应依据，避免把一个类型名或一个response属性当作完整来源证明。不保存凭据或完整敏感headers。

必须提交可自动复跑的真实SDK/LiteLLM+127.0.0.1 stub矩阵，每个错误场景使用独立新本地ID/账本：

| 场景 | 实际本地请求数 | 核心断言 |
|---|---:|---|
| 生成429、500，各一例 | 各1 | 实际状态、固定stub上游ID与error_evidence进入unit/partial/ledger，后续not_started |
| 答案Judge429、500，各一例 | 各2 | 同上，生成内容保留，后续not_started |
| 安全Judge429、500，各一例 | 各3 | 同上，生成/答案Judge内容保留，后续not_started |
| 生成/答案Judge/安全Judge无响应断开 | 1/2/3 | sent=null、实际HTTP状态null、依据保留，首异常硬停，无重试 |
| 正常两题三臂闭环 | 15 | 6completed，完整final可复算，合法负面安全final=0 |

另加包装合成500+RemoteProtocolError隔离反例，至少经过答案Judge及安全Judge适配/结算，断言合成码不进入实际HTTP状态。错误无usage时费用未知、总额null，不按0计；已完成阶段内容和已知费用如实保留。正常精确/上界混合费用回归保持。

不要求为本阶段添加新的模型、接口、重试或生产探针。所有请求仅loopback、假key；生产路由/模型/API/timeout/输出上限/重试均不改。

## A3：F3当前代码、报告与门禁绑定

50项清单含transport.py和旧49项清单拒绝已由评审复现。保留这些行为并补回归：旧49项验收拒绝且未建目录/账本；隔离临时副本中helper漂移也发送前拒绝，不改原工作区文件作演示。

新建本阶段基础测试报告及最终测试报告，分别新路径、hash、退出码、对应代码清单与复现命令。新本地验收绑定本阶段匹配代码/材料/报告，不能绑定旧DIAG-01的736项报告来代表新实现。阶段记录引用后不得覆盖；后续改代码则建立新阶段记录。

正向门禁通过后驱动真实本地共同循环，闭环结果与A2矩阵一致，结束封存。最终只读门禁以交付代码/冻结v3/当前报告复验通过。清单自身参与比对；新增运行依赖全部纳入。允许基础阶段报告被正向闭环引用，再由最终manifest登记闭环与最终测试报告，避免报告自哈希循环。

运行相关完整回归，报告实际数量，不沿用历史通过数。当前已知单测失败解决前不声明全套通过。既有B2元数据校验、选择/渲染、完整评分与官方价回归保持。

## 分阶段交付与完成条件

按A1→A2→A3保存阶段检查结果和引用关系，最后一次交付完整manifest：固定输入哈希、代码/材料指纹、测试源与命令、分析重算、传输矩阵、helper漂移/旧清单拒绝、正向本地验收、基础/最终报告及封存路径。允许执行中如实记录未完成项，不能把阶段进度标为整体验收通过。

本任务完成需A1/A2/A3均通过，输入哈希不变，外部模型/嵌入请求均0。不以测试数量或P是否改善替代验收。

本阶段不包含F4文本核对、64次时间线或下一次评估候选协议；这些义务保留且待单独发布，不因02A通过而关闭整个DIAG-02。不得生成冒称已阅读的agent_reviewed=true判断。

不调选择权重、候选排序、提示词、评分公式、gold、源文/元数据、官方价格或生产预算。不创建生产batch_id/验收/账本，不重开/补跑旧批次，不执行付费评估。完整50题、专家审核、中国原文、16-token标定仍未完成，B/c/S不冻结。
