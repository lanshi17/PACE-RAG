# PACE-COORD-FINAL-01 最终本地闭环任务草案

状态：未发布。须R3 focused独立验收通过后，补充准确代码/输入/报告哈希及release才能由DSH执行。这里只准备可评审范围，不授予生产批次或付费权限。

目标：把已通过的公共门禁、立即停机、费用分类、真实响应来源、只读库接线固定到同一当前版本；以新的本地50题运行完成工程范围验收。

实现权限：原库、26文本、冻结协议、元数据、选择/评分/Judge/计价和已通过运行逻辑保持不变。仅允许coord01_local.py的报告/验证/故障场景改进及专用测试；若其他运行源码确有阻塞，先交反例，不借最终闭环扩大修改范围。DSH实施，Codex独立验收。

发布后的执行顺序：

1. 在固定当前代码下跑原22账本测试、有效集成反例及涉及run_gated/settlement/Judge/只读store的必要回归。使用独立guard禁止原证据树写与非loopback网络；报告退出码、测试数、strace及当前完整代码清单，不把隔离fixture的失败误报为产品成功。
2. 两块small：PU-L1-001与PU-L4-001，实际15 HTTP/6完成、双账本逐笔一致、合法负面安全仍质量0且completed。
3. 每类异常至少两个合法块，真实触发目标hook并计数：生成429/未知发送、答案与安全Judge解析/usage、local/global reserve/settle IO、超预留、评分、partial、report写入。当前块停机后直接reserve拒绝；B2在报告中not_started，目录/ledger/HTTP均无。保留pending/unknown、答案/usage/标识与三态，不只检查最终status。故障场景的退出结果必须由断言决定。
4. 所有小检查先通过，再新ID/新目录执行完整五块60/60/60/60/69，50题150单元309真实loopback HTTP，global/local各309 reserve/settle、完整封存、600生成canonical摘要与既有只读基线一致、统一配对50/0排除。
5. 309消息逐笔报告覆盖150生成+150答案Judge+9安全Judge。Judge根据题目、gold、已生成答案、当前包完整上下文/flags重建canonical，直接核对body system/user；再关联global handle/local seq/两账本/remote id/models/endpoint/usage/exact-upper，任一不符即非零退出。不能仅从capture复制canonical标签自证。
6. 记录spec/metadata/cache/policy/protocol/material/完整代码清单、先决测试报告/guard/driver/manifest哈希。正常封存只在全部检查通过时判成功；保留失败目录，不重开或补跑旧批次。

最终工程验收后再整理两个待授权材料包：固定50题真实开发评估候选规格（新身份待批准，不建生产账本、不执行，US$20仅候选）及缺源/专家审核清单。真实效果、专家签核、缺失中国临床原文、16-token标定与B/c/S冻结均继续单列，不能由stub结果代替。
