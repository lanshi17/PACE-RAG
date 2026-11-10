# PACE-DIAG-02A-R3：仅修订无观测合成响应与三位置回归

日期：2026-10-31。状态：**已发布，可经同一 DSH 单任务会话执行。** Codex 发布并独立验收，DSH 实现。依据 [R2 独立验收](pace-diag02ar2-review.md)、[反例证据](pace-diag02ar2-review-evidence.json)、[冻结输入与当前代码基线](pace-diag02ar3-inputs.json)。

新目录：`benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/`。说明：`docs/2026-10-31/pace-diag-02a-r3-delivery.md`。所有 R2 及更早产物、报告、验收、封存、探针不可覆盖。保持当前桥接插件、既有路由配置及单任务会话，不重新安装或输出凭据。

## 唯一必要修订

没有真实响应观测时，SDK 异常对象的 response、状态码、候选 ID 及异常类名均不能单独证明上游 HTTP 响应。尤其在 cause/context 丢失或底层错误类名不在白名单时，不得将构造 response 提升为 `http_response_observed=true`，不得把其 ID 写作真实 upstream_request_id/request_id。

- 无实际观测：发送 unknown、实际 HTTP 状态 null、真实上游 ID null；合成码和候选状态/ID/来源单列。仅明确发送前失败保留 preflight/not_sent。
- 已由真实 SDK HTTP hook 观测到的 429/500 仍为 sent、实收状态/ID；真实 200 头后正文截断仍保留真实头、正文未完整、unknown/费用未知/硬停。
- 保留原始异常链和已有四处证据贯通，不改变预算、选择、评分、提示词、源文、gold、元数据或生产路由语义。

评审反例脚本与六份原始结果位于 `benchmark/results/pace_research/diagnostics/pace-diag02ar2-review-20261031-v1/`；可只读复核，不在原目录执行脚本覆写。脚本如需运行，复制到独立新目录，基础报告也放入该目录。

## 必须补齐的自动对照与交付

1. 生成、答案 Judge、安全 Judge 三位置均覆盖无 response 合成 500、构造 response=500+候选 ID。至少六个无 cause/context 的 SDK 注入场景，走真实 SDK 调用点、适配、单元、预留/结算/partial/ledger，不能模拟最终适配结果；保留已有带 transport cause 的测试。对候选不升级、usage/费用未知、跨文件证据相等、后续 not_started、无重试、封存逐项断言，保存原始文件。
2. 复用已通过的参数化 R2 矩阵入口，在 R3 新目录和新本地 ID 下生成十场景及三位置真实截断。避免重写已通过链路；矩阵请求数量仍为 33+6，本轮合成场景实际 HTTP 数与注入数另列。
3. 代码稳定后，先新基础回归报告，再新验收和原始场景，最后最终回归和只读绑定复核。全清单映射（当前 53 项，新增运行依赖须纳入）、报告、材料、cache、v3 sidecar、spec、政策均与最终代码相符。任何代码再变化，换新目录/ID重建，不能回写已有绑定。
4. 继续执行现有目录碰撞保护、同份当前验收正向/隔离 transport 漂移拒绝、状态契约与历史分析回归。本轮只读复核冻结库；记录 `freeze-blocker-check.json` 和 `probes-preservation.json`。评审已确认 127 原探针全在且哈希相等；其持久归档及索引位于交接目录 `preserved-probes/`，不得再将执行环境看不到 `/tmp` 声称为全局文件消失。
5. manifest 登记所有新原始文件、自动断言、base/final 报告/命令/退出码、完整代码映射与逐份验收绑定结果。执行方仅报告交付，独立验收由 Codex 进行。

回归范围沿用：`tests/test_pace_*.py tests/test_official_pricing.py tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py`，`-o addopts= -q -p no:cacheprovider`。使用 R2 已有且哈希固定的 tokenizer 缓存；禁用环境代理并规范化 NO_PROXY；不重复下载公共资产、不使用生产 key。

本任务 PACE 外部生成/Judge/嵌入请求 **0**、付费额度 **0**，无生产 batch/验收/账本、探针、补跑、重试或路由切换。不得改权限、解冻、删除数据库旁文件、释放他人锁、提交或推送代码。F4、64 次时间线、候选协议不在此范围；完整 50 题真实评估、专家审核、真实中国原文、16-token 标定仍未完成，B/c/S 不冻结。
