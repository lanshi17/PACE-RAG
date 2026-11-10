# PACE-EVAL-05-PREFLIGHT-R4 交付

状态：**R4 当前源码绑定与相关测试完成，等待独立验收。**

本轮新增不可变 R4 输入/发布材料，R3 保持不变。R4 保留 2034 个冻结输入、54 个运行文件、R3 的四项拒绝契约及 150/600/70 规模要求；四个发生源码漂移的文件已重新绑定当前 SHA256，并在 `supersedes.r3_original_sha256` 中保留 R3 原哈希。

`eval05_preflight.py` 的默认 INPUTS 已绑定 R4。针对性测试 **23 passed / 0 failed**，包含 R3/R4 区分、四个源码哈希、只读 freeze_check 与原有拒绝契约。只读检查为 2034/2034 frozen、54/54 runtime、127/127 probes、SQLite quick_check=ok。

本轮没有模型、嵌入、生产或付费请求；尚未宣称生产就绪，也未改写 R3 产物。机器记录：[manifest.json](../../benchmark/results/pace_research/eval/pace-eval05-preflight-r4-20261107-v1/manifest.json)。
