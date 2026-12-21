# PACE-COORD-INTEGRATION-01-R2 独立验收：部分关闭，限定 R3

交付v1b manifest `75319b7fcd27370b18d61afaa8b17e348cf6d56b62bb6071a3a2eab587b84987`。独立证据：`benchmark/results/pace_research/runtime/pace-coord-integration01-r2-review-20261103-v1/`。259项交付文件、4628项冻结输入核对均无漂移，原库哈希不变。

通过且不重开：

- 前轮repeat0、顶层题号/metadata hash/protocol hash反例均在协调目录创建前拒绝。
- 独立真实stub：scoring 2 HTTP、partial 1、report 6后均halted，下一reserve拒绝；错误块/索引/路径、halted context无新块目录/ledger/HTTP。
- 三位置BudgetLedger.response实际写异常：生成1、答案Judge2、安全Judge3 HTTP后均halted，保留对应pending，B2无ledger。
- 混合费用6 HTTP/3单元：local/global均3 exact+3 upper。
- 独立逐笔重建309消息：150生成、150答案Judge、9安全Judge，body/system/user/canonical与双账本、local seq、模型/远端id/endpoint/usage/费用分类均一致，0 mismatch（independent-messages.json）。这关闭了本版Judge消息重建证据，不只依赖交付的150条generation canonical。

仍未关闭：

1. 顶层pool_cache.sha256置零、metadata.dir改为不存在目录，仍构造context并创建coord目录。相关块spec/acceptance仍合法，证明顶层绑定未校验。
2. 使用一致的manifest/spec/request_order、题号PU-L1-999（格式合法但不存在），仍创建协调账本。应在claim/目录/HTTP前核对冻结协议题集、数据集与检索快照的题号存在性。
3. 5项集成测试可独立重复通过，但三个新异常测试的spec使用127.0.0.1:1，实际启动stub的端口未进入spec。独立两次观测6个stub均0 HTTP；这些测试因连接失败先halt，未触达score_fn/persist_hook/report_writer。实现本身已由上述独立真实stub验证，回归测试仍须修正。旧三个空spec/no block_id测试也需避免无关前置异常掩盖。
4. 真实stub断连1请求：本地remote request_id=null，global settle.request_id却为PU-L4-001|P|0|generate。原因是冻结coord_ledger.settle使用request_id or rec.request_id，将本地request key补进远端id。发送三态/未知金额本身正确，但来源语义未关闭。需另行明确解除这一处冻结，不能在集成层伪造远端id绕过。

脚本纠正：probes.py中的unknown-question变体还含顺序不一致，不能计为未知题反例；preflight.py用题号、顺序、spec一致的夹具重新证明该缺口。两份均保留。

本轮不关闭整体工程/生产。下一R3仅修上述四项，先小测试/15请求，不跑full309；独立验收通过后再发布最终完整本地闭环。历史验收与失败不改写，真实付费批次仍未授权。
