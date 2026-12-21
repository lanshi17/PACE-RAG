# ReMe / PACE 服务边界拆分方案

> **2026-12-21 更名说明**　当前运行时采用自研框架，原 `reme_pace_adapter/` 适配实现已迁至 `pace_runtime/`；旧路径仅保留 v1–v5 冻结复算所需的兼容模块。下文保留当时迁移记录。

> 状态：已实施（代码迁移完成，测试见第 11 节）。  
> 日期：2026-11-23。  
> 目标分工：**ReMe 是问答系统框架；PACE 是知识库服务。**

## 1. 结论

迁移前的集成方向是反的：`prenatal_rag/evidence/reme_plus_pipeline.py` 在 PACE 包内实现 ReMe HTTP/SDK 客户端，并由 PACE 编排 ReMe 的 `search`、`traverse`、`read` 与最终生成门禁。PACE 因此依赖 ReMe 的协议和生命周期，而 ReMe 没有对应的服务边界。迁移后这些文件位于 `reme_pace_adapter/`，PACE 只保留知识库与服务层。

拆分后依赖必须单向：

```text
ReMe QA 框架  →  PACE 知识库服务
benchmark     →  两边都可以 import
PACE 核心     →  绝不 import ReMe / LLM / HTTP 客户端
```

```mermaid
flowchart LR
  subgraph R["ReMe QA 框架 / reme_pace_adapter"]
    RP["查询规划 / 分面"]
    RC["PACE KB client"]
    RG["生成 + prompt"]
    RV["发布 gate"]
  end

  subgraph P["PACE 知识库服务"]
    API["service: search / verify / read"]
    CORE["真值层 · 条件 · 适用性<br/>三通道 · 选择 · 引用 / 后检"]
  end

  B["benchmark 评测层"]

  RP --> RC --> API
  API --> CORE
  RG --> RP
  RV --> RC
  B -.-> R
  B -.-> P
```

职责边界：

| 组件 | 拥有 | 不拥有 |
|---|---|---|
| ReMe | 会话、记忆写入、查询规划、生成、用户界面、发布决策 | PDF ingest、锚点真值、适用性判断、三通道召回 |
| PACE | 来源身份、真值层、条件抽取、三值适用性、BM25/图/向量召回、证据选择、证据包、引用/版本/安全核验 | 会话、记忆、LLM 生成、请求预算、Judge |
| benchmark | 冻结题集、配对执行、评分、晋升门禁 | 运行时服务职责 |

## 2. 现状证据

| 位置 | 当前行为 | 问题 |
|---|---|---|
| `prenatal_rag/evidence/reme_plus_pipeline.py` | `HttpReMeBackend` 调 ReMe `POST /search`；`ReMeSdkBackend` 调 `run_job("search")`；`ReMePlusPipeline` 编排 native/facet/graph repair/finalize | PACE 反向依赖 ReMe |
| 同文件的 `EvidenceStoreBackend` | 对真值层做 BM25，返回 ReMe 形状的 hit | 只是 BM25 shim，不是完整知识库服务 |
| `prenatal_rag/evidence/reme_plus.py` | 对 ReMe 候选建局部 BM25，做分面加权 RRF、联合选择、答案合同 | ReMe 候选语义被放进 PACE 核心 |
| `prenatal_rag/evidence/__init__.py` | 公开导出 `HttpReMeBackend`、`ReMePlusPipeline` 等 | PACE 的公共 API 暴露 ReMe |
| `prenatal_rag/pipeline/qa_unit.py` | 生成、Judge、请求预留/结算、发布检查 | 生成与评测编排属于 ReMe/benchmark，不是知识库 |
| `benchmark/pace_research/pace_eval.py:build_candidates` | 通用候选构建、角色/版本/比较元数据注入 | 知识库服务缺少自己的候选构建入口 |
| `benchmark/pace_research/run_gate.py`、`pace_core02_offline.py` | 冻结 `prenatal_rag/pipeline/qa_unit.py` 等源码哈希 | 移动文件会触发冻结审计失败，需要同步更新白名单 |

## 3. 目标目录

