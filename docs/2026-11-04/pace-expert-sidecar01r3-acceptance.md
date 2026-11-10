# PACE-EXPERT-SIDECAR-01-R3 独立验收：工程修订通过

DSH attempt45 已退出（exit=0），Codex 在其退出后独立验收当前代码。R2未通过的时间边界和高水位缺口已关闭；R1/R2/R3工程修订累计通过，但当前没有真实信任根或专家审核可导入路径。

独立反例重放128个输入场景，全部满足 accepted=0、complete=false、received=accepted+rejected、records长度守恒。逐字段类型fuzz使用真实R4验证后缓存，只证明解析/计数；完整120条伪记录、实际空/重复/非法结构入口另走真实包校验。调用方不能传入roster。

固定UTC时钟验证：等于now/包创建边界通过时间原语；未来1微秒、0.5秒、2秒及早于包创建均拒绝。10:30→10:20→10:25后两项均标倒退，基准保持10:30；相等及不同reviewer独立处理。缺created_at时，list/None/缺Z/offset/非法日历/未来分别报invalid_reviewed_at，同时package_time_unavailable，mtime改变不影响报告。

Ed25519原语可验证临时测试签名，拒绝错公钥、私钥原始字节、签后任一关键字段篡改；原语没有接入生产接受路径，未创建accepted专家材料。R4无created_at、无真实roster/公钥，真实入口fail closed：120 pending、accepted=0、complete=false。

回归：14 passed in 28.31s（expert_sidecar与review_packet），exit=0；执行者自身为10 passed。独立核对128项冻结与41项核心输入均未变；执行者manifest的9份文件及代码哈希一致，R4 manifest仍为3a047e886a8ad72e2b61efd9ec780aa2428b862afdadc22676da962187f343d4。执行者及独立两进程guard为只读SQLite，strace网络系统调用0，原库写入0；共享guard和旧探针未清理。

结论仅为本限定工程任务通过。真实专家审核/可信身份公钥接入/可信固定包时间、真实50题开发评估、临床与中国原文、16-token标定、M8答复、B/c/S冻结和PACE优越性仍未完成。US$20候选额度不构成授权；production_ready=false，不发布付费批次、不重跑历史批次。
