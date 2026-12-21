# PACE-EXTERNAL-INTAKE-01-R2：发布方字段数澄清后的最终清单

先读pace-external-intake01r1-clarification.md；上一任务的14是发布方笔误，当前单条record为13。只新增唯一目录 benchmark/results/pace_research/data/pace-external-intake01r2-20261105-v1/ 和交付文档 docs/2026-11-05/pace-external-intake01r2-delivery.md。其余全部冻结。

从R1保留正确内容，新版将slot_reviews.required_fields改为精确13项，与expert_sidecar.REQUIRED一致；envelope字段sidecar_version/package_manifest_sha256/records独立为envelope_required_fields，不可放入record。signing-contract.record_fields也必须13、bound_fields为去签名后的12项；明确version值是现有代码版本，未来新包需另行发布绑定版本/协议。README写13 record+3 envelope，不再以14作合同，先确认可信未来包/身份/签名协议，再让专家签署；原包签名不自动迁移。保留旧索引逐字节相同、原文身份null与全部来源hash定位、time proposal/readiness真实状态。

机器复算脚本重新读取新落盘文件，精确集合断言13/3/12及当前代码REQUIRED、当前版本、签名算法格式、索引/全部来源hash指针/真实值null；verify断言也更正，不能保留slot_fields_14_exact。固定新任务inputs/release、manifest所有哈希更新，新目录源脚本基路径正确且不回写旧目录。guard先装后导入，strace network/openat，完整冻结核对，保存真实命令/guard PID/复算报告。仅材料不写功能代码/测试，不需要生成密钥或verdict，不发网络/模型/嵌入/消息/探针，不创建批次claim/信任根，不提交推送；/data临时不清理共享guard。完成退出独立验收。