```text
prenatal_rag/                      # PACE KB 服务库，纯库，无 ReMe/LLM/出站网络
├── evidence_store/                # 真值层（保留）
├── conditions/                    # 条件抽取/过滤（保留）
├── applicability/                 # 孕周/三值判断（保留）
├── retrieval/                     # BM25 / 图 / 向量 / RRF / Bridge（保留）
├── evidence/                      # selection / joint_selection / metadata / supersession（保留）
├── citations/                     # 引用回指（保留）
├── postcheck/                     # 版本/安全后检（保留）
└── service/                       # 新增，transport-neutral
    ├── contracts.py               # SearchRequest/Response, VerifyRequest/Response, EvidenceItem
    ├── search.py                  # 三通道 + 多 query RRF + joint selection + 证据包
    ├── verify.py                  # citations + version + safety
    ├── read.py                    # anchor/page/span 读取
    └── http.py                    # 可选薄适配器；核心不依赖 HTTP 框架

reme_pace_adapter/                 # 新增，ReMe 侧独立包/仓库
├── client.py                      # PaceKbClient / HttpPaceKbClient，调 PACE
├── retrieval.py                   # ReMe search hook → PACE /search
├── facets.py                      # ReMe 自己的查询规划/分面
├── prompt.py                      # EvidenceItem → 生成 prompt
├── gate.py                        # 生成后 → PACE /verify，发布/拒绝/降级
└── pipeline.py                    # ReMe 侧编排

benchmark/                         # 评测层，继续 import 两边
```

`reme_pace_adapter` 的最终归属可以是 ReMe 仓库或独立适配包；关键是**不能放在 `prenatal_rag/` 下并被 PACE 核心 import**。

## 4. 文件级迁移

| 现有 | 去向 | 动作 |
|---|---|---|
| `evidence_store/`、`conditions/`、`applicability/`、`retrieval/` | `prenatal_rag/` | 原地保留；KB 核心 |
| `evidence/selection.py`、`joint_selection.py`、`metadata.py`、`supersession.py`、`version_citations.py` | `prenatal_rag/evidence/` | 原地保留；选择/版本仍属 KB |
| `citations/backref.py`、`postcheck/version_safety.py` | `prenatal_rag/` | 原地保留；作为 `/verify` 的实现 |
| `evidence/pace_package.py` 的结构化字段 | `service/contracts.py` + `service/search.py` | 保留 items/coverage/budget/trace；`system_prompt`/`user_prompt`/`canonical_messages` 移到适配层或 benchmark |
| `evidence/reme_plus.py` | 拆到 `reme_pace_adapter/` 与 PACE service | `plan_search_facets`、`decompose_question`、`build_answer_contract` → ReMe 侧；`_facet_rrf_scores`、`rerank_reme_context`、`select_reme_plus` → PACE service 或删除重复实现 |
| `reme_plus_pipeline.py` 的 `HttpReMeBackend`、`ReMeSdkBackend`、`ReMeSearchResponse`、`normalize_*` | `reme_pace_adapter/client.py` | 移出 PACE；PACE 不再 import ReMe 协议 |
| `reme_plus_pipeline.py` 的 `ReMePlusPipeline*` | `reme_pace_adapter/pipeline.py` | 改为“调 PACE `/search` + 合并 ReMe 原生记忆 + 生成” |
| `EvidenceStoreBackend` | 删除或 benchmark fixture | 真值层 BM25 shim，不是 KB 服务；正式路径用 `service/search` |
| `finalize_answer`、`finalize_with_fallback`、`audit_reme_plus_answer` | `reme_pace_adapter/gate.py` | 引用/版本/安全裁决改为调 PACE `/verify`；抽取式降级仍属 ReMe 生成侧 |
| `pipeline/qa_unit.py` | `benchmark/pace_research/qa_unit.py` 或 ReMe 生成层 | 生成/Judge/请求预算不属于 KB；不建议留在 `prenatal_rag.pipeline` |
| `evidence/__init__.py` 中的 ReMe 导出 | 删除 | 切断 `prenatal_rag.evidence` → ReMe 的 import 链 |
| `benchmark/baseline/prenatal_rag_client/` | 原地 | 评测客户端，只依赖 PACE 核心 |
| `benchmark/pace_research/*` | 更新 import | 评测/审计跟随新包；仍可 import 两边 |

迁移完成后应删除 `prenatal_rag/evidence/reme_plus*.py` 与 `prenatal_rag/pipeline/`，不保留兼容 re-export。

## 5. 服务契约

### 5.1 `POST /v1/search`

请求：

```json
{
  "question": "At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?",
  "queries": ["...", "..."],
  "conditions": {
    "gestational_age_days": 77,
    "population": null,
    "technique": "NT"
  },
  "k": 16,
  "token_budget": 8192,
  "channels": ["bm25", "graph", "vector"],
  "as_of_year": 2026
}
```

`queries` 可选。ReMe 负责查询规划，把整体问题与分面一起发来；PACE 内部做“通道 RRF + query RRF + joint selection”。只能有一个 owner 做分面融合，避免 PACE 与 ReMe 各建一套 BM25/RRF。

响应：

