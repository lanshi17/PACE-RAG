# PACE-EVAL-03 验收

日期：2026-10-30。**真实批次执行、完整评分与计量通过，批次保持封存；原五项具体反例已解决。分析中的中位数、v3 校验完整性和本地报告引用仍需更正，不能将所有交付项一并关闭。**

独立证据：[pace-eval03-review-evidence.json](pace-eval03-review-evidence.json)。后续任务：[PACE-EVAL-04](pace-eval-04-task.md)。评审方实现改动 0，外部模型/嵌入请求 0，仅核对、本地回归与离线回放。

## 1. 真实批次与当前绑定

| 项 | 独立核对 |
| --- | --- |
| 发布规格 | 最终 spec 精确等于已发布 immutable_spec 加机械生成 metadata；题单/路由/模型/额度无偏离 |
| 发送前门禁 | 当前代码、材料、最终报告、8 个 v3 sidecar、33 个 frozen_inputs 均匹配，生产验收只读复验通过 |
| 账本 | 27 个 reserve 与 27 个 response 一一对应，12 生成/12 答案 Judge/3 安全 Judge；0 error，无重复结算 |
| 单元 | 12/12 completed，0 not_started，hard_stop=false；题→P/A11/S_mmr 顺序与安全清单一致 |
| 费用 | 27 精确、0 上界、0 未知；按普通/缓存输入和输出逐笔 Decimal 复算，合计 **US$0.75578575**，低于 US$3 |
| 预留 | 各步按实际消息计数+16、完整4096输出上限；输入/输出/费用均未超预留 |
| 评分 | 原 score_question 直接消费保存的 Judge payload，12 个完整 final 逐项一致；无二次 Judge 请求 |
| 消息/引用 | 从真实 eligible_pool、v3 元数据与共同渲染器重建12个选择/证据包/生成消息，全部一致；答案与安全 Judge 消息、引用回指及版本后检可复算 |
| 留存 | partial 为12 generated、12 judged、3 safety、12 unit_pre_scoring；已取得结果与最终单元一致 |
| 封存 | closed 记录27响应、12完成、无hard_stop；未续用旧批次额度，账本中无额外尝试；继续不可重开 |

数值 HTTP 状态未单独保存（null），不补造200；成功判定依据可用响应、request_id/model/usage与完成单元。成本为“按 OpenAI 官方价折算成本”，不是中转站账单；reasoning_tokens 未重复加算。16-token 在本批没有超预留，仍不构成标定。

## 2. 五项具体反例的复验

- 10 的角色现为 observation，依据为 Recent studies showed 的实质结果；62、466 为 reviewed_unknown、空角色。固定30条样本未更换，状态为24 verified/6 unknown，expert_reviewed 均 false。该状态统计不替代专家审核。
- 四个原 loader 反例均已独立重现为拒绝：空basis、错误reference span哈希、假quote、错误side全文哈希。当前实际关系的 span、引文、完整文本哈希均可核对；下节另列缺字段/其他哈希字段的完整性问题。
- 真实291/534、420/292包内只引旧版为stale_only，两者都引为mixed_comparison；条款限制对照仍为current_unavailable，未扩大为整文。
- 新本地fixture与当前48项代码/v3 sidecar一致，账本15响应/6 completed、无hard_stop；六个完整final可复算，合法负面安全保留final=0。fixture精确折算为US$0.13567，说明中的US$0.136是三位小数显示。其报告引用问题单列，不撤销已核对的代码/sidecar绑定。
- v3的150条离线记录按权重加总为unknown=886、whole_source_superseded=76，共962，等于n_selected与version_status_entries；角色总数也为962。独立重跑per_question/summary逐字节一致，最大8173≤8192。

独立相关回归 **723 passed in 55.21s，exit 0**，仅本地HTTP fixtures。231项当前/历史文件哈希核对一致。相对上一轮48项实现仅metadata.py、version_safety.py、pace_metadata_rerun.py变化，位于授权范围；历史封存与DATA-02文件未改。

## 3. 三项未关闭的交付问题

### A1：两个中位数计算错误

四题分数、差值、均值、bootstrap区间、exact sign及Holm均可复算；中位数应对偶数样本取排序后中间两项的平均：

| 对比 | 均值 | 交付中位数 | 正确中位数 | bootstrap95% |
| --- | ---: | ---: | ---: | --- |
| P−A11 | −0.032065 | +0.013775 | **−0.006915** | [−0.121909, +0.033240] |
| P−S_mmr | −0.040509 | +0.017472 | **−0.026243** | [−0.102739, +0.021721] |

两项均2改善/2变差，exact sign p=1，Holm p=1。此更正不改变区间跨0和小样本限制；不能据非显著结果证明“无差异”，也不能据负均值证明方法劣势。

原paired-analysis及交付文档保存原样。新任务应从封存units用可复现的无网络分析入口生成版本化更正，声明supersedes原分析的具体字段、原SHA256及新代码/协议来源，不向封存批次追加文件或请求。

### A2：v3必需哈希仍可省略，依据全文哈希未核对

在临时副本中只改真实2013→2023关系：

| 修改 | 当前结果 | 应有结果 |
| --- | --- | --- |
| 删除new_side.text_sha256 | loader接受，仍建立已验证替代索引 | 拒绝v3在库端缺失必需绑定 |
| basis.text_sha256改为全0，保留正确span/quote/basis_sha256 | loader接受 | 拒绝依据锚点全文哈希错误 |

原四例确实修复，但`expected_hash is not None`使端点哈希仍可省略，basis/reference的全文哈希字段也未实际验证。当前实际v3数据没有这些错误，且本批8个文件与26份原文均绑定一致；这项缺口不倒推本批使用了错误原文，但必须在下一批前补齐校验。

### A3：本地验收引用的报告哈希已不匹配

本地验收的代码48项与v3一致，但其local_acceptance.report_sha256为`935af0af…`，同一路径当前报告为`03c7d756…`。只读调用verify_run_gate得到“本地验收报告哈希不一致”，原阶段报告没有单独留存。

生产验收绑定最终`03c7d756…`报告并可复验，此问题不影响27次真实结果的当前生产绑定。下一任务需使用不同路径的不可变阶段报告，再生成新的本地fixture；不得重写EVAL-03本地验收或覆盖已引用报告来补证据。

## 4. 继续推进

发布PACE-EVAL-04，先以零外部请求完成A1/A2/A3，再执行新的固定50题三臂开发批次：**309次尝试上限、150单元、官方价折算US$20**。使用现有合法v3文件，冻结选择、渲染与评分；不按四题结果调优。

EVAL-03执行事项关闭、旧批次继续封存；原完整50题开发目标尚未达成，将由独立新批次验证，不继承旧额度或输出。中国原文缺失、专家审核、真实冲突与当前有效性未知继续如实标记，不等待服务方；B/c/S和临床结论未冻结。
