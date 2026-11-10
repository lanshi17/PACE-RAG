# PACE-DIAG-02B-R4-R1 验收

R4-R1 是独立修订，重新绑定当前入口源码哈希，并修复裸 `run_gated` 在凭据解析前完成规格/路由门禁。R4/R3/R2 历史输入与产物不修改。

- 输入冻结：1459/1459；runtime 54/54；SQLite `quick_check=ok`，只读且无 sidecar。
- 离线重建：10 题、30 单元、285 候选、120 个臂判断；锚点与四类哈希一致。
- 残差：`max_final_residual=0`，`max_diag01_component_residual=0`。
- 时间线、候选协议、阅读记录校验全部通过。
- 外部请求、账本创建、生产授权均为 0/false。

验证命令：`.venv/bin/pytest -q -o addopts='' tests/test_pace_diag_02b.py`（15 passed）。补充门禁测试验证裸真实/非 loopback 调用在凭据解析前拒绝且不创建目录。

本修订不生成专家审核结论，也不将离线证据解释为真实效果。