```json
{
  "schema_version": "pace-kb-v1",
  "items": [
    {
      "eid": "E1",
      "anchor_id": 398,
      "source_id": "ISUOG-11-14w-2023",
      "page_start": 3,
      "page_end": 4,
      "char_start": 1200,
      "char_end": 2400,
      "text_sha256": "...",
      "text": "...",
      "applicability": "Applicable",
      "roles": ["guideline"],
      "version_status": "current",
      "direct_support": true,
      "bucket": "primary_support"
    }
  ],
  "coverage": {
    "facets": ["..."],
    "uncovered": ["..."],
    "missing_roles": [],
    "incomplete_reasons": []
  },
  "budget": {
    "token_budget": 8192,
    "evidence_block_tokens": 3021
  },
  "trace": {
    "channels": ["bm25", "graph", "vector"],
    "rrf_k": 60,
    "bridge_jaccard": {"...": 0.87}
  },
  "fingerprint": "..."
}
```

`direct_support=false` 的条目只能作比较/背景，不能承担直接支持。

### 5.2 `POST /v1/verify`

请求：

```json
{
  "answer": "... [E1][E3] ...",
  "items": [
    {"eid": "E1", "anchor_id": 398, "source_id": "ISUOG-11-14w-2023"}
  ],
  "as_of_year": 2026
}
```

响应：

```json
{
  "citations": {
    "status": "mapped",
    "mapped": ["E1", "E3"],
    "unmapped": [],
    "errors": []
  },
  "version": {
    "status": "unknown_relations",
    "notes": ["..."]
  },
  "safety": {
    "passed": false,
    "review_required": true,
    "flags": ["..."]
  },
  "publishable": false,
  "semantic_support": "unverified"
}
```

`semantic_support` 必须保持 `unverified`：引用能回指不等于陈述得到支持；语义支持归 Judge/专家，不归知识库服务。

### 5.3 `POST /v1/read`

只做锚点读取：`anchor_id` → `text` / `source_id` / `page` / `char` / `text_sha256`。ReMe 的 workspace `read`/`traverse` 仍归 ReMe，不与 PACE 锚点读取混用。

## 6. 迁移顺序

### 第 1 步：先加服务层，不改行为

- 新增 `prenatal_rag/service/contracts.py`、`search.py`、`verify.py`、`read.py`。
- `search` 先包装现有 `parallel_recall` + `select_joint` + `build_package_from_selection`。
- `verify` 包装 `build_citation_map` + `validate_answer_citations` + `version_postcheck` + `classify_safety_verdict`。
- 用现有测试证明同一输入下 selection/fingerprint 不变。

### 第 2 步：把通用候选构建下沉到 PACE

- 将 `benchmark/pace_research/pace_eval.py:build_candidates` 的通用部分移到 `prenatal_rag/evidence/candidates.py` 或 `service/candidates.py`。
- 角色/版本/比较元数据使用 `prenatal_rag.evidence.metadata.MetadataIndex`，不要 import benchmark 的 `source_roles`。
- benchmark 只保留冻结批次的 metadata/role 规则注入。
- 知识库侧需要拥有 source role/version sidecar；不能依赖 benchmark 的开发规则。

### 第 3 步：把 ReMe 适配层移出 PACE

- HTTP/SDK/normalize → `reme_pace_adapter/client.py`。
- 编排 → `reme_pace_adapter/pipeline.py`。
- `finalize`/audit → `reme_pace_adapter/gate.py`，调用 PACE `/verify`。
- 删除 `EvidenceStoreBackend` 的正式入口；离线冻结 backend 留在 benchmark fixture。
- 一次 codemod 更新 `benchmark/pace_research/*` 的 import；不保留 `from prenatal_rag.evidence import ReMePlusPipeline` 兼容导出。

### 第 4 步：把生成/评测编排移出 PACE 核心

- `pipeline/qa_unit.py` → `benchmark/pace_research/qa_unit.py`（评测预算/Judge）或 ReMe 生成层。
- `pace_package.py` 的 `system_prompt` / `user_prompt` 移到适配层/评测层。
- 更新 `benchmark/pace_research/run_gate.py`、`pace_core02_offline.py` 中的源码哈希白名单；冻结批次如果依赖旧路径，需明确保留只读快照，不能用新路径冒充旧批次。

### 第 5 步：收口

- `evidence/__init__.py` 只导出选择/版本；`pipeline/` 移空后删除。
- 新增 import-boundary 测试：`prenatal_rag` 的模块图不得出现 `reme`、`openai`、`httpx`/`urllib` 出站客户端。
- 新增契约测试：`SearchResponse` 序列化/反序列化、`[E#]` 回指、版本/安全裁决、相同输入 fingerprint 稳定。

## 7. 验收

