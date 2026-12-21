# Coverage-gap protected-union 答案级 preflight

本 preflight 固定下一轮答案级评测的输入，不发起模型或 judge 请求。

- 题目：12 道 PRE holdout
- 路由：coverage-gap-only
- union candidate limit：12
- PACE selector：`k=16`，token budget `8192`，guideline role，真实 `select_joint`
- prompt：`pace-v33-evidence-obligation-minimality`
- coverage-gap 路由：7/12
- 每题保存 selected anchor/source、bucket、applicability、roles、文本哈希、selector budget/trace、system/user/messages 哈希

机器工件：[pace-frontier-answer-preflight-v2.json](pace-frontier-answer-preflight-v2.json)。

当前仓库未发现覆盖这些 PRE 题的可复用完整生成答案，因此本工件只证明评测输入已经冻结，不能证明答案质量或安全收益。正式运行时必须顺序复用这些 messages，随后调用 PACE verify，最后用独立 judge 评分；任何 message/context hash 不匹配都应 fail-closed。
