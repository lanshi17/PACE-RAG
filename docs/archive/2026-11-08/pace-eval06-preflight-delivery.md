# PACE-EVAL-06-PREFLIGHT-01 本地矩阵报告

独立进程运行，零外部请求。

- 硬停矩阵：102 passed in 38.02s
- 补充三臂 CLI/runtime、core02 E2E、release-lock：31 passed in 9.10s
- 组合运行不作为通过证据：runtime_ro01 全局 guard 会污染后续 core02 测试，已单独进程隔离。

门禁修订后，`pace_eval.run_gated` 在凭据解析前完成结构校验和变量名存在性检查；完整生产候选未调用 `_resolve_api_key`，随后才执行路由授权。相关 `test_pace_eval_01c.py` 与 `test_pace_real_prep.py`：22 passed。

模型、嵌入、生产路由请求：0。