| 类别 | 验收条件 |
|---|---|
| 依赖 | `prenatal_rag` 可独立安装/导入，不触发 ReMe 或网络依赖 |
| 行为 | 同题、同 `EvidenceStore`、同通道配置下，`service.search` 的 items/selection/fingerprint 与旧 `parallel_recall + select_joint` 一致 |
| 引用 | `service.verify` 对每个 `[E#]` 能回指 `anchor_id → source_id → page/char → text_sha256`；越界、来源不符、哈希不符全部 fail-closed |
| 评测 | `benchmark` paired preflight 仍能 `external_requests=0` 运行；冻结批次重放不因 import 迁移改变结果 |
| 边界 | PACE 服务不读 ReMe `digest/`、不写 ReMe 记忆、不拥有会话；ReMe 不直接读 SQLite/LightRAG 投影 |

## 8. 风险与未决

1. **分面 RRF 归属**：建议查询规划归 ReMe，检索融合归 PACE；PACE `/search` 接收 `queries[]` 并内部融合。若保留 ReMe 侧重排，必须删除 PACE 侧重复实现，不能两边都做。
2. **PACE 原生候选与 ReMe 记忆合并**：ReMe 可保留自己的 memory 候选，以 `[M#]` 等独立标签呈现；若需要与 PACE 证据联合选择，放在 ReMe 适配层并 import PACE 的 `select_joint`，不要让 PACE 服务依赖 ReMe 记忆。
3. **Prompt 所有权**：PACE 返回结构化 items/coverage；生成 prompt 和答案合同归 ReMe 适配层或 benchmark。否则 PACE 仍在实质拥有生成。
4. **冻结批次**：移动 `qa_unit.py` 会改变源码哈希；历史批次必须以旧快照或更新后的白名单显式处理，不能静默重算。
5. **HTTP 传输**：先用 transport-neutral service，HTTP 适配器另议；不把 FastAPI/框架依赖塞进 PACE 核心。

## 9. 非目标

- 不把 ReMe 的 memory/索引迁进 PACE。
- 不让 PACE 写回 ReMe 的 `digest/` 或把模型答案当记忆。
- 不把 `HttpReMeBackend` 留在 PACE 再包一层 Protocol 冒充解耦。
- 不保留长期兼容 re-export；迁移完成后旧入口删除。
- 不因为拆分而改变冻结评测结果、gold 读取边界或安全门禁。

## 10. 参考

- `prenatal_rag/service/contracts.py`
- `prenatal_rag/service/search.py`
- `prenatal_rag/service/verify.py`
- `prenatal_rag/service/read.py`
- `prenatal_rag/service/http.py`
- `prenatal_rag/evidence/pace_package.py`
- `prenatal_rag/citations/backref.py`
- `prenatal_rag/postcheck/version_safety.py`
- `reme_pace_adapter/client.py`
- `reme_pace_adapter/pipeline.py`
- `reme_pace_adapter/facets.py`
- `reme_pace_adapter/gate.py`
- `reme_pace_adapter/retrieval.py`
- `reme_pace_adapter/qa.py`
- `benchmark/pace_research/qa_unit.py`
- `benchmark/pace_research/run_gate.py`
- `docs/archive/2026-11-16/reme-plus-architecture.md`

## 11. 实施记录

- PACE 新增 transport-neutral 服务层：`contracts.py`、`candidates.py`、`search.py`、`verify.py`、`read.py`；可选 stdlib HTTP 适配器 `http.py`。
- ReMe 协议、客户端、编排、分面、提示与发布门禁迁至 `reme_pace_adapter/`；`prenatal_rag` 不再导出或 import ReMe。
- `prenatal_rag/pipeline/qa_unit.py` 移至 `benchmark/pace_research/qa_unit.py`，生成/Judge/预算不再属于 PACE 核心。
- 新增 `tests/test_service_boundary.py`、`tests/test_reme_pace_adapter.py`、`tests/test_import_boundary.py`，覆盖 search/verify/read、HTTP roundtrip、run_qa、anchor provenance 和依赖方向。
- `tests/test_pace_diag_02b.py` 属于历史冻结输入审计，其 manifest 固定迁移前源码哈希；该测试不作为本次运行时边界回归门禁，避免为通过检查而改写历史产物。
- 迁移过程中 `prenatal_rag/evidence/pace_package.py` 的一次未提交 prompt 改动被回退；V13–V22 常量已按版本测试与迭代文档恢复为累计 V12 合同，但**不是历史原始逐字文本**。若需要与 v13–v22 历史运行逐字对齐，应从历史产物或备份恢复原始 prompt；当前恢复版本只保证 registry、测试与行为契约。
