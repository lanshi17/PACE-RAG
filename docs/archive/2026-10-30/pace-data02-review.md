# PACE-DATA-02 验收

日期：2026-10-30。**部分通过，不能整体关闭。** 评审方只读核对、运行本地回归与离线回放、发布后续任务；实现代码改动 0，外部模型/嵌入请求 0。

独立证据：[pace-data02-review-evidence.json](pace-data02-review-evidence.json)。后续任务：[PACE-EVAL-03](pace-eval-03-task.md)。

## 已通过的部分

- 独立回归 **714 passed in 47.02s，exit 0**，仅本地 fixtures；交付测试报告 SHA256 与声明一致。
- 177 个产物/历史文件哈希核对无不一致；DATA-02 manifest 的 19 个文件全部匹配，manifest SHA256 为 `6a8c777a6e4f6cb4b0dda64f9f8b0bbe645fe2991c3ec24ccf7c2833223e5897`。当前 48 项代码指纹汇总与 manifest 一致。
- 2006→2013→2023 家族的来源身份、DOI、原文更新声明与参考文献定位可核对。文件名含 2005 的文档实际出版于 2006；2013 占位身份已解析。两条操作性整文替代有原文依据，不表示每个旧命题都错误，也不证明 2023 至今最新。
- 关系索引能标记旧来源各候选，不再要求每个锚点重复写 version；reviewed_unknown 保持空角色。119、515 的原反例已纠正。
- 保存的四个版本后检场景可独立复算；它们使用首页锚点作为替代项，所报状态正确。
- 保存的本地账本为 15 预留/15 响应、6 completed、无 hard_stop。按实际普通/缓存输入及输出逐笔复算，fixture 的官方价折算合计 **US$0.1362075**；六个完整 final 用原 `score_question` 复算一致，合法负面安全结果保留 final=0。这是本地 stub 证据，不是新增真实成功计量。
- 独立 50 题三臂回放的 per_question/summary 与交付逐字节相同：150 条、42 处选择集合变化、最大 8173 tokens，均不超 8192。它同时复现了下述汇总错误。

## 尚未通过的五项

### D2A：角色依据仍存在语义反例

| 锚点 | 登记 | 实际依据及问题 |
| --- | --- | --- |
| 10 | reviewed_verified / guideline | “it is not yet known whether … should be recommended. The primary aim of this study …”表达未知问题与研究目的，没有提出所标临床推荐；同锚点其他研究结果不能替这条错误依据背书 |
| 62 | reviewed_verified / observation | “What does this study add? This new position statement replaces the 2015 statement …”是声明更新说明，没有给出观察研究发现 |
| 466 | reviewed_verified / guideline | “there is no consensus regarding when in labor ultrasound should be performed …”陈述缺乏共识，不能仅因 consensus/should 就当作推荐依据 |

三处引文与 span 哈希确实一致，问题在角色语义。因此“26 条已原文核实”尚不能全项接受。需要换成同锚点的实质正文依据，或纠正角色/保留 unknown；不能靠补几个关键词规则完成重审。固定 30 条抽样不变，专家审核仍为 false。

### D3A：已验证关系的原文校验可以绕过

在临时 sidecar 中单独修改真实 2013→2023 关系，其他文件不变，`load_metadata` 全部接受：

| 修改 | 应有结果 | 实际结果 |
| --- | --- | --- |
| basis 改为 `{}`，保留 verified=true | 拒绝不可定位依据 | 接受并建立替代索引 |
| reference.basis_sha256 改为全 0 | 拒绝引用依据哈希错误 | 接受 |
| basis.quote 改成原文没有的句子，span/hash 不变 | 拒绝引文与切片不符 | 接受，假引文还进入 version basis |
| new_side.text_sha256 写为全 0 | 拒绝两端身份/文本绑定错误 | 接受 |

