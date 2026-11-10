# PACE-DIAG-02B-R4 验收

日期：2026-11-08。R4 是 DIAG-02B 的独立修订，只重新绑定当前实现哈希，保留 R2/R3 冻结输入、阅读记录与历史产物；不生成专家审核判断，不发送模型/嵌入/路由请求。

## 结果

- 输入冻结核查：1459/1459，runtime 54/54；四个当前实现文件已按 R4 输入快照绑定。
- SQLite 只读核查：`quick_check=ok`，数据库字节哈希未变，无 sidecar。
- 结构重建：10 题、30 单元、285 候选；所有锚点及四类评分哈希一致。
- 分数重建：`max_final_residual=0`，`max_diag01_component_residual=0`。
- 命题阅读记录：10 题、40 项 must-have、120 个臂判断，引用与哈希校验通过。
- 时间线与下一次开发候选协议：通过；生产授权为 false，账本创建为 false。
- 外部请求：0；网络阻断记录：0。

## 测试

`.venv/bin/pytest -q -o addopts='' tests/test_pace_diag_02b.py`：15 passed。

产物目录：`benchmark/results/pace_research/diagnostics/pace-diag02br4-20261108-v1/`。

R4 解决的是冻结输入与当前实现漂移导致的入口拒绝；不改变历史 R2/R3 产物，也不把离线结构验证解释为真实效果或专家结论。
