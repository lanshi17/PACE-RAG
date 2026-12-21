# 当前真实资源分面回放（fail-fast 输入绑定）

本次重放在任何向量/BM25 索引构建前验证 facet cache 的 cases SHA，并核对 50 道题所需分面均存在；旧 cache 若与 cases 或规划分面不匹配会 fail-fast。使用的 v33-r2 cache 与 cases 文件 SHA 一致，所需分面完整。

在真实 evidence store、BM25、向量投影、OverlapBridge 和当前 service/search 上完成 50/50 题本地离线回放，外部请求为 0。均值：来源召回 0.95、词面 claim overlap 0.8851、选中锚点数 6.7、每题 query recall 阶段数 2.44。指标是检索代理，不包含答案生成、ReMe、Judge 或专家审阅。

完整输入及当前 replay runner 哈希见 [JSON 报告](pace-service-facet-replay-current-v3.json)。
