# PACE-MANUAL-WEB-01：本地浏览器人工判断交互

用户要求“用 web 展示交互”。DSH实现，Codex独立验收。把现有 `benchmark.pace_research.manual_judgment` 的固定R4只读流程做成单机本地Web UI；浏览器只展示并收集人工二值判断，不做专家签核/评分/生产请求。

## 范围与文件

只新增 `benchmark/pace_research/manual_judgment_web.py`（标准库HTTP server即可）、`tests/test_manual_judgment_web.py`、`docs/2026-11-05/pace-manual-web01-usage.md`、`pace-manual-web01-delivery.md` 和唯一目录 `benchmark/results/pace_research/diagnostics/pace-manual-web01-20261105-v1/`。不得改CLI、现有代码/测试、R4包/数据库/历史材料/账本/批准，不创建生产批次、claim、专家sidecar或真实判断交付，不提交推送。

## Web交互

提供可直接运行命令：`.venv/bin/python -m benchmark.pace_research.manual_judgment_web --output tmp/my-manual-judgments.jsonl --host 127.0.0.1 --port 8765`。仅监听loopback，启动前校验output路径、R4 manifest、现有JSONL；绑定本地HTTP server。

页面必须：
- 中文简洁标题，显示当前题目、must_have命题、当前臂完整答案、全部证据 quote/source/anchor/page/span；不静默截断。
- 单一问题：`该答案是否表达了这条命题，且得到所列原文支持？`；按钮 `是`、`否`、`跳过`、`保存退出`。键盘 y/是/1、n/否/0、s、q；非法不提交；无理由/评分/专家字段。
- 显示进度 `answered/120`、remaining、本次session skipped；已保存槽自动跳过。提供 question_id 与 arm 下拉筛选，改变筛选不删除结果；非法筛选返回结构化400，不创建/修改output。
- 保存成功后页面刷新下一槽；浏览器关闭/网络中断不丢已fsync判断。保存错误返回结构化非2xx并停止后续保存；q仅返回统计，不写判断。
- 页面或API错误不得返回traceback；JSON API错误有 `{ok:false,error:...}`。

## API合同

GET `/` 返回HTML；GET `/api/state?question_id=&arm=` 返回 `{ok:true, slot, progress, filters}` 或无槽状态；POST `/api/judgment` JSON `{slot_id, judgment:true|false}`，服务器重新绑定slot/hash且只接受严格bool；`skip`不写文件但可计session统计；POST `/api/skip` `{slot_id}`；POST `/api/quit`返回统计。所有POST拒绝NaN、list/bool-as-index、未知字段、重复槽、错误package/answer/evidence hash。保存记录必须与CLI schema一致：`schema_version`, `kind`, manifest/slot/question/index/arm/answer/evidence hashes, strict bool `judgment`, UTC `recorded_at`, `expert_signoff=false`。Web不接受expert_verdict、roster、签名或任意路径。

## 安全与验证

只读加载固定R4，复用CLI校验；不接受packet/output路径HTTP参数；拒绝symlink、目录、`..`、整个 `benchmark/data`、`benchmark/results`、`benchmark/qa`、`docs`。`Host`仅loopback可选；不执行shell/模型/网络外呼。HTTP server默认单线程或锁保证同一slot不重复；静态HTML内嵌，不依赖npm/外链。CORS不开放，返回基本安全Content-Type。

## 验收

测试真实R4 120槽加载、GET state渲染完整文本、yes/no逐笔持久、skip/quit、resume、过滤、错误JSON/NaN/未知字段/非bool/重复/hash漂移/非法路径、HTTP 400/404/405/500结构化、并发同槽不重复、保存失败硬停、关闭服务器无数据损坏。使用临时端口/pytest tmp_path，所有判断是test-only；交付无真实判断。实际guard先安装再测试，保存strace network/openat、freeze/hash/报告/复现命令。只允许loopback，网络系统调用仅本地监听，0外部网络；保留共享guard/旧探针。完成退出待Codex用Playwright独立复验。
