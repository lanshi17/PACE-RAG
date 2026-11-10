# PACE-EVAL-05-PREFLIGHT-R3 独立验收：前置审计通过，生产能力仍阻塞

R3 已收口四项拒绝契约。独立运行相关测试 **20 passed / 0 failed / exit 0**；独立守卫下原库父子进程均只用 SQLite URI `mode=ro`，**2034** 冻结输入、54 运行文件与数据库哈希/旁文件不变。30 产物 manifest 自校验通过。

150 个离线上下文与 600 个 canonical 哈希、完整消息 token/金额绑定均与独立只读重建一致；历史 EVAL04/LIVE02 共70笔逐笔重建匹配，69笔 usage 差为 actual−reserved=−6，1笔 usage未知；安全历史样本0，16-token仍是估算。

四项反例均通过：最终绑定后注入 input=0 或 gate 不兼容，入口均返回1且不创建输出目录；计划顶层 cap、unit step、完整一致改题、selection_config_version、严格整数与 binding 状态均被拒绝；未知 handle/重复结算均硬停并锁止当前及后续块，异常金额保持可复算。

R3 仅通过离线前置审计，不等于生产就绪。生产只读路径、跨块全局协调、真实本地15请求仍 blocked；没有生产 batch_id，20 USD候选未授权，未发送 PACE/嵌入请求、未重开旧批次、未提交推送。50题真实评估、专家/中国原文、16-token标定及B/c/S冻结仍未完成。
