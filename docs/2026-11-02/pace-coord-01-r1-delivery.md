# PACE-COORD-01-R1 交付说明

状态：**已修复独立评审 13 类反例并重新生成单次正式本地证据，等待 Codex 独立验收。** 不宣称评审通过或真实模型效果。零生产模型/嵌入/探针/批次，US$20 未授权，无 commit/push。跨块工程范围本地 pass，整体 `production_ready=false`。

## 1. 身份、注册与只读回放

- `CoordRun` 由固定 `registry_dir` 登记 `<run_id>.json`（O_EXCL + fsync），绑定唯一规范 `run_dir` 与 manifest hash；同 run_id 换目录/改 caps/新 process 一律 `IdentityError`。
- 构造前严格校验 manifest：金额有限正 Decimal、次数严格正 int（拒绝 bool/float/字符串）、块/批次/题/请求键唯一、顺序/arms/repeats/块配额与全局一致；负 cap 在执行目录创建前拒绝。
- 无 resume 构造；`inspect()` 只读重放，校验 seq/prev/hash 链、尾行换行，拒绝篡改/尾截断，不创建或续跑。历史 pending/无 closed 也不能恢复发送。

## 2. 原子顺序与硬停

- 线程 `RLock` + 进程 `flock`；reserve 检查 + 落盘 + 状态同临界区。跳 index、错块/batch/kind/qid/arm/repeat、前请求未结算、前块未封存、重复请求均拒绝并全局 halt。
- NaN/inf/负值/未知 handle/重复结算/预算拒绝/未知 usage/持久化失败均在公共操作自身 halt；下一 reserve 拒绝。两线程 cap=1 同时 0.6 仅一笔成功。
- `bind_local` 作为耐久事件保存 local_seq/path/batch/messages；settle 保存 actual/usage/sent/request/response_model/endpoint/http/error/exact/upper 标签；known 上界独立汇总，pending/unknown 时 total=null。

## 3. 真实持久化

- 每事件写 JSONL + flush + fsync + seq/prev/hash 链；真实 fsync 失败先截断回滚并内存 fail-closed，下一操作/新进程不可续发；封存不可重开。
- 只读重放拒绝 reserve 超 cap、金额篡改、seq 断链、缺尾换行、丢尾事件等。

## 4. 公共编排

- `run_gated` 新增 `coordination.preflight(block, spec)`，必须在公共协调器注册块后调用；直接传未注册协调对象在创建运行目录前拒绝。
- 全局 reserve→本地 reserve→HTTP→本地结算→全局结算；本地/全局任一失败保守 pending/unknown 并停机；块完成检查+封存后才下一块。

## 5. 本地证据

- 小闭环 15 HTTP/15 双预留/15 双结算/6 completed，两块+全局封存。
- 正式完整 50 题五块：**309 HTTP / 309 双预留 / 309 双结算 / 150 completed**，块 60/60/60/60/69，五块+全局封存；149? 不，600/600 canonical 匹配；统一 Holm paired-analysis 50 对、0 排除，标 stub。
- 每块 `http-capture.json` 保存 **309 条实际 body**（假 key，无 Authorization）及 system/user/reserve/body 哈希；`full/messages-check.json` 逐条比对 309/309 与全局 reserve 摘要一致。
- 13 类故障小账本：生成 429、答案/安全非法、答案/安全 usage 缺失、未知 usage、超预留、全局/块 cap、真实 fsync 预留/结算失败、local reserve 失败、评分失败；均首异常停当前/后续，后块零 HTTP/无本地 ledger，金额可复算；另有 journal 篡改/截断、同身份换目录、线程并发测试。

## 6. 冻结与门禁

- 2584 父输入 + 763 修订冻结文件、52 未改运行源码、原库 `d80135bc…`/26 原文/stat/旁文件全部一致；旧 v1/v1b/v1c/v1/v1d、说明、评审证据保留。
- 原库树写 open/mkdir/remove/rename 拒绝、仅 loopback、禁止未保护子进程；`driver.strace` 原库全 O_RDONLY、无非 loopback INET。
- 门禁所有块先验证后执行目录；坏后块/旧指纹/漂移/metadata/report/新依赖/caps/重复键/未绑定路由零目录/ledger/HTTP（前序及本轮测试）。
- 相关测试 **9 passed / exit 0**。

## 7. 产物

`benchmark/results/pace_research/runtime/pace-coord01-r1-20261102-v1d/`：prerequisite、report、registry、small/、full/、failure-*/、logs/、manifest。

说明：`docs/2026-11-02/pace-coord-01-r1-delivery.md`。失败尝试 v1/v1b/v1c 保留未删。

工程：生产只读/本地 15/完整 309 stub/跨块协调本地 pass；整体 production_ready=false。50 题真实评估、中国原文、专家、16-token、B/c/S 未完成；用户 PDF 已核实为指南方法学，不用于伪称中国筛查原文。
