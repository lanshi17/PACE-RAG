# PACE-SOTA-A-01 real50 preflight（2026-11-09）

- 候选：`benchmark/results/pace_research/runtime/pace-sota-a01-real50-20261109-v1`
- 模型：`gpt-6-luna:stable`（生成与 Judge 相同）
- 接口：Responses，`POST /v1/responses`
- 计划：50 题、P/A11/S_mmr、309 requests
- 外部请求：0；生产授权：false；执行：false
- 历史 gpt-5 候选未修改。

## 门禁

preview 通过当前源码代码指纹、材料指纹、协议哈希、50 题唯一性、请求计划和 Responses 契约校验。provider、route、credential_env、官方价格和成本上限均为未知，故保持 `None` 并 fail-closed；不得运行真实入口。

代码指纹漂移探针将 manifest 中 `run_gate.py` 指纹改为全零后，preview 失败；原候选仍保持当前源码指纹。
