# PACE-DIAG-02A-R2 独立验收：部分通过，响应来源反例未关闭

日期：2026-10-31。执行方为 DSH 单任务会话 `session-14fbf79f-1eb6-43c9-9231-14321ae9fc4f`；Codex 独立验收，未修改实现。依据 [R2 任务](pace-diag-02a-r2-task.md)、[交付](pace-diag-02a-r2-delivery.md) 与 [机器证据](pace-diag02ar2-review-evidence.json)。

独立回归 **757 passed in 67.80s，0 failed、0 skipped，退出码 0**。父进程审计钩子阻止非本地连接；另用 `strace -f -e trace=connect` 跟踪全部子进程，196 次 INET connect 均为 loopback，非本地连接 0。测试报告及原始跟踪均已保留。

## 已通过

- 566 项冻结输入、119 项 manifest 登记文件全部哈希一致，数据库仍为 `d80135bc…`。只读 URI `quick_check=ok`、`journal_mode=delete`、无旁文件；未解冻、改权限或释放他人锁。
- 当前 53 项代码映射与 13 份新验收一致，逐份调用真实只读门禁通过，基础报告、材料、pool-cache、v3 sidecar、spec、政策均通过现有校验。R1 的最终绑定缺口已关闭。
- 独立读取 13 个场景的 unit、partial、settlement、ledger、closed：十场景 33 次本地请求；正常 15 响应/6 completed、合法负面安全 final=0；三位置真实 429/500 与无响应断开分别在 1/2/3 次预留后停机，后续 not_started，费用未知，账本封存。
- 三位置真实 HTTP200 头后正文截断均保留真实状态及 ID、`response_body_complete=false`、发送 unknown，未记为成功或 not_sent；原始四处错误证据相等。该真实截断缺口已关闭。
- 新自动回归确实新建 SDK+loopback 场景并读原始文件；目录碰撞在写入前拒绝；隔离 helper 先正向通过，再仅改 transport 副本由编排门禁明确因指纹拒绝。两项均经独立完整回归执行。
- `answer_judge_unavailable`、未知状态拒绝、运行时/分析契约一致性均有实际自动反例；EVAL-03/04 按各自冻结协议重算，与 R1 和本轮输出逐对象一致。

## 未通过：候选 response 仍能被提升为真实观测

`transport.py` 在没有响应头观测且异常链不含白名单底层异常名时，仅凭 `exception.response` 就返回 sent、`http_response_observed=true`、`response_body_complete=true`。这违反 R2 第一节“异常类名和 response 属性本身均不能替代来源依据”。本轮自动测试仅对答案 Judge 注入带 `RemoteProtocolError` 的合成异常，未覆盖 cause 丢失后的三位置对照。

评审使用真实 SDK 异常对象，在 SDK 调用点隔离注入，不模拟适配结果；经过真实生成/两类 Judge 适配、执行、结算、partial 和账本。每个位置分别测试 `response=None` 和 SDK 构造 `response=500 + x-request-id=sdk-candidate-only`，不附加底层异常链：

| 位置 | 无 response | 构造 response 后的实际错误结果 |
|---|---|---|
| 生成 | unknown、实际状态 null，通过 | sent、实际状态 500、上游 ID 被填入候选 ID，未通过 |
| 答案 Judge | unknown、实际状态 null，通过 | 同上，未通过 |
| 安全 Judge | unknown、实际状态 null，通过 | 同上，未通过 |

三个失败分支都没有收到目标请求的真实 HTTP 响应，账本却记录 `sent=true`、候选 ID 成为 request_id。unit/partial/settlement/ledger 四处一致地保存了这个错误判断；费用仍为 null、首异常硬停有效。这是来源判定错误，不是成功计量或费用归零错误。

独立六个场景共 **6 次实际本地 HTTP 请求 + 6 次 SDK 异常注入**；预留数分别为生成 1、答案 2、安全 3，各两组。原始路径见机器证据。复现脚本及原始文件存于 `benchmark/results/pace_research/diagnostics/pace-diag02ar2-review-20261031-v1/`。

## 探针与执行环境的核对

交付的 `probes-preservation.json` 称 125 项 `/tmp` 文件缺失；评审环境核对 **127/127 全部存在且哈希一致**，前后两次均成立。不能沿用“历史探针消失”的全局结论。DSH 执行环境对 `/tmp` 的可见性与评审不同，具体原因未额外证明；本轮没有探针丢失证据。原始快照保持不变，评审另将全部 127 项按原哈希归档到交接目录的 `preserved-probes/`，便于执行者不依赖 `/tmp` 可见性核查。

执行方排查的冻结库权限/锁阻塞未复现；缺 tokenizer 缓存和宿主 NO_PROXY 格式问题已记录，随交付的静态缓存可用于离线回归。EvidenceStore 幂等读写打开的局限保留，不把“字节未变”冒充只读保证。

## 判定

| 验收面 | 结论 |
|---|---|
| 状态契约、历史分析与自动回归 | 通过 |
| 十场景、真实头截断、目录保护 | 通过 |
| 最终代码/报告/13 份新验收绑定 | 通过 |
| 无观测合成 response 的来源判定 | 未通过，三位置均有反例 |
| 冻结输入、已有探针与历史保护 | 通过；更正执行环境缺失陈述 |

**R2 不判完成，02A 及 DIAG-02 保持未完成。** 发布 [R3 限定修订](pace-diag-02a-r3-task.md)，只关闭上述剩余来源反例、补齐三位置自动对照并在新目录重建最终绑定；不回写 R2 产物。

评审 PACE 外部生成/Judge/嵌入请求 0，生产批次 0。DSH 实现助手使用用户已授权的既有提供方，另有执行方披露的一次公共 tokenizer 静态资产下载，均不混作 PACE 请求。未提交或推送代码。F4、64 次时间线、候选协议继续保留父任务义务；完整 50 题评估、专家审核、真实中国原文、16-token 标定未完成，B/c/S 不冻结。
