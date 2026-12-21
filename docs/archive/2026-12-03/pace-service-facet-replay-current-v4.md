# 当前真实资源分面回放（默认输入 fail-fast）

当前默认 facet cache 为 `20261128-v33-planned-facets-r2.json`，并绑定 cases SHA。回放器在加载 BM25、向量和 bridge 前校验 cases SHA，并预检所有题的规划分面；不匹配输入会 fail-fast，不进入检索或指标计算。

本次使用默认入口完成 50/50 题真实 service/search 回放：来源召回均值 0.95，词面 claim overlap 均值 0.8851，平均选中锚点数 6.7，每题平均 2.44 个 query recall 阶段，外部请求 0。缓存、题集、证据库、向量投影和所有参与源码哈希均记录在 [JSON 报告](pace-service-facet-replay-current-v4.json)。

这是开发集检索代理结果，不含 ReMe 上下文处理、答案生成、Judge 或专家安全审阅，不能用于 SOTA 或生产质量结论。
