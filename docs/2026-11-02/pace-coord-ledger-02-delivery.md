# PACE-COORD-LEDGER-02 交付说明

状态：**仅账本/只读回放契约返修完成，等待 Codex 独立验收。** 本轮不运行公共编排、15/309 HTTP 或旧回归，不自评父任务通过。零生产请求/付费/探针/嵌入，无 commit/push。

## 1. 固定身份命名空间

- `REGISTRY_ROOT` 为源码绑定固定共享根；`registry_dir` 仅允许等于该根，否则 `IdentityError`。pytest 用 monkeypatch 常量隔离，公共入口不能自行换 namespace。
- claim 先于运行目录创建，`O_EXCL` + fsync + registry 父目录 fsync；绑定 run_id、深拷贝 manifest hash、规范 run_dir；名字白名单、路径穿越、重复身份/改 caps/目录别名均拒绝。
- 已登记身份永不续发（无 resume 构造）；构造失败保留 claim 阻断；同 run_id 换 out+registry 均拒绝。

## 2. 真正只读回放

`inspect()` 读取并校验：

- 实际 `coord-manifest.json` 与传入 expected manifest 完全一致；
- 固定 registry claim 的 run_id/manifest hash/run_dir；
- `coord-checkpoint.json` 的 manifest hash/seq/last_hash 为可信 tip；
- journal 尾行完整换行、seq/prev/hash 链、事件数/tip 与 checkpoint 一致（整尾删除/清空 journal 均拒绝）；
- 按同一状态机重算 reserve 顺序/块/batch/kind/handle 唯一/金额/caps、bind 合法、settle 合法、块封存顺序；
- closed 文件 manifest/checkpoint/abnormal 标记；
- 返回 status/金额三部分/exact/upper/unknown 计数/total 标签/请求数/封存块；任何成功/失败均不创建或修改文件，不恢复发送。

## 3. 公共异常自停机

- reserve NaN/Inf/bool/非法值在解析处 halt；bind 的负/非 int seq、错 batch、越界路径、缺消息摘要均 halt；未知/重复 handle、重复请求/结算、预算拒绝同样 halt；下一 reserve 拒绝。
- 检查+append+checkpoint+内存状态在同一线程 RLock 内；进程 flock 独占；manifest 深拷贝，外部列表修改不影响。
- bind 耐久事件保留 reserve 的 `messages_sha256`，local_seq 严格非负 int，local_batch/path 与注册块一致（路径须位于该块目录）。

## 4. 金额/封存/IO

- settle 保留 actual/usage/sent/remote request_id 与本地 request_key/request/response_model/endpoint/http/error/exact/upper 标签；known exact/upper 分别累计并计数，unknown 单独计数；pending/unknown 时 total=null。
- 已知超额 actual 足额入账并 halt；pending/unknown 不回收。
- 正常 `seal_block` 必须前块正常封存、本块计划请求完成、无 pending、本地正常封存依据（若 manifest 声明）；正常 `seal` 还必须全计划完成、全部块封存、无 pending/unknown；异常封存显式 `abnormal=true` 并保留金额。
- 事件/checkpoint/closed/目录 fsync；open/write/flush/fsync/checkpoint/封存失败先内存 fail-closed 并保守占用；锁/句柄 finally 释放；崩溃不可续跑。

## 5. 验证

- 纯账本测试 **16 passed / exit 0**，覆盖固定 registry、同 run_id 换目录、NaN reserve、bind 非法、tail 删除/清空 journal/错 manifest、空计划、正常/异常封存、exact+upper+unknown、线程并发、真实 fsync 与 checkpoint 失败。
- `probes.json` 保留 review 反例实测（全部预期拒绝/异常封存），无 HTTP/外网、无原库写。
- 2584 + 763 + 713 冻结输入、52 运行源码、原库/26 文本/stat/旁文件核对一致；`tests.strace` 仅原库 O_RDONLY、无外部连接。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-ledger02-20261102-v1/`：probes.json、logs/pytest.txt、logs/tests.strace、manifest.json。

## 7. 边界

仅账本/回放；公共编排、来源透传、全局门禁、15/309 闭环父义务保留，未完成。生产只读/付费授权状态不变。
