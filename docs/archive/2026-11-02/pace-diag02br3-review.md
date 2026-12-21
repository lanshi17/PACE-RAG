# PACE-DIAG-02B-R3 独立验收：通过，附明确评审勘误

DSH 已完成实现并正常退出，Codex 完成独立核对；**DIAG-02B 与 DIAG-02 已发布的诊断任务范围关闭**。这不代表 PACE_RAG 的完整效果验证或临床验证完成。[机器证据](pace-diag02br3-review-evidence.json)、[父任务关闭记录](pace-diag02-closure.json)。

实现沿用 DSH 单任务会话、qwen / deepseek-v4.1-flash-1017 与现有 MCP 桥接。Codex 发布任务、执行独立验收和编写评审文件，未修改实现。初次/R1/R2 不通过或部分通过记录保留，未回写为通过。

本次独立验证结果：

- 项目 `.venv` 主回归 **776 passed、1 deselected**；故意触网的网络保护测试单独 **1 passed**。合计 777 个不同测试通过，两次最终运行退出码均为 0。最初误用系统 Python 的依赖失败报告保留；没有用它代表实现失败。评审分解脚本最初把绝对残差当有符号数的四处误报也保留并明确更正。
- 真实 `validate_records` 正向 v3.1 通过；在合法格式上独立施加 **原 12 种损坏 + must_have 四种来源链接损坏 + extra 四种来源链接损坏，共 20/20 拒绝**。执行方自测 52/52 单列，没有冒称全部由评审独立重放。
- 逐题阅读十题保存答案、40 项 must_have、120 条逐臂表达判断；核对 77 条证据引用、60 条主命题链接与 20 条额外事实链接，共 80 条链接的 DB source/anchor/page、正文范围、quote/hash、答案标签与包映射。36 条 absent 均没有伪造使用。第 2 题四腔覆盖改为有限 partial；第 10 题胃部原文假阴性已更正，引用确在已选 anchor 270 的 [39019,39106)。
- 以先前独立重建结果核对当前 30 个包的选集、四个 canonical 哈希与 F，无差异；285 候选与完整文本可定位。20 行配对分解用原单元 Decimal 重算一致，最大绝对存储残差 4.24e-7。P−A11 平均 −0.0310393557，P−S_mmr −0.0303320261，仅作诊断，不据此调参或宣称优越性。
- 原始账本逐笔核对 64 次 reserve→settlement：63 response、1 error。已知按 OpenAI 官方价折算 US$1.44507175，未知预留 US$0.05157，总额 null。末笔 request_id/HTTP status/usage 缺失不倒填；61.9984803 秒仅为观测间隔，不推断超时、重试或服务端原因。
- 独立 CLI 在硬网络保护下可重建诊断结果；13 项核心产物去除明确的生成时间字段后逐对象一致。候选协议固定 50 题、三臂、repeat=1、150 单元、309 请求、五块 60/60/60/60/69；安全题身份、实际 Judge 消息发送前预留、未知预留占用、跨块停机及同一统计族保持正确。
- **1558 冻结输入、54 生产文件、37 项登记交付文件全部哈希一致**；当前代码与 manifest 一致。数据库 readonly URI quick_check=ok、journal_mode=delete，SHA256 仍为 d80135bc…，无旁文件；原探针及持久归档在冻结清单中核对不变。
- `strace` 覆盖主回归子进程，202 次 INET connect 均为 loopback；独立 guard 与 CLI 各 0 次 INET connect。没有观察到本轮评审的非本地请求。

评审附加勘误须与交付一起使用：第 3 题额外事实第一条 evidence 的真实 anchor 是 265，但 note 把它说成 E2→269。实际 source/span/hash 有效，说明文字混淆；**265 的 BPD 丘脑片段只作相关上下文，不能证明平面归属**。答案实际引用的 269 单独不足证明该归属，511 正文可独立支持但未被该答案引用。该有限诊断已在[独立评审注记](../../benchmark/results/pace_research/diagnostics/pace-diag02br3-review-20261102-v1/review-annotations.json)明确纠正，原交付不覆盖。本次验收不把每条已登记链接当成充分语义支持，也不声称已穷举所有潜在引用。

判定范围为 agent 原文诊断与工程完整性，`expert_reviewed=false` 保持。此前 [02A-R3 工程验收](../2026-10-31/pace-diag02ar3-review.md)覆盖 F1/F2/F3；本次补齐 F4、64 次时间线和未执行候选协议，因此关闭父任务的原有义务。独立档案含 220 个登记文件，manifest SHA256 为 dcc4563a…。

下一阶段候选为固定 50 题完整开发评估，预算候选 US$20；**协议仍 draft、executed=false、production_authorized=false，预算候选不是付费授权**。未创建生产批次、未发 PACE 生成/Judge/嵌入请求，旧批次未重开补跑。DSH 助手自身的授权推理调用另计。专家审核、真实中国原文、16-token 余量标定继续未完成，B/c/S 不冻结；未提交或推送代码。