原因包括：basis 缺 anchor_id 时跳过检查；reference 未验证；quote 只检查字符串类型；side 的文本哈希未核对。当前真实关系的依据可核对，但加载器的严格性承诺尚未成立。临时文件修改不触及历史材料。

### D3B：整文替代被错误限制到依据锚点

真实 metadata→候选→共同证据包→后检的隔离反例，包中仅放两个真实锚点，手写引用两者的答案，均符合 B=8192：

| 包内旧/新锚点 | 实际后检 | 按 whole_source 应有结果 |
| --- | --- | --- |
| 291 / 533（2023 首页） | mixed_comparison | mixed_comparison |
| 291 / 534（同一 2023 文档正文） | current_unavailable | mixed_comparison |
| 420 / 292（同一 2013 文档正文） | current_unavailable | mixed_comparison |

关系索引将新端定位依据 anchor_id 写入 target_anchor_id，后检又无视 scope 优先按该锚点匹配。整文替代应按目标来源判断包内/引用可得性，依据锚点仅用于溯源；条款替代继续限制到对应条款。这不要求实现传递替代，也不撤销“新版未引不能算 mixed”的已通过语义。

### D4A：保存的本地闭环没有绑定当前运行代码

manifest 的当前清单为 48 项，但交付 `local-acceptance.json` 只有 46 项，缺 `metadata.py`、`pace_metadata_rerun.py`，且 run_gate.py 哈希不同。用保存 spec 原样只读调用当前 `verify_run_gate`，得到：

> 验收记录的代码清单与运行门禁清单不一致

本地 15 请求结果本身可复算；它不能证明当前 48 项代码组合已经在同一验收记录下跑通。当前门禁实现与现有正反向回归可分别通过，但“已保存的完整闭环与当前代码绑定一致”未通过。需在新前置目录用新本地 batch_id 重跑一次；不得改写或重开原 fixture 来补证据。

新门禁已核验协议/frozen_inputs 的实际文件字节，原 sidecar 自由注入反例关闭。另需在下批的 frozen_inputs 绑定实际 26 份规范化文本；目前 source_text_sha256 只与数据库中的哈希字段比较，不能单独代替打开文本文件核验。

### D5：版本条目汇总仍未按权重累计

per_question 中共 **972** 个实际证据条目，独立加总为：

| 状态 | 交付 summary | 实际条目数 |
| --- | --- | --- |
| unknown | 150 | **893** |
| whole_source_superseded | 39 | **79** |

`pace_metadata_rerun.py` 的 Counter 只累计每单元字典的键。150/39 是出现该状态的单元数，可以另列该指标，不能标成条目数。实际条目数应与 n_selected 总和、version_status_entries 都等于 972；角色条目汇总目前算术正确，但仍受 D2A 的语义限制。

## 判定及推进

| 验收面 | 判定 |
| --- | --- |
| 真实来源身份、更新声明、未知当前有效性 | 通过 |
| 119/515、reviewed_unknown、不重复手写版本映射 | 通过，原反例关闭 |
| 30 条角色语义 | 部分通过，D2A 未关闭 |
| 严格关系校验与作用域后检 | 部分通过，D3A/D3B 未关闭 |
| 当前门禁实现 / 保存闭环的当前绑定 | 实现回归通过；闭环绑定 D4A 未关闭 |
| 离线复现、预算 / 版本条目统计 | 前两项通过；D5 未关闭 |

发布 PACE-EVAL-03：先以零外部请求关闭这五项，再在同一任务内按固定参数执行一次 4 题、三臂、最多 27 次尝试、US$3 官方价折算额度的开发批次。前置失败即零发送交付；前置通过无需再次申请发布。评审方不代执行。

所有旧批次继续封存，DATA-02 原文件不改；更正写入新版本并声明 supersedes。LIVE-02 的 6/6、3/3 历史通过项保持有效，EVAL-02 的 309/309、150/150 目标仍未达成。真实中国原文、专家角色审核、16-token 标定继续单列；不等待服务方，B/c/S 与临床结论未冻结。
