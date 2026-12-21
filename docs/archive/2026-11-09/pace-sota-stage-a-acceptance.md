# PACE-SOTA-A-01 阶段 A 汇总验收

## 已通过

- real50 离线 preflight：50 题、P/A11/S_mmr、309 请求、当前代码/材料/协议指纹一致；模型为 `gpt-6-luna:stable + Responses`；外部请求 0。
- 命题内容复核：40 条 must-have × 3 臂 = 120 槽位，均有答案与证据 hash/span 结构；R4 原包未修改。
- DATA-03：26 个来源中 21 个版本有正文首页/DOI/span/hash 支持；关系 basis 可追溯；缺源保持 unknown。
- 16-token 受控核对：69 条有 usage，1 条 unknown；观测差值均为 -6；继续保守保留 16，未宣称正式标定。
- B/c/S 条件提案：B=8192、c=2、S=A11；已绑定离线扫描、预算和候选协议。

## 尚未通过或待补

- 命题复核 sidecar 的 attestation 为 `provisional_untrusted_content_review`，没有外部专家信任根，不能作为正式专家结论。
- 中国筛查临床原文仍缺失，相关版本/冲突判断保持 unknown。
- 真实 50 题请求尚未执行；provider、route、credential_env 和官方价格未登记，生产门禁保持阻断。
- 16-token 正式标定仍需覆盖生成、答案 Judge 和安全 Judge 的代表消息并采集真实 usage。
- B/c/S 仍为条件冻结提案，必须等待真实 50 题配对结果。

## 结论

阶段 A 的离线准备和证据结构部分通过；可信真实基线尚未完成，不得声称 PACE 超越 SOTA，也不得发布生产批次。
