# PACE-DIAG-02A-R1 独立验收：部分通过，工程阶段保持未完成

日期：2026-10-31。依据：[R1任务](pace-diag-02a-r1-task.md)、[交付说明](pace-diag-02a-r1-delivery.md)、[独立证据](pace-diag02ar1-review-evidence.json)。本次只核验和发布任务，未修改实现或旧产物。

## 已确认的进展

- 476个固定输入、81个登记产物均哈希一致；连同manifest、报告、输入清单及矩阵入口，共核对562个不同文件，探针执行后再次一致。交付manifest为`841b80c2726ae93b85e18829431c9e2dd9abfba9e62d5aa9b546176f4d607ced`。
- 独立完整回归：**746 passed in 53.37s，退出码0**。禁用pyc和pytest缓存，审计钩子阻止非loopback连接；非本地连接尝试0。
- `answer_judge_unavailable`现在可合法输入分析器：P为此状态、另两臂completed时，配对数0，excluded报告P，统计量为null，不填0。拼错状态仍拒绝。只读检查qa_unit中显式`_make`状态，当前无分析契约遗漏；这次检查不能替代持久回归。
- 原EVAL-03和EVAL-04用各自冻结协议重算，与R1交付及DIAG-01分析均逐对象一致。
- 直接读取十场景的unit、partial、ledger、closed：错误证据逐对象一致，真实429/500保留状态/ID，断开sent=null、实际HTTP状态null，缺usage费用未知，首异常后无后续预留。正常场景15响应/6completed，合法负面安全final=0，按官方价独立折算US$0.13567；这是夹具折算金额，无实际付费。
- 在全新临时目录，以新本地ID前缀和本次独立回归报告重放同一矩阵入口：**10场景、33次本地夹具请求**，再直接核对原始文件，结果符合上述行为。没有重开原目录、追加旧账本。

测试范围：`tests/test_pace_*.py tests/test_official_pricing.py tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py`，参数`-o addopts= -q -p no:cacheprovider`。独立报告全文和关键探针结果保存在机器证据中。

## 当前代码绑定未通过

十份fixture验收都已引用R1基础报告，修复了上一轮引用DIAG-01旧报告的问题；但**十份记录现在全部被当前门禁拒绝**：

| 对象 | transport.py SHA256 |
|---|---|
| 十份交付验收绑定 | `cbee164d679253affb354f2365a7e2db37266ff965462d654fd286438f8756c6` |
| 当前文件 | `59e1fcdf3cc834e9f9fe898c322616d139daf5df93c8ed70ba3a863575f8ffc1` |

当前52项清单与各记录的路径集合一致，仅此文件哈希不同。十次只读门禁/编排检查均报`代码指纹不一致: ['benchmark/pace_research/transport.py']`，运行目录和账本均未创建。门禁正确拒绝了漂移；不能据此判定提交的最终代码/报告/验收绑定通过。

R1 manifest所报当前代码映射摘要与评审计算相符，也不能消除fixture记录的旧哈希。不能回写旧记录；须在最终代码稳定后生成新报告、新验收和新场景材料。

评审另在临时副本中把本地验收绑定到当前52项代码和本次回归报告，先取得正向通过，再只注入隔离transport副本的变化，明确因transport.py哈希不符拒绝且目录未创建。这证明门禁具有所需能力，**不是原交付十份验收通过的证据**。

## 响应来源仍有未关闭反例

1. 独立loopback HTTPX实际观察到HTTP200和`x-request-id=actual-local-headers`，随后正文长度不足触发RemoteProtocolError。当前分类仍返回unknown、`http_response_observed=false`、`http_status=null`、`unconfirmed_response_object`。相比旧版不再断言其为合成，但真实观测仍未保留。此探针为一次普通本地GET，仅覆盖共享分类器，未声称覆盖SDK/适配/结算全链。
2. 无response和有SDK合成response的500，两种模式现在都保留`synthesized_status_code=500`，这一修复成立；但合成对象的`x-request-id=synthesized-id`仍被填入`upstream_request_id`、来源标`http_header`。候选ID不能冒充已观察到的上游ID。

真实头、正文完成、usage可用性和发送三态须分别保存。真实HTTP200头后正文失败不能计成功或completed；合成信息和不确定候选信息须可追溯。原R1要求的生成/两类Judge到unit、partial、settlement、ledger的对照仍待补齐。

## 入口保护和自动回归仍不满足任务

- **重复目录会先覆盖验收再拒绝。** 评审仅复制normal验收和已封存local-normal到临时目录，再运行入口。入口先写新的normal.acceptance.json，随后因local-normal非空退出；验收哈希从`317eb7ea…`变为`1a23e080…`，复制的ledger哈希未变，发送0。原交付未动。应在任何输出写入前拒绝冲突路径。
- 矩阵入口已可复跑，但只记录结果，不断言预期状态/请求数、字段来源及跨文件证据相等，`ledger_evidence`也只代表存在非空字典。现有自动测试仍读旧02A摘要bool，缺文件时skip；不能代表R1矩阵行为已纳入自动回归。
- helper漂移测试仍以旧49项记录为底，实际先因清单不一致失败。尚无“同份当前验收先通过、隔离helper单独变化后明确因哈希拒绝”的自动测试。
- 未补分析器unavailable反例和运行时状态一致性自动回归。新增`RUNTIME_FAILURE_STATUSES`只被声明、未参与校验或测试，尚不能防止后续漂移。

## 判定与后续

| 验收面 | 独立判定 |
|---|---|
| 状态实现、历史分析兼容 | 实现通过；要求的自动回归未完成 |
| 真实/合成响应来源 | 部分完成 |
| 十场景现存材料与可复跑能力 | 通过；自动断言和目录保护未完成 |
| 最终代码/报告/fixture绑定 | 未通过：10/10因transport漂移被拒绝 |
| 固定输入与历史保护 | 本轮核验通过 |

发布[PACE-DIAG-02A-R2](pace-diag-02a-r2-task.md)，限定补齐以上残余项。**02A及DIAG-02继续保持未完成。** F4十题40项must_have原文核对、64次时间线、下一次开发评估候选协议仍为父任务义务，本轮未执行。

评审外部模型请求0、嵌入请求0、付费额度0；另有33次本地模型夹具请求和1次普通本地HTTP GET。未创建生产批次、未提交或推送代码；历史封存不变。完整50题真实评估、专家审核、真实中国原文、16-token标定仍未完成，B/c/S不冻结。
