# PACE-DIAG-02A-R2 交付说明

状态：**限定工程补交已实现并自测通过，等待 Codex 独立验收。** 执行方不宣布验收通过，02A/DIAG-02 不因本交付关闭。

日期：2026-10-31。外部生成/Judge 请求 **0**、嵌入请求 **0**、付费批次 **0**、生产 batch/验收/账本 **0**。另有本地 loopback 夹具请求（数量见 §5）与 **1 次公共 tiktoken 静态资产 HTTPS 下载**（非模型/嵌入请求，见 §4）。

## 1. 实现范围

| 面 | 实现 | 关键文件 |
|---|---|---|
| 响应来源 | httpx 响应头事件钩子记录真实状态/`x-request-id`；正文截断时保留真实头但 `response_body_complete=false`、发送状态 `unknown`；SDK 合成码、异常链 response 候选状态/ID 单列，不冒充已观察值 | `benchmark/pace_research/transport.py`、`benchmark/qa/judge.py`、`benchmark/pace_research/llm_client.py`、`benchmark/pace_research/pace_eval.py` |
| 生成/Judge 全链 | 生成（openai SDK）与答案/安全 Judge（litellm HTTPHandler）均走带观测的真实适配；失败证据贯通 unit/partial/settlement/ledger | 同上、`prenatal_rag/pipeline/qa_unit.py`、`benchmark/pace_research/judge_adapter.py` |
| 自动反例 | 无响应合成 500（response=None）、SDK 构造 500+候选 ID、真实 200 头后正文截断、真实 429/500、断开 | `tests/test_pace_diag_02a_r2.py` |
| 分析契约 | 分析状态表直接取自运行时 `UNIT_STATUSES`；`answer_judge_unavailable` 排除配对不填 0；`_make` 拒绝未登记状态 | `benchmark/pace_research/pace_paired_analysis.py`、`prenatal_rag/pipeline/qa_unit.py` |
| 十场景入口 | 全路径冲突检查先于任何写入；参数化基础报告/新本地 ID/新输出目录；运行后自动断言并以退出码反映结果 | `benchmark/pace_research/diag02a_r2_matrix.py`（新增） |
| 门禁/漂移 | 同份当前验收先正向通过；隔离副本仅改 `transport.py` 后由实际编排门禁明确因该文件指纹拒绝，运行目录/账本未创建；复制封存 normal 目录+已有验收时拒绝且零写入 | `tests/test_pace_diag_02a_r2.py` |

代码清单 53 项（基线 52 + 新增入口 1）；相对基线的变更文件 9 个、新增 1 个、删除 0 个，完整清单与逐文件哈希见 `bindings-check.json`。未改选择/权重/提示词/gold/源文/元数据内容/官方价/生产预算语义，未改生产路由、模型、timeout、重试或输出上限。

## 2. 冻结库阻塞核查（只读）

`freeze-blocker-check.json` 记录方法与结果：

- 566 项冻结输入逐一 sha256：**0 缺失、0 不一致**。
- 冻结 sqlite：`0o644`，`journal_mode=delete`，无 `-wal/-shm/-journal`，`PRAGMA quick_check=ok`，只读 URI 查询成功，`fuser/lsof` 无锁持有者；核查前后 DB sha256 均为 `d80135bc…`（与冻结值一致）。
- 未做写入探针、未 chmod/chown/unfreeze、未删 WAL/SHM/journal、未释放他人锁。
- 非阻塞发现：① `EvidenceStore` 生产代码以读写方式打开冻结库并执行幂等 `CREATE IF NOT EXISTS/INSERT OR IGNORE`，本次前后字节不变，但这不是只读保证；新入口自身的元数据绑定改用 `mode=ro`。② 环境无 tiktoken 缓存，直接运行会尝试联网取 `o200k_base` 而挂起；已下载一次公共静态资产并按 tiktoken 期望哈希校验后随交付提供。③ 宿主 `NO_PROXY` 含 `[::1]` 会使 httpx 0.28 在 trust_env 时构造失败；本地测试命令已规范化 `NO_PROXY` 并禁用环境代理，未为此改仓库代码。

结论：**无权限/数据库锁/测试写入假设类阻塞**；本地 SDK 矩阵、测试与报告绑定可执行。

## 3. 验证结果（全部为本地 loopback、假 key）

