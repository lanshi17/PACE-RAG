# PACE-COORD-LEDGER-02-R1 交付说明

状态：**仅纯账本/只读回放剩余 7 项反例返修完成，等待 Codex 独立验收。** 不运行 HTTP/309/旧回归，不自评父任务通过。零生产请求/付费/探针/嵌入，无 commit/push。

## 1. 不可变构造

- 先 `copy.deepcopy` 全部 manifest，再基于内部副本 `validate_manifest`；外部 list/dict/Decimal 修改不影响内部状态。
- 所有非法类型/顺序/空计划在构造或公共操作中统一 `CoordError` 并 halt，不再漏 `ValueError`；固定 `REGISTRY_ROOT`，公共入口不能换 namespace。

## 2. bind/settle 严格契约

- pending handle 只允许一次 bind（`bound` 持久标记）；重复 bind halt。
- `local_seq` 必须非负 int（允许 0）；batch 与注册块一致；path 必须位于该块目录；messages 摘要必须与 reserve 一致。
- settle 严格校验 `sent_status ∈ {sent, not_sent, unknown}`；actual 与 usage 一致；known actual 必须且只能有 `exact`/`upper_bound` 其一；unknown 不得带 exact/upper；`MAYBE`、双 false 均 halt。
- 事件分开保留远端 `request_id` 与本地 `request_key`。

## 3. 金额/封存/IO

- exact/upper/unknown 计数与金额独立；known 上界标签独立；pending/unknown 时 total=null。
- 封存先写临时 closed、flush/fsync、`os.replace`、目录 fsync，再追加 closed 事件并重写 closed 摘要；任一步失败内存 halt、释放锁、无“journal closed 缺 closed 文件”。
- 异常封存显式 `abnormal=true`；正常封存仍要求全计划/全部块/无 pending/unknown/本地依据；空计划构造拒绝。
- checkpoint 每事件写 temp+fsync+replace+目录 fsync；失败保留可验证事件/保守占用并 halt，inspect 以 checkpoint tip 拒绝不一致；下一操作/新进程不可续发。

## 4. 只读回放状态机

`inspect` 校验 manifest/registry/checkpoint/journal/closed，并按同一状态机重放：

- halt/closed 后任何 reserve/bind/settle 均拒绝；
- reserve 顺序/index/块/batch/kind/handle 唯一/金额/cap/请求数；
- bind 合法；settle 合法；块封存顺序；
- 伪造并重新哈希的尾事件、删整尾、清空 journal、错 manifest、错 cap 均拒绝；
- 正常完整封存与异常封存各有 fixture，返回金额三部分/计数/total/请求关联；任何成功/失败不写文件。

## 5. 验证

- 纯账本测试 **20 passed / exit 0**。
- `probes.json`：外部清空 blocks 内部不变；重复 bind 拒绝；MAYBE/双 false 标签拒绝；checkpoint/closed 真实 IO 失败 halt、无 closed 文件、锁释放；重新哈希 halt 后追加 reserve 拒绝；正常/异常只读回放可审计。
- `tests.strace` 零原库写打开、零 connect；4060+59 冻结输入、运行源码、原库/26 文本/stat/旁文件核对一致。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-ledger02-r1-20261102-v1/`：probes.json、logs/pytest.txt、logs/tests.strace、manifest.json。

## 7. 边界

仅纯账本；公共编排、来源透传、全局门禁、15/309 闭环父义务保留，未完成、未授权。
