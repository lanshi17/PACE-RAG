# PACE-DIAG-02A-R3 独立验收：通过，02A 工程阶段关闭

日期：2026-10-31。依据 [R3 任务](pace-diag-02a-r3-task.md)、[DSH 交付](pace-diag-02a-r3-delivery.md)、[独立机器证据](pace-diag02ar3-review-evidence.json)。实现由 DSH 完成，Codex 仅配置、发布和独立验收，未修改实现。

用户授权更换 DSH 模型供应商后，同一单任务会话从 Ark 改用已配置的 **qwen / deepseek-v4.1-flash-1017**。MCP 桥接继续加载；真实助手响应、工具调用和 R3 交付均已成功，执行退出码 0。旧 Ark 配额失败记录、旧路由和探针均保留；[供应商切换记录](pace-diag02ar3-provider-switch.json) 不构成 PACE 生产路由或付费批次授权。

## 独立验证

- 完整回归 **762 passed in 90.59s，0 failed、0 skipped，退出码 0**。范围沿用已发布任务；禁用 pyc 和 pytest 缓存，使用已封存的 tokenizer 缓存，无资产下载。
- 父进程审计钩子阻止非 loopback 连接；`strace -f -e trace=connect` 覆盖测试子进程，202 次 INET connect 均为 loopback，非本地连接 0。没有把仅覆盖父进程的审计结果扩展成子进程结论。
- 独立重放 R2 原反例脚本：三位置 × 无 response/构造 response，共 **6 个场景全部符合来源契约**。使用真实 SDK 异常、在 SDK 调用点注入，cause/context 丢失；随后走真实适配、单元、预留、结算、partial 和账本。共 6 次 SDK 注入及 6 次实际本地 HTTP 请求。
- 三个构造 response 场景现均为 `sent_status=unknown`、实际 HTTP 状态 null、`http_response_observed=false`、真实上游 ID null；500 与 `sdk-candidate-only` 只留在候选字段，SDK 合成码 500 保留。三处账本 `sent=null`、`request_id=null`、费用 null，首异常硬停，后续两臂未执行，四处错误证据相等。无 response 三场景同样通过。
- 独立逐份调用真实只读门禁，**19/19 新验收通过**；完整 54 项代码映射、材料、cache、v3 元数据、spec、政策及基础报告均匹配当前快照。manifest/final-report 的代码摘要、交付说明、测试源码、基础/最终报告哈希也独立核对一致。
- 直接读取 19 个交付场景的 unit/partial/settlement/ledger/closed。十场景正常 15 响应/6 completed、合法负面安全 final=0；三位置 429/500、断开、真实 HTTP200 头后正文截断均保持已通过行为。截断仍保留真实状态与 ID，正文未完整、unknown、费用未知、硬停，未误记成功或 not_sent。
- 目录碰撞零写入拒绝、同份当前验收正向通过后隔离 transport 漂移拒绝、状态契约与 unavailable 分支均在本次完整回归中实际执行。EVAL-03/04 按冻结协议重新分析，与前轮输出逐对象一致。

## 冻结保护

**878 项冻结输入、169 项 manifest 登记文件、127 项原探针全部存在且哈希一致**，评审前后均复核。数据库仍为 `d80135bce68032793c572b265babaa678a1425e4cc4969d24d7ede16612bf581`，只读 URI quick_check=ok、journal_mode=delete、无旁文件。没有改权限、解冻、释放他人锁或删除旁文件。

执行方本轮已改正探针表述：持久归档 127/127 可核对，执行环境看不到部分 `/tmp` 路径仅是可见性差异，不能当作全局文件消失。EvidenceStore 幂等读写打开的既有局限仍如实保留；字节未变不等于对生产代码作只读保证。

相对 R3 基线，运行代码仅修改 transport 来源判定及代码清单，新增合成对照入口；辅助测试修改已明确声明。选择、预算、评分、提示词、gold、源文、元数据和官方价格的既有代码/材料指纹未漂移。R2 及更早产物没有回写。

## 判定与边界

| 验收面 | 判定 |
|---|---|
| 无观测合成响应与三位置全链反例 | 通过，R2 残余缺口关闭 |
| 真实 429/500、断开及响应头后截断 | 通过 |
| 自动回归、目录保护、helper 漂移、状态契约 | 通过 |
| 当前代码/报告/19 份新验收绑定 | 通过 |
| 冻结库、旧探针、历史材料保护 | 通过 |

**R3 验收通过，02A 限定工程阶段关闭。** 这是当前修订的验收结果；旧 R2 不通过记录继续保留，不回写为通过。DIAG-02 父任务仍有 F4 十题 40 项 must_have 原文核对、64 次时间线、下一次开发评估候选协议三项义务，本轮未执行。

PACE 外部生成/Judge/嵌入请求 0，生产批次 0，无模型探针、补跑、重开或路由切换；DSH 实现助手自身使用用户授权的新供应商，单独列明。完整 50 题真实评估、专家审核、真实中国原文、16-token 标定仍未完成，B/c/S 不冻结。未提交或推送代码。
