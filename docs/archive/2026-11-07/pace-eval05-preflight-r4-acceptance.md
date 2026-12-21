# PACE-EVAL-05-PREFLIGHT-R4 独立验收

判定：**离线前置通过；生产能力仍阻塞。**

- 相关测试：23 passed / 0 failed（另含 eval 入口回归 48 passed）
- R4 frozen 输入：2034/2034
- 运行文件：54/54
- 保留探针：127/127
- SQLite：`quick_check=ok`，只读 URI
- R3 inputs SHA256 保持不变；R4 仅重新绑定四个当前源码哈希。R4 当前 `rebind_revision=1`，包含本轮真实模式 GateError 契约修复后的 `pace_eval.py` 哈希
- manifest 文件哈希自校验通过
- PACE 模型、嵌入、生产和付费请求：0

本验收关闭 R4 的离线输入绑定与拒绝契约回归，不代表生产就绪、真实 50 题评估完成、16-token 已标定或 B/c/S 已冻结。
