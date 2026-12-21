# 当前真实资源分面服务回放

使用与 50 题 cases SHA 对齐的本地 facet cache `20261128-v33-planned-facets-r2.json`，在真实 evidence store、BM25、向量投影和由证据库构建的 bridge 上运行当前 service/search。所有 50 题搜索在读取 gold 前冻结；无外部请求。

结果：来源召回均值 **0.95**，词面 claim overlap 均值 **0.8851**，平均选中锚点数 **6.7**，每题平均 2.44 个 query recall 阶段。该结果是检索代理，未执行 ReMe、答案生成、Judge 或专家安全审阅。

首次尝试使用旧 v32 cache 时，`PU-L1-001` 缺少当前 planner 规划分面而被 fail-closed；v33-r2 cache 的 `cases_sha256` 与 cases 文件一致，并覆盖全部规划分面。两次输入差异已保留在 `pace-service-facet-replay-current-input-block-v1.json`。

完整输入和代码哈希见 [JSON 报告](pace-service-facet-replay-current-v2.json)。
