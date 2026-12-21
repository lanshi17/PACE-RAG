# PACE-MANUAL-BINARY-01：本地人工判断题脚本

用户明确要求“做一个人工审核的脚本，只做判断题”。DSH具体实现，Codex独立验收。任务是让用户无需填写长表、身份、公钥或签名即可进行本地初步人工是/否判断；原有专家sidecar/正式签核保持独立。不要把旧任务的外部依赖变成此脚本的使用门槛。

只新增 benchmark/pace_research/manual_judgment.py、tests/test_manual_judgment.py、docs/2026-11-05/pace-manual-binary01-usage.md、pace-manual-binary01-delivery.md 和唯一交付 benchmark/results/pace_research/diagnostics/pace-manual-binary01-20261105-v1/。不改其他已有代码/测试/审核包/数据库/历史数据/批准，不创建生产批次，不提交推送。

## 用户流程

标准库本地CLI：.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl

默认只读固定R4完整包（10题/40命题/3臂/120槽）；可选 --question-id 与 --arm 过滤，非法过滤必须在创建输出前拒绝，不需要模型/外网/密钥。每槽依次显示：题干、待核对must_have命题、当前臂完整答案、该臂所有原文证据quote及source/anchor/page/span（不静默截断）。只问一个判断题：“该答案是否表达了这条命题，且得到所列原文支持？” 输入 y/是/1 或 n/否/0，s跳过（留pending）、q保存后退出；空/任意非法输入重问，EOF/Ctrl-C正常保存退出，不推断是/否，不要求理由，不加其他评分问题。是/否合取问题的“否”仅表示未同时满足，不能解释成命题医学上错误。

## 保存与恢复

输出独立JSONL，记录清晰schema/version、固定package manifest hash、slot_id/question_id/must_have_index/arm、answer hash/evidence digest、judgment严格bool（只源于用户明确是/否）、UTC recorded_at、kind=manual_binary_judgment、expert_signoff=false。无expert_verdict/accepted/agent_reviewed=true，不生成正式sidecar，不接评分/生产链。每次明确判断后立即持久保存（flush/fsync或原子落盘），输出失败硬停，不继续或声称成功。

同一 --output 自动恢复，仅跳过已绑定并合法保存的同槽结果；跳过不写bool，后续仍可继续。严格验证现有结果：完整字段/类型、schema、包/槽/题/答案/evidence哈希、合法时间与固定状态字段、重复槽/损坏JSON/错误包/不支持版本/list/bool索引/NaN等必须在追加任何字节前结构化拒绝，不静默修复/覆盖。不可追加到符号链接或被保护原包/证据库/原数据/冻结材料路径；输出路径不能是目录。支持不同过滤后恢复同一完整120槽全集，只以真实已回答槽作为完成统计；完成只称“人工判断已回答”，绝不能把跳过或not_started算完成/专家完成。无需改答案功能或附加流程。

只读包加载校验至少钉住R4 manifest预期sha=3a047e886a8ad72e2b61efd9ec780aa2428b862afdadc22676da962187f343d4及其完整文件哈希/内容来源合同（可调用既有review_packet.validate_packet，不修改它）；输出与resume都精确绑定。公开main失败为结构化JSON/非零，无traceback作为正常协议；交互正文中文简洁，最终统计 answered/remaining/skipped_this_session。

## 验收与交付

有意义测试覆盖真实R4 120槽加载与只读展示、是/否/非法/跳过/退出/EOF/Ctrl-C、逐笔持久与断点恢复、两个过滤器与无效选择、真实存档篡改/任意JSON类型/NaN/重复槽拒绝且输出字节不变、包漂移拒绝、symlink/受保护输出拒绝、持久化故障停机。测试模拟判断必须只放pytest tmp_path明确test-only目录，不写任何真实人工判断到交付，也不创建accepted专家记录。交付保存无人工判断的--help/只读--question-id演示（用q退出）和测试报告，不替用户答题。

先安装实际只读网络guard再导入新模块/跑测试，strace network/openat；全部新临时数据放项目tmp或/data，保留共享历史探针。全冻结核对、代码/测试/报告哈希、测试退出码、真实复现命令、guard/strace保存新唯一目录。不要因guard禁止subprocess绕过，用同进程main/io模拟验收或独立受保护入口。不要新增外部依赖。零PACE模型/嵌入/网络/路由探针/他人消息请求。

使用说明给一条可直接运行命令、按键、筛选/恢复用法与输出位置，产品交互不要出现哈希/信任根/基础设施解释干扰人工判断；哈希只写后台结果和错误定位。完成退出由Codex独立验收。
