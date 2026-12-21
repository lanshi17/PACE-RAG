# PACE-MANUAL-WEB-01-R1：显式临时局域网绑定 8766

用户授权暂时把本地 Web UI 暴露到局域网端口8766。DSH只做绑定模式修订，Codex独立验收。原loopback默认行为必须保持；用户显式 `--host 0.0.0.0 --port 8766` 时才允许绑定所有本机接口。

只改 `benchmark/pace_research/manual_judgment_web.py`、`tests/test_manual_judgment_web.py`，新增 `docs/2026-11-05/pace-manual-web01r1-usage.md`、`pace-manual-web01r1-delivery.md` 和唯一交付 `benchmark/results/pace_research/diagnostics/pace-manual-web01r1-20261105-v1/`。旧Web交付、CLI、R4、数据库、历史、账本、批准均冻结。

要求：
1. `serve/main` 接受明确 host `0.0.0.0`（以及可选 `::`）作为 LAN 模式；其它非loopback host拒绝。默认127.0.0.1不变。
2. Handler根据绑定模式校验Host：loopback模式仍仅接受loopback Host；LAN模式接受本机局域网Host/IP和标准Host端口，不接受明显外部/不匹配 scheme? 不要依赖DNS或外网；至少允许 Host 为空、127.0.0.1、192.168.2.157及客户端实际 Host，拒绝非法控制字符/过长Host。不要开放CORS或外链。
3. 页面明确显示“局域网临时模式，勿输入敏感信息”；API和文件保存契约不变，输出继续仅tmp/未冻结路径。不要记录或暴露机器私密路径/环境变量。启动日志打印绑定地址和临时模式。
4. 增加测试：默认loopback拒绝非loopback Host；LAN显式serve绑定0.0.0.0/临时端口、Host为局域网地址可GET/POST、未知/恶意Host结构化400；host参数其它值拒绝；不允许HTTP传入output/packet；原有6+测试全通过。测试只tmp_path/test-only；真实运行不写判断。
5. 运行说明给出命令 `... --output tmp/my-manual-judgments.jsonl --host 0.0.0.0 --port 8766`、访问 `http://<本机局域网IP>:8766/`，停止Ctrl-C；明确临时暴露、只适合可信局域网，不代表生产部署。
6. guard先安装后测试，strace network/openat，冻结/代码/测试哈希/退出码/复现命令新目录；零模型/嵌入/外网/消息/生产批次，不提交推送。
