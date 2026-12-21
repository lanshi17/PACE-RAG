# PACE-EVAL-05-PREFLIGHT-R4：当前源码绑定快照

本轮仅新增不可变 R4 输入绑定，supersedes R3；不修改 R3 材料或四个现行源码文件，不发送模型、嵌入或生产请求。R4 只用于离线 preflight 复核，保留 R3 的四项拒绝契约、2034 冻结输入、150 上下文、600 canonical 哈希和 70 条历史重建要求。

R4 重新绑定当前源码的四个 SHA256，R3 原哈希和 R3 inputs/release 文件哈希完整保留在 `supersedes` 字段。正式验收前仍需将运行入口绑定到 R4 并复跑相关测试；不能用 R4 快照改写 R3 通过结论。
