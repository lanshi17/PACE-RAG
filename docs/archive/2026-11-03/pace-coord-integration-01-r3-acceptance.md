# PACE-COORD-INTEGRATION-01-R3 focused独立验收：通过

仅关闭R3 focused范围，不宣称当前版本full309或整体生产完成。DSH交付manifest `e402895403dbbb47402050cb2266b17dc08591c7ac8aeb3320d7456eab98129b`；独立复核目录`benchmark/results/pace_research/runtime/pace-coord-integration01-r3-review-20261103-v1/`。

独立证据：28项账本/集成测试退出0；集成6项两次退出0，真实stub观察为2/1/6 HTTP各两组。未知题、错误块/索引/路径、halted context、manifest另指假pool文件均在新块/协调目录创建前拒绝。三位置真实local settle写异常分别1/2/3 HTTP后halted并保留pending；真实断连remote id=null、request_key不空。混合exact/upper及已知数额语义保持，正式小闭环15 HTTP/6完成、15双预留/双结算、正常封存。

35项交付文件与源码绑定无不符；5548项去重冻结输入无不符；原库SHA256仍d80135bc…，原22测试哈希仍e9561a87…。coord_ledger.py与R2源快照逐字差异仅获准的一行：取消request_id缺失时用本地request_key回填。新账本SHA256 `840f76ddd41803442ef82c6ec8b864811d54d01159d59c860cf0e2789fc8cd1e`。

中间假pool反例（修前接受）与最终拒绝结果均保留；执行者首次无效IO注入、两次TRANSPORT失败亦保留，不计为成功证据。DSH focused部分原始场景账本仍在tmp目录，独立复核已保存自己执行的完整场景账本；下一最终交付必须归档自身全部原始场景材料，不只提交计数JSON。

下一任务为当前代码下最终本地50题工程闭环。真实50题付费批次、临床原文/专家审核、16-token标定、B/c/S冻结及效果结论均未由本验收关闭。
