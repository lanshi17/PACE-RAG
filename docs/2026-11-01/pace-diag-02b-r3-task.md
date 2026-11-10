# PACE-DIAG-02B-R3：来源身份与原文判断的限定修订

状态：已发布；DSH 实现，Codex 独立验收。[R2 评审](pace-diag02br2-review.md)、[反例机器证据](pace-diag02br2-review-evidence.json)是本轮依据。R2、R1、初次交付及全部评审/报告/探针不可覆盖。新目录 `benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/`，说明 `docs/2026-11-01/pace-diag-02b-r3-delivery.md`。

## A. 链接源文的身份、范围和哈希必须实际 fail-closed

正向合法 v3 上四个独立反例都被接受，见 R2 review/link-binding-probes.json 和四份 probe-records。必须先重现，再修实际 validate_records→_check_link 路径：

- 源文 source_id 必须等于 SQLite mode=ro 中 label→package→anchor 的真实 source_id；source_text_sha256 与冻结源文及数据库 source_documents 一致。
- char_start/end 为严格整数（拒绝 bool）、0≤start<end≤source 长度，且包含在该 anchor 的真实范围；越界/负数不能靠跳过切片比较通过。
- source span 与 quote 逐字一致，quote SHA 一致；page_start/end 与 anchor 身份一致。标签 quote/hash/位置、label/index/anchor 映射也要一致。
- 同一 helper/约束用于 must_have 与 extra claim 的每条链接，不只验证旁边 evidence 清单。源文身份不能从外部传入 source_text 信任，更不能依靠另一个 evidence 正确就放行这条错误链接。
- 新增四个实际反例单测/重放，另加 extra 位置和错 page、bool span 等同类边界；原 12 种损坏在当前合法格式上仍须全部拒绝。校验损坏输入先于写输出，现有目录冲突零写入保持。

## B. 修复实际原文假阴性

第 10 题 S_mmr 的腹部句（“胃的存在、位点及形态”，实际 [E4]）引用 anchor 270，page 9。该 chunk 不只有胸腹过渡，在末尾明确包含：

`The presence, situs and shape of the stomach should be\nexamined (GOOD PRACTICE POINT ).`

source=ISUOG-midtrimester-2022，span [39019,39106)，quote SHA `2106361c282fb823e327cf34d5a149de8b6245dac011b16ecc3b53bcb1e89a15`。读取整段实际原文核对，以此修正 evidence/link/assessment/causes；不能继续声称270不含胃，仅用266 stomach visible替代。用新阅读修订 supersedes R2 v3 路径/hash，不修改历史误判记录。其余已通过的跨页准确性、丘脑正文、研究时窗限定、007/010附加事实及完整Judge payload保持。

## C. 第 2 题的表达层次和链接位置

item 2 的 must_have 是“四个腔室的大小及近似对称”。原文把整体心脏面积、心室相近、两心房近似等大分别描述，现有 discussion 也说不能互相替代。

- P 实际写整体心脏1/3、心室相近，未明确心房近似等大；不要标完整 explicit 覆盖。A11 开头“四个腔室及其相对大小”允许作为表述差异判读，但要保存该原句位置并说明未逐项写心房等大，不可只用整体心脏大小作完整依据。S 原有限 partial 保持。
- 当前 A11 记录仅保存心脏1/3的表达 span，却将后面心室段落 E1 绑定到此 span，完全相同链接还重复。按实际 claim 的表达部分保存位置、label scope 与对应源文；多段表达需要明确覆盖范围/分片，不能把不在该段的引用假称“同一列表块末尾”。去掉完全重复链接，不把数量当覆盖证据。逐条复核其余 link 的 scope 是否与其 claim span/源文一致，未引用表达可以保留明确表达但 claim_used=false，有限判读不要硬凑链接。

## D. 边界与交付

只允许当前独立 diag02b_offline/probes/test 及新增离线依赖；54 生产代码、选择/权重/评分/提示/gold/源文本/元数据/价格/生产预算不可改。先复核冻结库阻塞，沿用 readonly URI、缓存、硬网络阻断，保留原127探针/持久副本；不得构造迁移式EvidenceStore或操作锁/权限/旁文件。

保留已通过的30包四哈希、285候选/F、20配对分解、64请求时间线和候选协议，不重新扩实验。新入口产物/manifest/当前代码哈希/报告完整绑定；失败阶段报告另存，不覆盖。完整回归在代码最终状态执行，guard故意触网测试可独立运行避免外层审计冲突，清楚分别报告。执行结束退出交给Codex复验，不自行宣布已验收。

无PACE生成/Judge/嵌入请求，无生产探针/付费批次/重开补跑，无commit/push；DSH助手授权调用单列。50题真实完整评估、专家、中国原文、16-token标定仍未完成，B/c/S不冻结。修订结果必须真实反映完成/未完成，不用测试数替代文本判断。
