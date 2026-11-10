# PACE-DIAG-01 独立验收

日期：2026-10-30。结论：**部分通过，任务整体不关闭；B2关闭，B1/B3部分关闭。** 本次只验收与发布后续任务，未修改工程实现，未调用外部模型或嵌入服务。

依据：[原任务](pace-diag-01-task.md)、[交付说明](pace-diag-01-delivery.md)、[独立证据](pace-diag01-review-evidence.json)。交付manifest SHA256为`c3d08ad8239cd0910ba118cf8bd5fab7f70ac200825979761907c1b64bce8ab7`，登记43个文件（manifest自身另计）。

## 验收结果

| 验收面 | 独立判定与证据 |
|---|---|
| Holm、重复记录、两批历史重算 | 通过：`.03/.04→.06/.06`；相同重复记录也拒绝；EVAL-03/04分析逐对象一致，原统计数值未改变 |
| 分析输入契约完整性 | 未通过：额外arm、被排除题中的非法completed分数、含关键词的未知统计方法仍被接受，见F1 |
| verified在库端哈希校验 | 本任务B2通过：target_missing新端缺/错哈希与in_corpus缺端点/错basis哈希四反例均拒绝；冻结v3合法加载 |
| 三位置断开与硬停 | 已交付路径通过：生成/答案Judge/安全Judge分别1/2/3请求后停止；sent=null、后续not_started；正常15响应/6completed、合法负面安全结果仍为0 |
| 通用三态与异常证据留存 | 未通过：无证据异常可被判not_sent；真实HTTP错误的状态/标识/异常链在调用链中丢失，见F2 |
| 当前代码、本地报告与门禁 | 未通过：transport.py不在49项指纹中，四份新本地验收绑定的仍为旧727项报告，见F3 |
| 30单元重建与评分分解 | 通过：30/30完整证据包、canonical消息与完整final复算一致；存储分量分解最大残差`4.2400000000233917e-7` |
| 十题原文诊断 | 部分完成：十题结构/分项差值已登记；十题support_assessment均unknown，未完成原任务4.2的命题—答案—原文—Judge理由核对，见F4 |
| 历史不变与请求边界 | 通过：74固定输入、43交付文件及既有历史等共312个不同文件哈希核对一致；旧分析源码的授权变更由修复前归档追溯。无外部模型/嵌入请求 |

独立回归：**736 passed in 44.98s，退出码0**。范围为`tests/test_pace_*.py tests/test_official_pricing.py tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py`，关闭pytest缓存和pyc写入；进程阻止非loopback socket连接，非本地连接尝试为0。通过现有测试不能替代下述必要反例。

## F1：分析契约存在绕过

位置：`benchmark/pace_research/pace_paired_analysis.py`的`_unit_index`、`analyse`。

- 合法三臂q/P=.9、q/A11=.8、q/S_mmr=.7，再加q/EXTRA=.1：未拒绝，仍输出1个完整配对。原任务明确要求拒绝未授权arm。
- 合法三臂外加q2/P、status=completed、final_score=null，q2缺另两臂：先排除不完整题，绕过completed分数校验。应在配对筛选前验证每个completed单元，不能把非法记录当正常缺失。
- 将统计方法设为`unknown Wilcoxon method`或`unknown sign test method`：因子串检测而获准，实际悄悄使用exact_sign。应限定支持的完整方法/协议组合，不用关键词决定准入。

这些隔离反例不改变EVAL-03/04当前合法输入的数值结论。Holm累计最大值与重复拒绝修复保留验收通过。

## F2：默认发送状态不保守，证据只计算未保存

位置：`benchmark/pace_research/transport.py:88`；`benchmark/qa/judge.py`异常分支；`benchmark/pace_research/pace_eval.py`生成回调；Judge适配器、结果对象及结算持久化路径。

`RuntimeError`、普通`Exception`、内置`ConnectionError`、`TimeoutError`，均无response/status_code时，实际均返回not_sent。任务要求缺乏证据默认unknown；只有已知发送前验证失败才可not_sent。识别RemoteProtocolError cause的具体反例已修复，不等于通用分类契约完整。

独立使用真实SDK/LiteLLM和127.0.0.1 HTTP stub，对生成、答案Judge、安全Judge各发送一次429和500，共6次本地请求、无重试：

- 分类器观察到真实HTTP状态及异常类型链，三个位置均判sent。
- 生成结果保留429/500，但丢弃分类器异常链及已取得的`local-http-429/500`错误请求ID。
- 两个Judge返回结果均`http_status=null`、request_id为空、无异常链/transport evidence；适配器也没有继续传递这些依据。
- 已交付的三份断开单元、partial、账本亦未保存异常链/观察HTTP证据；事后只能看到unknown，不能复核分类依据。

应同时保存观察到的响应与SDK合成信息，保留真实上游ID；本地逻辑请求键与上游ID分字段。不将无响应异常合成码写成实际HTTP状态。

## F3：新依赖未绑定，当前本地验收仍引用旧报告

`run_gate.CODE_FILES`仍为49项，新增运行依赖`benchmark/pace_research/transport.py`未登记。新helper漂移不改变门禁指纹集合；清单自身绑定不能覆盖被漏掉的文件。

四份`{normal,gen-disconnect,judge-disconnect,safety-disconnect}.acceptance.json`的code_sha256与当前已登记49项一致，只读门禁均返回通过；但local_acceptance仍指向`pytest-report-20261030-eval04-final.txt`（727 passed），而非本次736项DIAG报告。当前门禁返回通过只证明实现的检查通过，不能证明任务所要求的完整依赖与当前测试证据绑定。

下一次修复需新建阶段/最终本地报告及验收记录，保存各阶段对应的代码清单与报告哈希，不覆盖这些旧材料。

## F4：原文核对、复现入口与后续协议尚不完整

评分算术解释已成立：十题P−A11的主要负差落在生成项，P−S_mmr亦然；这不能直接定位选择器、答案、Judge或金标准的原因。

目前逐题产物主要为锚点列表、F、token、角色状态和分数。尚未交付共同候选池、P逐步边际/淘汰原因、每条命题的答案与原文定位、Judge理由逐项核对；也缺少版本化的完整诊断复现入口、64次预留→结算时间线及明确的结构化候选分块协议。

例如PU-L1-001题面问CRL范围，gold另要求孕周/体位/切面；Judge因后者缺失而扣completeness。这里可以从现存材料形成“题面与评分要求范围可能不一致”的待验证假设；不能只从低子分推断P漏选证据，也不能未经原文核对宣布Judge错误。相关核对不以外部专家答复为前置，先按agent-authored、expert_reviewed=false完成可定位文本判断；证据确实不足的命题继续unknown并说明缺口。

EVAL-04新对账注释可作为保守unknown交付口径的补充接受：63笔精确折算、1笔未知，已知“按OpenAI官方价折算成本”US$1.44507175、未知关联预留US$0.05157、总额null均不变。注释中关于SDK合成500的说明只能引用本地复现实验，不能当作历史批次曾观察到HTTP500的证据。61.998480秒仅为观测间隔。

## 后续

发布[PACE-DIAG-02](pace-diag-02-task.md)：完成F1/F2/F3和十题原文诊断、复现/候选协议交付。**模型请求0、嵌入请求0、付费额度0；不发布生产批次。**

50题完整真实开发评估、专家审核、真实中国原文及16-token标定仍未完成，B/c/S不冻结；不重开、不补跑旧批次。已完成的真实成功计量结论不撤回；本次不声称PACE优于对照。
