# PACE-REVIEW-PACKET-01-R1：审核包外部绑定修订

DSH 单任务实现，Codex 独立验收。先读上一轮独立验收及其11份完整反例。旧 v1/v1b/v1c/v1d、历史分析和原始F4诊断不变。

## 准确范围

固定10题，总计40项 must_have，三臂合计120个待专家审核槽位；不是每题40项。SPECIAL四题严格取EVAL03，NORMAL六题严格取EVAL04，集合沿用 review_packet.py。禁止按分数挑题、静默跨批次fallback、stub代替答案。每臂保留完整真实答案与证据；本任务不判命题支持，不生成任何 expert verdict 或 agent_reviewed=true。

只允许修改 `benchmark/pace_research/review_packet.py` 和 `tests/test_review_packet.py`；可新增同前缀的纯审核包校验模块/测试。选择/渲染/评分/Judge/账本/CLI门禁等运行代码、原22+6测试、数据库/26全文、所有已有材料冻结。新文档仅在2026-11-04新建。新交付唯一目录：`benchmark/results/pace_research/diagnostics/pace-review-packet01r1-20261104-v1/`，失败重试须新后缀，不覆盖。

## 验收要求

1. 建立独立于待审包自报哈希的可信输入绑定。读取本任务冻结索引/发布文件：dataset、EVAL03/04 units、DB、26源全文的实际哈希必须匹配发布快照。校验器不能信任包中自行指定的artifact路径或改过的manifest。输入缺失/漂移显式报错，不能重写可信索引。
2. 校验精确40个(question_id,must_have_index)键与原始题干/命题/元数据，三臂精确，无重复/缺项/多项。严格固定qid->历史批次；artifact/unit/answer/package四层哈希、实际正文和状态等逐项绑定到该历史单元。canonical序列化规则写清。无静默fallback。
3. 对每个历史选中证据逐项绑定index/source/anchor/clause/页码/span/文本哈希/引用状态与映射；不能删除整组、null quote、改source或跨锚点。DB以URI mode=ro读取；全文从evidence_store/texts/<source_id>.txt取得，校验source_documents全文哈希、完整字符span边界、quote逐字相符、chunk哈希相符。来源original_file与实际text_path区分。缺保存citation_map则mapping=null且统计；DB可取到的全文来源元数据正常读取，不伪造引用映射。coverage区分证据引用次数、唯一source/anchor、缺映射、缺全文/答案、待审核槽位。真实缺失项保留并报错，不能声称完整。
4. 每个命题的每臂有独立expert_verdict=null、agent_reviewed=false、pending_external_review、reviewer_id/time/basis_quote/span=null；合计120。JSONL和CSV逐项一致，schema约束真实结构、三臂和身份；不留含糊的共享判词。允许六类判词枚举沿用，均不得填写。
5. 公开build/validate入口；validate只读，损坏JSON/类型/缺字段/文件/非法路径等稳定返回结构化不通过并CLI非零退出，不抛未捕获异常。manifest列全部交付文件哈希及输入/代码/规则绑定；CSV、schema、coverage、完整性报告亦要校验，不只自报ok。代码清单冻结并参与验收；校验器不可通过重算自身期望数据而漏掉篡改字段。
6. 用完整有效40行包逐个测试11反例，并加入package/映射/页码/CSV/coverage/schema/manifest/输入漂移/每臂review槽位/错误类型等反例。每例先证明前置包通过，变更后重新计算包内关联哈希/manifest以排除只验证自哈希的假通过，明确拒绝原因对应变更，禁止只留一行或靠无关前置缺失拒绝。不得修改原被冻结测试。
7. 新交付含可复现命令、当前代码与测试哈希、实际测试报告/退出码、机器可读反例结果、输入冻结前后核验、manifest。生成/校验/测试用现有read-only+网络guard及strace，禁止证据库写入、外部网络/DNS、模型/嵌入/路由探针/生产账本。DSH自身推理服务不在PACE实验请求计数内。不能只自报0网络。

先核查冻结库阻塞：readonly访问、源文件可读及全hash匹配，保留旧探针与失败材料，不改权限/复制库改写/探测生产路由。无法满足如实记录并退出。本轮不重跑309请求，不改变任何历史候选的指纹或已封存验收。

## 交付边界

独立验收仅关闭审核包工程，专家审核仍外部待办。16-token未标定、M8未知、B/c/S未冻结、US$20仅候选非授权、真实50题评估未完成、production_ready=false。不得新增付费批次、commit/push。完成退出，等Codex验收。
