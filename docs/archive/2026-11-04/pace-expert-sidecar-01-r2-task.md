# PACE-EXPERT-SIDECAR-01-R2：签名验证与结构化计数

DSH单任务实现，Codex独立验收。先读 `pace-expert-sidecar01r1-review.md` 与归档攻击。R1有效封堵自建roster，保持R4全pending；这些有效行为不得回退。

范围只限 `benchmark/pace_research/expert_sidecar.py`、`tests/test_expert_sidecar.py`、新增纯sidecar辅助；旧R4/R1数据与所有运行链冻结。当前没有固定真实roster/公钥信任根：`accepted` 必须在所有公开入口恒为0，complete恒false，不能因测试roster/测试密钥改变生产路径；没有密钥不可声称验证了专家签名。测试密码学API使用临时私钥在pytest tmp_path中生成签名，仅验证算法函数正确拒绝坏签名/消息篡改，不连入sidecar接受路径。

1. 如果实现密码签名原语，只用已装 `cryptography` 的 Ed25519 标准实现；固定canonical bytes，签名精确绑定完整record（去签名字段后）、package manifest hash、slot、answer/evidence hash、verdict、basis、reviewer/time。提供私钥验签负例、其他公钥签名拒绝、签后改字段拒绝。由于真实trusted public-key/roster锚不存在，普通 `validate_sidecar` 永远 `reviewer_unavailable`，accepted=0。删除“非空就够”的虚假attestation语义。
2. 逐记录处理完全防御任意JSON类型：list/dict/bool/NaN/None等非法slot_id/verdict/reviewer/hash不抛异常。任一记录进入received后必须恰计入accepted或rejected/duplicate；不允许`received=1,rejected=0`。`roster_unavailable`对每条合法结构但无信任根记录计数；malformed记录分类保持明确、pending与missing/accepted/duplicate定义一致。整个report序列化JSON安全，不含set/异常对象。
3. 锚定包时间只用R4 manifest中固定、hash绑定的created_at字段或其它可信固定元数据；不得用可改文件mtime。评审时间规范UTC且不得早于固定包创建时间、晚于验证时刻、同一reviewer倒退。R4 manifest确实没有created_at时，报告`package_time_unavailable`并fail closed，不得自行猜基准。本项目无roster所以accepted仍0。
4. 固定schema/version和包hash，未知版本/字段/test_only/bool索引继续拒绝；CLI结构化fail且非零。重复/额外槽、攻击者自建roster的旧反例都继续拒绝。
5. 测试上一轮全部独立反例，并加入record为数字/string/list、slot_id/verdict/reviewer/hash分别为list、NaN JSON拒绝/稳定返回、计数守恒、签名valid/wrong key/tamper、时钟边界、mtime前后输出稳定。全从固定R4完整包复制或tmp fixture，不改R4。
6. 实际只读+网络guard先安装后导入/测试，strace network/openat，当前41项冻结核对、当前代码/测试指纹、测试报告、完整机器反例/计数恒等式写新唯一目录 `pace-expert-sidecar01r2-20261104-v1/`。零模型/嵌入/网络/专家判词/包写回。

本任务只关闭门禁工程错误；由于无真实密钥/roster，真实审核依旧不可导入。完成后退出待独立验收。
