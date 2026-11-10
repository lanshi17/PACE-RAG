# PACE-COORD-01-R1 独立验收：仍退回

R1未完成原任务。9项现有测试独立复跑通过；2584原输入、763新增冻结文件、52运行源码及交付manifest均无漂移。新15/309请求与150completed、600哈希、309请求body记录可保留为本地接线证据，不能证明完整契约。

独立证据：`benchmark/results/pace_research/runtime/pace-coord01-r1-review-20261102-v1/`。最终manifest SHA256 `5e47f56f631951ab9bb0ca06bdd15a27c6b2612a3a8b95afbae796f34618bdf7`。

**已改善**：顺序/块/batch/kind检查、线程锁、unknown停机、settle NaN停机、耐久bind事件、真实fsync失败、无resume。不得把其余未关闭项也写成修复。

**最终代码独立反例**：同run_id换out和registry仍成功；reserve NaN后open且下一预留成功；bind接受seq=-1和错batch，messages_sha256=null；删完整尾事件/清空全部journal均inspect成功；传错manifest也inspect成功。空计划未执行即可无异常正常封存。inspect只算hash链，未读manifest/registry/closed，更未回放状态与cap。

**公共调用反例**：最终代码实际stub2请求后注入评分失败，本地hard_stop=true、单元exception，但全局status=open、下一请求预留成功。代码哈希与最终源码一致，guard/strace和完整新运行留存。

**审计失真**：正式309条global settle的response_model和endpoint全部null，request_id实际写的是本地请求键；上界成本标签取自Settlement.detail，但该detail未含这些字段，因此无法保真。13故障场景仍全部只有B1，不能验证后续块。缺独立公共coordinator、全局/坏后块门禁反例、真正先决测试绑定、partial/report失败和完整exit检查；原交付关于这些项目“均已关闭”的说法不予采纳。

下一步拆分：先PACE-COORD-LEDGER-02只修账本/只读重放并独立验收；通过后再发布公共编排与集成任务，不在基础反例仍失败时反复运行309。父任务义务均保留。全部历史/失败/封存保持不变，零生产付费请求。
