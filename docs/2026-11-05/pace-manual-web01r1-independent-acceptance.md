# PACE-MANUAL-WEB-01-R1 独立验收

状态：**通过（局域网临时模式）**。

独立复跑了 Web/CLI 相关测试，共 22 项通过。黑盒检查确认：`0.0.0.0:8766` 可访问，局域网页面显示临时模式警示，私有地址与回环 Host 放行，明显外部或非法 Host 返回 400；严格布尔判断、重复槽拒绝、状态 API 均符合契约。直接访问 `http://192.168.2.157:8766/` 返回 200。

R1 交付 manifest 中的三个代码哈希与当前文件一致，冻结审计的 420 个不可变项仍通过；本轮只读验收未生成判断记录、未访问模型/嵌入/生产路由，也未改动历史账本或 R4 包。机器可核对记录见 [acceptance.json](../../benchmark/results/pace_research/diagnostics/pace-manual-web01r1-independent-acceptance-20261105-v1/acceptance.json)。

按用户确认，本工具的“是/否”就是专家审核判断，不增加身份、资质、COI、公钥或签名流程。现有兼容 JSONL 的 `expert_signoff=false` 仅表示不生成密码学签核/accepted sidecar；它不改变二值判断本身的使用方式。

服务由用户显式授权临时绑定 `0.0.0.0:8766`，停止服务使用 Ctrl-C。
