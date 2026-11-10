# PACE-EVAL-05-PREFLIGHT 独立验收：部分通过，限定返修

DSH 正常退出，自报791 passed；27登记产物、1828冻结输入、54生产文件哈希一致。独立重建150上下文，选择/token与600个canonical哈希均一致；冻结v3 per_question逐字节一致。生产只读/跨块协调/本地新15请求保持blocked，未发布付费批次。

本轮不接受完成，实际反例见[机器证据](pace-eval05-preflight-review-evidence.json)：

- 规格验证接受总臂EXTRA、假模型、块production_authorized=true、把1微美元余量伪写0，4例。
- 模拟器接受额度1下两次0.8未结算预留（occupied仍0）、负数预留、未知结算全局停机后在已开始B1继续预留，3例。既有自测只核几条成功路径，不能证明预算/停机契约。
- 调度验证接受kind与key不符、Judge早于生成、错题整体重命名、B2先于B1，4例。键唯一/前置字符串存在不等于顺序和冻结身份正确。
- 历史审计将所有消息判无法重建不成立。独立用保存PU-L1-001/P答案、包内全文与冻结gold构造Judge消息，原预留hash a7b76668…与输入8262均逐位匹配。需逐笔重建并对齐，确有缺失才标无法重建；16token仍不作标定。
- 原全套回归命令在原工作区运行，包含直接构造原EvidenceStore的旧fixture。源码构造有读写连接及DDL；没有隔离/只读跟踪证据时，文件字节未变不能证明“测试仅mode=ro”。791通过报告保留，后续相关测试必须保护原库；若跑旧套件须使用副本/隔离并记录接缝，不能拿测试改生产就绪状态。

另需把spec草案字段整理为现有真实门禁的结构（endpoints generate/judge、顶层安全题单/布尔安全开关、块额度、完整metadata绑定）；当前草案不能仅填batch_id就成为有效发布规格。仍然不创建生产batch_id/acceptance/ledger。

由DSH执行[R1限定任务](pace-eval-05-preflight-r1-task.md)，Codex独立验收。初次交付和负面评审不改；原任务已通过的50题重建不调权重/配置迁就返修。
