# PACE-REAL-PREP-01：真实协调门禁与可核验候选，零生产发送

状态：发布。DSH实施，Codex独立验收。先读pace-real-prep-01-review.md和独立基线。目标是完成授权前可完成的工程准备，**本任务不是付费批次授权**。不得因为用户“继续”而发生产请求。

## 允许修改

coord_coordinator.py（共同校验+真实模式）、run_gate.py（完整清单与必要授权门禁）、pace_eval.py（真实路径必须经授权context，原local行为保留）、coord01_local.py（修故障目标/验证/exit）。可新增production-release验证模块、真实协调CLI/候选构造模块、专用测试。所有新增真实依赖进入CODE_FILES，包含已被coordinator调用的coord01_local.py。coord_ledger.py840f76dd…、BudgetLedger/官方价/选择/消息/Judge/评分/原库与26文本、固定协议/metadata/cache、原22+6测试及历史产物继续冻结。

## A. 补齐已有故障覆盖（先小测）

全局settle真实IO注入必须发生在已完成HTTP与local settle之后、global settle写入时；不能用总fsync次数3冒充settle阶段。记录真实命中event/文件/fd/调用阶段和hook次数、HTTP增量、global pending/unknown/known及next reserve拒绝。用真实os.fsync失败（可用_ append阶段观察辅助定位，不以直接假异常代替实际fsync）。原错误夹具保留并更名说明，新增正确场景。

将全部fault-matrix结果（目标hook命中、状态/金额/后续reserve、B2无目录/ledger/HTTP）纳入driver退出条件；任何预期异常未发生、因无关前置失败、任一场景失败或缺失都非零。小矩阵必须先过，不能继续full验证掩盖。用纯报告变体/轻量反例证明任一故障被改成成功或缺失时exit失败。无需重跑309；原309当前版本证据按原hash引用，不能改绑新指纹。

## B. 真正可审核的50题候选和无副作用预检

新候选唯一run_id与5个唯一batch_id，明确proposed未授权；50题/五块顺序/60-60-60-60-69/309严格按固定协议：benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json，SHA256 4f54c76a5d917d44c3f4559715b45fd58724c4176427dc984d877dc995e05921。旧EVAL-04 source_spec仅可作为溯源，不能充当50题protocol。

交付完整global manifest+5个完整spec（P/A11/S_mmr，repeat1，k16/B8192/c2/λ.7，生成/两个Judge gpt-5 Responses 4096，3个L4安全Judge，共309）；metadata v3、cache/policy、实际材料、当前完整代码清单、当前本地报告/hash、官方Standard价、+16估算和动态Judge预留、停止/封存/不重试边界齐全。候选生产路由https://linxi.chat/v1，只记既有凭据**变量名**，不读取/输出真实密钥。预算US$20仅官方价折算候选，不等同服务方账单/M8，不冻结B/c/S。

提供preview/prepare入口：只读校验完整候选、所有spec/acceptance与hash，输出完整性与缺授权状态。不得创建执行目录、registry claim、ledger，不返回可执行ValidatedContext，不解析凭据或发DNS/HTTP。候选不能只写几个proposed字符串冒充完整spec。正向50题完整预检0请求，负向坏后块/顺序/metadata/cache/protocol/报告/路由/额度/代码清单漂移零执行副作用。

## C. 独立于调用方bool的真实授权入口

保留local模式；新增真实协调入口复用同一run_gated/全局账本/预算/Judge与评分，不新增独立发送捷径。真实执行须有**由评审方在固定批次明确授权后登记的release记录**，绑定精确run/batch/manifest+5 specs/路由/额度/请求数/代码/材料/报告/hash。只设置production_authorized=true、手工验收记录、任意路径伪造approved JSON、local_fixture改false或拿preview结果，都不能产生真实可执行context。

采用固定源代码绑定的reviewer-release登记位置/摘要白名单（简单可审计即可，不引入签名服务）。运行代码只读验证，不提供自动批准/自动登记路径；本轮真实登记位置必须为空/不存在，不创建任何有效生产release。测试仅在monkeypatch隔离的fixture登记位置构造明确fake记录，不能覆盖真实登记。批准记录缺失/摘要不符/ID或spec等漂移，先于registry claim/目录/ledger/凭据/网络拒绝；context每块preflight与reserve校验release未变。真实生产入口不能绕过此边界直接run_gated凭一个bool发送。

真实正向**只在隔离登记+真实loopback stub**验证：spec为真实模式（local_fixture=false，假凭据环境变量），同一公开入口通过审批fixture后15 HTTP/6 completed、双账本与全局封存。无覆盖生产URL的参数或后台fallback；真实候选路由的测试只做无授权拒绝/只读预检，外部网络由独立guard硬禁，不能探测生产服务。审批fixture、生产候选与真实登记必须明示区分。

提供将来获固定批次授权后可运行的CLI命令；当前无release一律零执行拒绝。完整代码/CLI/审批验证路径纳入清单。任何授权前完整性预检不能自行升格为批准。

## 验证、交付与停止条件

先所有小反例和A矩阵，再local15和授权fixture-real15；回归原22+6、必要run_gate/只读/计量测试。代码更动仅门禁/报告，不重复跑309；比较冻结选择/消息/Judge/评分与旧600基线输入不变，按真实版本引用旧全量证据。每场景保留spec/审批fixture/实际HTTP/双账本/partial/closed与退出结果，全部入manifest，不仅tmp计数。guard+strace明确零非loopback连接、原库只读。失败保留，新试验用新身份。

目录benchmark/results/pace_research/runtime/pace-real-prep01-20261103-v1/：完整candidate/、preview报告、fault-matrix修正、local15/、approved-fixture15/、negative-gates/、tests与logs、source-diff/current-code、manifest及同日delivery。本轮结束退出待独立验收，列出剩余外部依赖，不自评真实成功或总体完成。

若被冻结实现阻塞，提交最小反例，不擅自改账本等核心来迁就。零生产生成/Judge/嵌入/路由探针/付费，禁止commit/push；原库与历史封存/失败/探针不改。没有人工时间限制，必要反例不能省略。
