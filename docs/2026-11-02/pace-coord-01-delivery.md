# PACE-COORD-01 交付说明

状态：**持久化全局预算/跨块硬停与完整本地 50 题 stub 接线已完成并自测通过，等待 Codex 独立验收。** 不宣称真实模型效果或已获生产授权。生产模型/嵌入/探针/批次 0，US$20 未授权，无 commit/push。跨块工程能力本轮标 pass，整体 `production_ready=false`。

## 1. 持久化协调器

- 新增 `benchmark/pace_research/coord_ledger.py`：不可变 `coord-manifest.json`（run_id、块/批次、顺序/题序、请求计划、块/全局 cap、官方价、代码/材料/metadata/cache/policy、先决报告）＋ append-only `global-ledger.jsonl` ＋ `coord.lock`（fcntl）＋ `coord-closed.json`。
- 每笔事件 flush/fsync；重放校验 seq/身份/重复 handle/负金额；截断或损坏 journal fail-closed；封存后换目录/改 caps/新 process 重新打开均拒绝。
- 金额 Decimal；占用 = pending+known+unknown；全局与块双层金额/请求上限；请求键与顺序逐笔校验。
- 未知/重复结算、非法金额、超预留、未知 handle、global reserve/settle 写失败均全局硬停；已知实际足额入账，未知保留原预留，未结算/未知时总额为 null。

## 2. 真实 run_gated 接线

- `run_gated` 新增可选 `coordination`、`block_id`、`request_index_base`；默认无协调参数契约不变。
- 每笔发送前：全局 reserve 落盘成功后才本地 reserve；本地 reserve 失败保留全局 pending→unknown 并停机；本地结算成功后再全局结算；global 结算写失败保留 pending 并停机。不是读最终 units 或离线模拟。
- 块只能在前块正常封存后开始；首异常停止当前与所有未开始块，记录原因并封存；合法负面安全仍 completed/final0。

## 3. 本地闭环证据

- 小闭环：两个块 PU-L1-001/PU-L4-001，三臂，15 HTTP/15 全局预留/15 本地预留/15 双结算/6 completed；全局 known 0.13567，两块封存。
- 正式完整：冻结候选 50 题五块，**309 HTTP / 309 双预留 / 309 双结算 / 150 completed**；块请求 60/60/60/60/69；全局 known 3.3197125（未触及 20 cap），五块与全局封存。
- 150 选集/600 canonical 哈希对 R1 独立基准 **600/600 匹配**；跨块统一 paired-analysis 50 完整配对、0 排除，Holm 统计族不按块重置；标注 **stub 接线，不推断 PACE 优越性**。
- 故障矩阵（全新小账本）：生成 429、答案 Judge 非法、安全非法、答案/安全 usage 缺失、未知 usage、超预留、全局/块预算拒绝、global reserve/settle 写失败、local reserve 失败；均首异常停当前/后续，后块零 HTTP、不建本地 ledger，金额三部分与 null 总额可复算。

## 4. 门禁与守卫

- 所有块在任何执行目录/HTTP 前完整过 `verify_run_gate`；坏后块/旧指纹/漂移/metadata/report hash/非法 caps/重复题或请求键/未绑定生产路由均拒绝（前序已覆盖）。
- 复用已验收硬守卫：原库树写 open/mkdir/remove/rename 拒绝、仅 loopback、禁止未保护子进程；原库 `mode=ro`+`query_only`。
- `logs/driver.strace`：原库全 `O_RDONLY`；INET connect 仅 loopback。测试 **7 passed / exit 0**（CLI 与测试源码 hash 均绑定先决/最终报告）。

## 5. 冻结与就绪

- 2584 冻结输入、52 未改运行文件、2 个授权源码、旧 54/coord baseline、DB/texts/stat/旁文件全部一致。
- 生产只读接线、本地 15 与正式 309 stub 接线：pass；跨块协调：**pass（工程）**；整体 `production_ready=false`。
- 50 题真实开发评估仍需新固定批次与额度授权；中国原文/专家/16-token/B/c/S 未完成。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord01-20261102-v1d/`：prerequisite-report、report、small/、full/（coordination/blocks、paired-analysis、selection-check）、failure-*/、logs/、manifest。

失败尝试 v1/v1b/v1c 保留未删；本轮新 id 单次封存，不重开。
