# PACE-MANUAL-WEB-01-R1 交付说明

状态：**显式临时 LAN 绑定与 Host 校验已实现，等待 Codex 独立验收。** 默认 loopback 不变；LAN 仅按用户授权临时使用。

## 1. 绑定模式

- 默认 `127.0.0.1`，仅 loopback。
- 显式 `--host 0.0.0.0` 或 `::` 才允许 LAN 绑定；其它非 loopback host 拒绝。
- LAN 启动日志打印 `lan_temporary=true`、绑定地址和 URL；页面显示“局域网临时模式，勿输入敏感信息”。
- 未开放 CORS/外链，未执行外部请求。

## 2. Host 校验

- loopback 模式仍只接受 loopback Host。
- LAN 模式允许本机局域网 IPv4/IPv6（private/loopback/link-local）、localhost、本机 hostname/.local 及标准端口；明显外部域名、非法字符、过长/空控制字符拒绝为结构化 400。
- 保存/API 合同不变；不再有 HTTP output/packet 参数。

## 3. 保留/测试/守卫

- 原 Web 交互、完整文本、y/n/s/q、恢复、筛选、错误 JSON、保存失败硬停、并发同槽不重复保持。
- 新测试 **8 passed / exit 0**：LAN 显式绑定、LAN Host GET/POST、外部/恶意 Host 400、loopback 拒绝 LAN Host、其它 host 参数拒绝、坏 output/symlink。
- 实际 guard 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`tests.strace` network/openat；仅本地监听。
- `freeze-audit.json`：422 输入中 420 个不可变项 0 漂移；2 个授权修改文件为 web code/test 并单列。
- R4/CLI/数据/历史未改；交付无真实判断。

## 4. 产物

`benchmark/results/pace_research/diagnostics/pace-manual-web01r1-20261105-v1/`：tests、junit、guard、strace、freeze-audit、manifest。

## 5. 边界

临时 LAN 不是生产部署；不使用模型/嵌入/外网/消息/生产批次，无 accepted sidecar/claim；无 commit/push。
