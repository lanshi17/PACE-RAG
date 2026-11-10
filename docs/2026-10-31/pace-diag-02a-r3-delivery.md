# PACE-DIAG-02A-R3 交付说明

状态：**限定来源修订已实现并自测通过，等待 Codex 独立验收。** 执行方不宣布验收通过，R2 记录不回写，02A/DIAG-02 不因本交付关闭。

日期：2026-10-31。PACE 外部生成/Judge 请求 **0**、嵌入请求 **0**、付费批次 **0**、生产 batch/验收/账本 **0**、新资产下载 **0**。

## 1. 唯一必要修订：无观测时 response 属性不再构成来源依据

改了什么（`benchmark/pace_research/transport.py`）：

- 只有 httpx 响应头观测（`ObservationSink`，由真实 SDK 客户端事件钩子写入）能证明收到 HTTP 响应。
- 无观测时，异常的 `response` 属性、`status_code`、类名一律不再提升为真实观测：
  - `http_response_observed=false`、`http_status=null`、`upstream_request_id=null`、发送 `unknown`；
  - 状态/ID 仅登记为 `candidate_status_code` / `candidate_request_id`，来源标 `unobserved_response_object`（无 transport cause）或 `unconfirmed_response_object`（有 transport cause）；
  - SDK 合成码保留在 `synthesized_status_code`；
  - 只有显式 `phase="preflight"` 的发送前失败才是 `not_sent`。
- 有真实观测时行为不变：真实 429/500 仍 `sent` + 实收状态/ID；真实 200 头后正文截断仍保留真实头、`response_body_complete=false`、`unknown`、费用未知、首异常硬停。

同时把 `tests/test_pace_diag_01.py` 中一条与 R3 契约冲突的旧断言（裸 `response` 即判 `sent`）改为双向断言：裸 response 只能是候选；带真实头观测才判 `sent`。这是辅助基线的声明性变更（见 §4），不是弱化。

未改预算、选择、权重、评分、提示词、gold、源文、元数据、官方价或生产路由语义。

## 2. 六个无 cause/context 的自动对照

新增 `benchmark/pace_research/diag02a_r3_synthetic.py`：在**真实 SDK 调用点**注入（生成 → `AsyncResponses.create`；答案/安全 Judge → `litellm.responses`），异常显式清空 `__cause__`/`__context__`，随后仍走真实适配器、`run_unit`、动态预留、结算、partial 与账本——不伪造适配结果。

三位置 × 两种（`response=None`；SDK 构造 `response=500` + `x-request-id=sdk-candidate-only`）结果：

| 场景 | 发送 | 实际 HTTP | 已观测 | 候选状态/ID | 合成码 | 预留 | 实际夹具 HTTP |
|---|---|---|---|---|---|---|---|
| generation-none | unknown | null | false | null / null | 500 | 1 | 0 |
| generation-constructed | unknown | null | false | 500 / sdk-candidate-only | 500 | 1 | 0 |
| answer_judge-none | unknown | null | false | null / null | 500 | 2 | 1 |
| answer_judge-constructed | unknown | null | false | 500 / sdk-candidate-only | 500 | 2 | 1 |
| safety-none | unknown | null | false | null / null | 500 | 3 | 2 |
| safety-constructed | unknown | null | false | 500 / sdk-candidate-only | 500 | 3 | 2 |

每个场景逐项断言（共 138 项，0 失败）：候选不升级为 upstream、unit/partial/settlement/ledger 四处证据相等、usage 未知、费用 null、ledger `sent=null` 且 `request_id=null`、后续 2 单元 `not_started`、单次结算（无重试）、账本封存、硬停。原始 unit/partial/ledger/closed 与 acceptance 均保存于 `synthetic/`。

保留的带 cause 对照：`tests/test_pace_diag_02a_r2.py` 未改动，其中合成 500（response=None / 构造 response）仍经真实适配路径断言 `unknown`；真实 429/500/截断场景在 `ten/`、`provenance/` 中重建并通过。

## 3. 验证结果

| 项 | 结果 |
|---|---|
| 基础回归（代码冻结后） | **762 passed / 0 failed / 0 skipped**，exit 0（`95.42s`） |
| 最终回归（全部产物后） | **762 passed / 0 failed / 0 skipped**，exit 0（`100.21s`） |
| 十场景 | 10 场景、**33** 次本地请求、202 项断言 0 失败 |
| 三位置真实截断 | 3 场景、**6** 次本地请求、70 项断言 0 失败 |
| 六合成对照 | 6 场景、**6** 次注入、**6** 次实际夹具 HTTP、138 项断言 0 失败 |
| 新验收 | **19 份**（10+3+6），逐份绑定当前 54 项代码映射、材料、pool-cache、v3 sidecar、spec、政策、基础报告；**19/19 通过真实只读门禁** |
| 历史分析 | EVAL-03/04 只读重算与 R1 输出逐字节相同 |
| 目录保护 | 复制已有输出根目录 → exit 2、writes 0、local requests 0、哈希不变（R2/R3 入口各一测试） |
| helper 漂移 | 同份当前验收先正向通过，仅改隔离 `transport.py` 后由实际编排门禁因指纹拒绝、目录/账本未创建 |
| 状态契约 | 分析表取自运行时 `UNIT_STATUSES`；未登记状态被 `_make` 拒绝；`answer_judge_unavailable` 排除不填 0 |

