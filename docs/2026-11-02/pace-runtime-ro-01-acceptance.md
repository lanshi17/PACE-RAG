# PACE-RUNTIME-RO-01 最终独立验收

判定：**经 R1、R2 修订，限定工程范围通过。** DSH 经已有单任务入口与 MCP 桥接实施；Codex 独立复验，未代改实现源码。不代表整体 PACE_RAG 生产就绪或效果优越性通过。

验收对象：`benchmark/results/pace_research/runtime/pace-runtime-ro01-r2-20261102-v1/`。交付 manifest SHA256：`463f612227e3765d78056f6aaff44789912b9c7ca3e126daacaf93a66f3341bf`。

## 独立证据

| 验收面 | 结果 |
| --- | --- |
| 显式只读 API、特殊字符路径、写入口提前拒绝、缺库不创建、metadata 生命周期 | 7 项独立检查通过 |
| 真实连接的初始化及退出清理、门禁 PRAGMA 失败关闭 | 8 个错误注入检查通过 |
| 运行源码相关回归 | R1 独立 21 passed、exit 0；R2 当前 54 运行源码与该版本一致 |
| 驱动守卫 | 新相关测试 1 passed；另 8 个独立审计事件反例全部拒绝，无真实写入/外网请求 |
| 全新独立 gated 正向 | 15 HTTP / 15 预留 / 15 响应 / 6 completed，封存；合法负面安全 final=0 仍 completed |
| 生成 429 | 1 HTTP / 5 not_started，首异常停机、封存、不重试 |
| 安全非法 verdict | 9 HTTP / 3 completed / 2 not_started，首异常停机、封存、不重试 |
| 五类完整入口门禁反例 | 真旧指纹、当前漂移、metadata hash、报告 hash、未绑定生产路由：均零运行目录/账本/HTTP |
| 实际消息 | 交付 15 份及独立复跑 15 份完整 body，三类 canonical 消息、reserve 摘要、模型/cap/端点、ID/usage 均匹配 |
| 选择与渲染保持 | 150 上下文、600 canonical 哈希、anchors/token 无差异；后续运行源码未变 |
| 先决与最终报告 | 两份报告 driver/test 源码哈希与当前文件一致；54 项运行代码、报告 path/hash/exit 0、材料/metadata/cache/policy 绑定一致 |
| 冻结与只读 | 2149 输入、350 额外文件、当前 54 源码、旧 54 快照匹配；DB/26 原文/stat/旁文件不变；独立 strace 原路径写打开 0、25 次 INET 连接全 loopback |

正常 partial 文件为 **21 条阶段记录**：generated 6、judged 6、safety 3、unit_pre_scoring 6。评审初次校验误把行数当完成单元数 6，检查阶段内容后更正，原错误假设与修正记录均保留；不是实现故障。

证据目录：`benchmark/results/pace_research/runtime/pace-runtime-ro01-r2-review-20261102-v1/`（独立新本地账本、消息核对、strace、源码副本、冻结自检、执行器退出记录）。

- acceptance-evidence.json SHA256：`27fa097154d5090901aeeea5f55a2793eec24d684703d7e48094f969e4b4a11e`
- review manifest SHA256：`a9022d54c25cd119a87ac1558b696e871bd65e825a06abf020fb2a23dd04f34c`

原 v1 执行曾删除重建已封存本地产物，仍判退回，不因本次新版本通过而被改写为合规；无法恢复的旧本地版本不补造。R1/R2 使用全新目录和唯一批次，旧剩余材料及评审记录保留。守卫按本任务路径与事件核验，不宣称通用安全沙箱。

## 就绪状态与边界

生产查询只读接线：pass；新 gated 本地 15 请求闭环：pass；跨块全局协调：**blocked**；整体 `production_ready=false`。

本工程单零 PACE 生产生成/Judge/嵌入请求、零生产探针、零生产批次；US$20 仍无花费授权。DSH 助手推理沿用已有授权供应商，与 PACE 生产发送分开登记。无 commit/push。16-token 余量仍估算，B/c/S 未冻结；专家审核、中国原文及 50 题完整真实评估未完成。

下一工程项为跨块全局预算与硬停协调；本验收不发布付费批次。
