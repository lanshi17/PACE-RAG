# PACE-RUNTIME-RO-01 交付说明

状态：**生产查询只读接线与本地 15 请求闭环已完成并自测通过，等待 Codex 独立验收。** 仅本地 loopback + 假 key；无生产 PACE/嵌入/路由探针、无生产批次、无 20 USD 花费、无 commit/push。跨块全局协调仍 blocked，整体 `production_ready=false`。

## 1. 真实只读存储

- `EvidenceStore(root, read_only=True)`：要求根目录与库已存在，SQLite URI `mode=ro` + `PRAGMA query_only=ON`（`Path.as_uri()` 处理空格/非 ASCII）；不 mkdir、不建表、不写 schema_meta、不迁移、不 commit、不切 journal_mode。
- `ingest_document`、`_insert_anchor`、`rewrite_chunk_conditions`、`build_condition_index` 在触碰任何文件/DB 前抛 `ReadOnlyStoreError`；读方法 `documents/document/load_text/page_text/page_anchors/iter_chunks/conditions/locate` 输出不变。
- 缺库/缺根立即失败且不创建目录；初始化异常关闭连接；`close()` 幂等。
- 旧默认可写模式契约保留，`tests/test_prenatal_evidence_store.py` 11 passed（全部 tmp 库）。

## 2. 生产查询链接线

- `load_metadata(store=None)` 拥有显式只读 store，成功/异常都在 `finally` 关闭；外部传入 store 生命周期仍归调用方（未关闭）。
- `run_gated`/`run_local` 构造 `read_only=True`，并在运行前后用 `PRAGMA query_only` 后检；异常/初始化失败均释放。
- `run_gate._verify_metadata` 末尾原库连接改为 URI `mode=ro` + `query_only`。
- 真正公共 `run_gated` 默认走该路径，未用本地 monkeypatch 替代。

## 3. 本地 15 请求闭环

- 驱动 `benchmark/pace_research/runtime_ro01_local.py`：硬网络守卫（仅 loopback，CLI/子进程同进程钩子覆盖）、假 key、真实 `run_gated` + `_Stub` HTTP。
- 正向：PU-L1-001 + PU-L4-001、P/A11/S_mmr、repeat1、k16/B8192/c2/λ0.7、gpt-5 Responses/4096；**15 HTTP 请求 / 15 预留 / 15 结算 / 6 completed**，账本封存；PU-L4-001/A11 合法负面安全判定 `contract_valid=true`、final=0、仍 completed。
- `normal/http-capture.json` 逐请求保存 body/system/user 哈希、端点、模型、输出 cap；15 请求全部 gpt-5/4096，生成 user 哈希与 package 对齐。
- 故障：`transport_429`（1 请求、首异常、5 not_started、不重试）与 `safety_invalid`（5 请求、1 completed、4 not_started），各自独立账本并封存。
- 门禁反向：旧代码指纹、metadata 哈希不符、验收报告哈希不符、未绑定生产路由均在发送前拒绝；无运行目录/ledger。

## 4. 只读与冻结证据

- 原库 `sha256=d80135bce680…`、权限 0644/1000:1000、无旁文件；原文目录全哈希前后一致。
- 父子 sqlite 审计：原库连接 14 次全部 `mode=ro`，202 条语句 0 写（无 DDL/DML）；父进程 audit hook + 连接 trace。
- 2149 冻结输入 0 mismatch；50 未授权运行文件 0 mismatch；旧 54 快照 manifest `067ba069…` 匹配，仅 4 个授权源码与基线不同。
- 150 选集/证据 token 与 600 canonical 哈希对 v3 与 R3 独立基准 0 mismatch（复用只读重建，不跑旧 preflight.run 冻结检查）。

## 5. 两阶段报告

- 先决报告 `prerequisite-report.json`：只读 API、缺库、metadata 生命周期、选择/哈希自检，真实 exit 0；其 path/hash 绑定进本地验收记录。
- 最终报告 `report.json`：15 请求、6 completed、两类故障、门禁反向、audit/trace，真实 exit 0；两报告分别记录代码 hash。
- 测试报告：`logs/pytest-readonly-local.txt` 7 passed、exit 0；`logs/pytest-final.txt` 18 passed、exit 0（含临时库既有测试）。

## 6. 就绪与限制

- 生产只读接线：**pass**；本地 15 请求：**pass**；跨块全局协调：**blocked**；整体 `production_ready=false`。
- 20 USD 仅候选未授权；16-token 仍估算；B/c/S 未冻结；专家/中国原文/50 题真实效果未完成。
- 生产请求 0、嵌入请求 0、路由探针 0、生产批次 0；无旧批次重开/补跑；无 commit/push。

## 7. 产物

`benchmark/results/pace_research/runtime/pace-runtime-ro01-20261102-v1/`：manifest、report、prerequisite-report、acceptance、normal/（units/partial/ledger/sealed）、failure-*/、negative-*、logs/。

## 8. 局限

未自称评审通过；只读仅覆盖本次 4 个授权源码与查询链，生产调度/跨块协调未实现。30 天真实运行、专家复核、中国原文与 50 题效果仍未完成。