新增测试模块 `tests/test_pace_diag_02a_r3.py`（5 项），全部经完整回归执行。

## 4. 代码变更（相对 R3 基线 53 项）

| 文件 | 变更 |
|---|---|
| `benchmark/pace_research/transport.py` | 修改：无观测时 response 属性只作候选 |
| `benchmark/pace_research/run_gate.py` | 修改：`CODE_FILES` 纳入新增运行依赖（53 → 54） |
| `benchmark/pace_research/diag02a_r3_synthetic.py` | 新增：六场景合成对照入口 |
| `tests/test_pace_diag_01.py` | 辅助基线修改：裸 response 断言改为「候选 vs 观测」双向断言 |
| `tests/test_pace_diag_02a_r3.py` | 新增测试（不计入运行依赖清单） |

完整 54 项哈希映射、逐份验收绑定结果与门禁重放见 `bindings-check.json`。

## 5. 冻结库与探针（只读）

- **878 项冻结输入**逐一 sha256：0 缺失、0 不一致。
- 冻结 sqlite：`0644`、`journal_mode=delete`、无旁文件、`quick_check=ok`、无 `fuser/lsof` 锁持有者；本轮核查前后仍为 `d80135bc…`。
- 未写入探针、未 chmod/chown/unfreeze、未删旁文件、未释放他人锁。
- 非阻塞发现保留：`EvidenceStore` 仍以幂等读写方式打开冻结库（字节未变但不构成只读保证）；tokenizer 缓存**复制自 R2 交付**（本轮 0 次下载）；宿主 `NO_PROXY` 含 `[::1]` 导致 httpx 0.28 构造失败，命令侧规范化处理，未改仓库代码。
- **探针**：经持久归档 `preserved-probes/` 与索引只读复核 **127/127 全部存在且哈希一致**，索引哈希与评审记录相同。本执行环境看不见部分 `/tmp` 路径只是**可见性差异**，不构成任何文件消失的证据；本轮未重跑、未覆盖探针。

## 6. 请求计数

| 来源 | 计数 |
|---|---|
| 十场景交付物 | 33 次本地 HTTP |
| 三位置截断交付物 | 6 次本地 HTTP |
| 六合成交付物 | 6 次本地 HTTP + 6 次 SDK 注入 |
| 每次完整回归（R2 模块 44 + R3 模块 6） | 50 次本地 HTTP |

全部为 `127.0.0.1`；外部模型/嵌入/付费请求 0。

## 7. 命令

环境：`TIKTOKEN_CACHE_DIR=<R3>/runtime/tiktoken-cache`、`LITELLM_LOCAL_MODEL_COST_MAP=True`、禁用 `*_proxy` 环境变量并把 `NO_PROXY` 规范化为 `localhost,127.0.0.1,::1`。

```bash
# 基础 / 最终回归
.venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py \
  -o addopts= -q -p no:cacheprovider

# 十场景 / 三位置截断 / 六合成对照（均为新目录、新本地 ID）
.venv/bin/python -m benchmark.pace_research.diag02a_r2_matrix \
  --out <new>/ten --base-report <base.txt> --local-id diag02ar3-ten --scenario-set ten
.venv/bin/python -m benchmark.pace_research.diag02a_r2_matrix \
  --out <new>/provenance --base-report <base.txt> --local-id diag02ar3-prov --scenario-set provenance
.venv/bin/python -m benchmark.pace_research.diag02a_r3_synthetic \
  --out <new>/synthetic --base-report <base.txt> --local-id diag02ar3-syn
```

## 8. 未完成/局限

- 未由执行方宣布验收；无专家审核、无临床效果声明。
- F4 十题 40 项 must_have 核对、64 次时间线、下一次开发评估候选协议未执行。
- 完整 50 题真实评估、真实中国原文、16-token 标定仍未完成；B/c/S 不冻结。
- 未提交、未推送；R2 及更早产物逐字节保留未回写。

## 9. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/`：`ten/`、`provenance/`、`synthetic/`（19 份验收与原始 unit/partial/ledger/closed）、`analysis-eval03/04.json`、`bindings-check.json`、`freeze-blocker-check.json`、`probes-preservation.json`、`metering/`（base/final 报告与三个入口日志）、`runtime/tiktoken-cache/`、`final-report.json`、`manifest.json`。