- 基础回归：`757 passed, 0 failed, 0 skipped`，退出码 0（`metering/pytest-report-20261031-diag02ar2-base.txt`，`332b2c6c…`）。
- 最终回归：`757 passed, 0 failed, 0 skipped`，退出码 0（`...-final.txt`，`7a816942…`）。
- 十场景：10/10 场景，**33 次本地请求**，自动断言 **202 项，0 失败**；正常 15 请求/6 completed；生成/答案/安全各 429/500 为 1/2/3 请求硬停；三处断开 1/2/3 请求硬停；合法负面安全 final=0。
- 来源反例：3 场景，**6 次本地请求**，断言 **70 项，0 失败**；生成/答案/安全正文截断均为真实 200 头 + 真实 ID、正文未完整、未记 `not_sent`/completed，Judge 合成 500 与候选 500 单列且候选 ID 未冒充上游 ID。
- 合成分支：无 response 合成 500、构造 response=500+候选 ID 两个用例均经真实 Judge 适配器/执行/结算路径，各 2 次请求，证据与费用未知落账。
- 13 份新验收（10 十场景 + 3 来源反例）逐项绑定当前 53 项代码映射、材料、pool-cache、v3 sidecar、spec、政策与基础报告：`bindings-check.json` **all_ok=true**（代码映射摘要 `dcb097aa…`）。
- 两份历史分析只读重算与 R1 交付逐对象一致：EVAL-03 中位数 `−0.006915266 / −0.026242997`，EVAL-04 `−0.023088235 / −0.014764706`；输出哈希与 R1 相同。

## 4. 环境与资产披露

- 公共 tokenizer 资产：`https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken`，sha256 `446a9538…`（与 tiktoken 期望值一致），随交付存于 `runtime/tiktoken-cache/`。这是一次公共静态文件 GET，不是模型/嵌入请求，也未触及生产路由。
- 未读取或输出任何鉴权凭据；本地夹具使用假 key。
- 未修改 DSH 安装/配置、未写共享 memory、未建 codegraph 索引。

## 5. 本地夹具请求计数

| 来源 | 请求数 |
|---|---|
| 十场景交付物 | 33 |
| 来源反例交付物 | 6 |
| 基础回归中的 R2 测试（十场景 33 + 反例 6 + 合成 4 + 截断 1） | 44 |
| 最终回归中的 R2 测试 | 44 |

开发期调试运行另有少量 loopback 请求，不进入交付证据；全部为 127.0.0.1，外部模型/嵌入请求为 0。

## 6. 未完成/局限

- **未由执行方宣布验收通过**；无专家审核、无临床效果声明。
- F4 十题 40 项 must_have 原文核对、64 次时间线、下一次开发评估候选协议未执行。
- 完整 50 题真实开发评估、真实中国原文、16-token 标定仍未完成；B/c/S 不冻结。
- 前次探针 127 项中 125 项位于已消失的 `/tmp` 会话目录；快照与仓内 2 项逐字节保留，未重跑/覆盖。仅 DSH 运行时自有事件日志 `attempt05/events.jsonl` 在会话中追加。
- 本交付不构成对 R1 旧记录的回写；R1 及更早产物未改动。

## 7. 命令

以下命令使用同一套环境：`TIKTOKEN_CACHE_DIR` 指向交付的 `runtime/tiktoken-cache/`，`LITELLM_LOCAL_MODEL_COST_MAP=True`，并禁用环境代理/规范化 `NO_PROXY`。

```bash
# 基础/最终回归
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u all_proxy \
  -u NODE_USE_ENV_PROXY no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1 \
  LITELLM_LOCAL_MODEL_COST_MAP=True \
  TIKTOKEN_CACHE_DIR=<repo>/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1/runtime/tiktoken-cache \
  .venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py \
  -o addopts= -q -p no:cacheprovider

# 十场景 / 来源反例（新目录、新本地 ID）
.venv/bin/python -m benchmark.pace_research.diag02a_r2_matrix \
  --out <new>/ten --base-report <base.txt> --local-id diag02ar2-ten --scenario-set ten
.venv/bin/python -m benchmark.pace_research.diag02a_r2_matrix \
  --out <new>/provenance --base-report <base.txt> --local-id diag02ar2-prov --scenario-set provenance
```

## 8. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1/`：`ten/`、`provenance/`（验收、原始 unit/partial/ledger/closed）、`analysis-eval03/04.json`、`bindings-check.json`、`freeze-blocker-check.json`、`probes-preservation.json`、`metering/`、`runtime/tiktoken-cache/`、`final-report.json`、`manifest.json`。

验收方应重新运行上述命令并据证据独立判定；本说明不代替验收结论。
