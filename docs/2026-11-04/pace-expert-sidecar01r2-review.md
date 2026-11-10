# PACE-EXPERT-SIDECAR-01-R2 独立验收：时间边界未通过

128 个独立输入场景（逐字段类型 fuzz 使用真实固定包验证后的缓存，仅覆盖解析，不代替包认证）均保持 accepted=0、complete=false，received=accepted+rejected，records 长度守恒。完整120条伪审核仍全部拒绝；调用方 roster API 关闭。Ed25519 原语正确接受临时测试签名、拒绝错误公钥、私钥字节及逐字段篡改；没有真实信任根，不能导入专家审核。mtime 改变不再影响报告。103 冻结项和 R4 manifest 未变。

R2 未通过两处时钟反例（纯时间/record 检查，不创建 accepted 专家产物）：

1. 固定 now=2026-11-04T11:00:00Z 时，11:00:00.5Z 被 _parse_time 接受，任务要求不得晚于验证时刻。
2. 同一 reviewer 顺序 10:30→10:20→10:25：10:20 被标倒退却覆盖 last_time，因此 10:25 不再标倒退。高水位应保留10:30。

此外 R4 缺 created_at 时跳过了 reviewed_at 规范 UTC/未来校验，只返回 package_time_unavailable；包时间缺失应阻断下界核验，不能掩盖独立的字段格式/未来校验。固定 R4 无时间与无信任根仍须保持 fail closed。

独立回归：13 passed in 26.85s，exit=0（expert_sidecar + review_packet）。第一次组合测试受 /tmp 满盘中断，tests.txt 留存，不计作代码验收失败；重跑将输出和pytest临时目录移至/data，成功。保留共享guard和历史探针。R2只算部分完成，发布限定R3；真实专家120槽继续pending，production_ready=false。
