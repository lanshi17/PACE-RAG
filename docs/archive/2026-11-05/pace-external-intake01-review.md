# PACE-EXTERNAL-INTAKE-01 独立验收：索引通过，接收字段需修订

120槽索引与固定R4顺序、10题/40命题/三臂各40、逐项完整答案及evidence摘要全部独立一致；264冻结输入和manifest文件哈希无漂移。没有专家审核、信任根、生产请求。

F1：slot_reviews只列6字段，与expert_sidecar.REQUIRED的14字段合同不同：漏包hash、question_id、must_have_index、arm、answer/evidence摘要、reviewer_id，并把reviewer_signature_or_attestation写成reviewer_signature。接收文档须精确列完整字段与当前签名canonical bytes，不让专家按不兼容格式提交；当前路径仍不可accepted，不能宣称只需填表就能导入。

F2：source-gaps把期刊《中华医学杂志》作为issuing_body。已核实身份记录仅证明journal，不证明发布机构。issuing_body应unknown/null，journal另列并指向原身份记录。

F3：缺源记录仅给部分路径未逐项绑定哈希，漏掉已有source-family-review.missing_sources中的ISPD 2015及mid-trimester旧版。保留其未知身份，不混淆2006/2013/2023心脏原文已齐与临床命题未审核的区别。

用户确认暂未具备真实外部输入，先整理接收清单。本轮修订只动新材料目录，不改代码或旧交付。详见audit.json。
