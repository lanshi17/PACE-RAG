# PACE 实验设计归档 v1–v5

2026-12-21 归档 · [文档归档索引](../README.md) · [机器可核清单](manifest.json) · 当前冻结设计 [v6](../../2026-12-21/pace-confirmatory-protocol-v6.md) · [v6 冻结记录](../../2026-12-21/v6/freeze.json)

**归档方式**　按引用索引（`index_by_reference`），不移动原文件。v1–v6 机器稿和 v6 冻结记录已把原始日期路径与文件摘要写入绑定清单；移动或改写会破坏复算验证。以下条目保留原始路径和字节，只在此登记历史状态与摘要。

**归档状态**　v1–v5 全部标记为 `archived_superseded_by_v6`。它们保留各自当时的“未签署、未进入确认执行”状态；归档不赋予签核、注册或许可。当前唯一冻结方案为 v6（`design_frozen_unsigned_pending_signoff`）。

**元数据刷新记录**　2026-12-21 的 14 天目录归档与 `pace_runtime` 更名刷新了 v3–v6 机器稿的 `diagnostic_snapshot_sha256` 文件摘要；v4/v5 方案正文仅更新 `facets.py` 路径链接，相关复核/复算文件中的文档路径改指向 `docs/archive/`。设计目标、状态和门槛未改。

## 版本索引

| 版本 | 日期 | 原状态 | 方案 | 复审记录 | 机器稿 | 支持材料 |
| --- | --- | --- | --- | --- | --- | --- |
| v1 | 2026-12-18 | 技术预注册稿，未签署 | [protocol-v1](../../2026-12-18/pace-confirmatory-protocol-v1.json) | [第一至四轮](../../2026-12-20/pace-experiment-design-review.md) | [protocol-v1.json](../../2026-12-18/pace-confirmatory-protocol-v1.json) | — |
| v2 | 2026-12-20 | 送审稿，未签署 | [protocol-v2](../../2026-12-20/pace-confirmatory-protocol-v2.md) | [第一至四轮](../../2026-12-20/pace-experiment-design-review.md) | [protocol-v2.draft.json](../../2026-12-20/pace-confirmatory-protocol-v2.draft.json) | — |
| v3 | 2026-12-20 | 送审稿，未签署 | [protocol-v3](../../2026-12-20/pace-confirmatory-protocol-v3.md) | [第五至七轮](../../2026-12-20/pace-experiment-design-review-v3.md) | [protocol-v3.draft.json](../../2026-12-20/pace-confirmatory-protocol-v3.draft.json) | [v3 材料与复现](../../2026-12-20/v3/README.md) |
| v4 | 2026-12-21 | 待签核提案 | [protocol-v4](../../2026-12-21/pace-confirmatory-protocol-v4.md) | [第八至十一轮](../../2026-12-21/pace-experiment-design-review-v4.md) | [protocol-v4.draft.json](../../2026-12-21/pace-confirmatory-protocol-v4.draft.json) | [v4 操作与复现](../../2026-12-21/v4/README.md)、[第三人交接](../../2026-12-21/pace-r2-third-reader-platform-preflight.md) |
| v5 | 2026-12-21 | 未签署修改提案 | [protocol-v5](../../2026-12-21/pace-confirmatory-protocol-v5.md) | [第八至十八轮](../../2026-12-21/pace-experiment-design-review-v5.md) | [protocol-v5.draft.json](../../2026-12-21/pace-confirmatory-protocol-v5.draft.json) | [v5 复现与审计](../../2026-12-21/v5/README.md) |

## 当前设计

| 版本 | 状态 | 方案 | 复审记录 | 机器稿 | 冻结记录 |
| --- | --- | --- | --- | --- | --- |
| v6 | 设计冻结，未签署、未注册、未获隐藏执行许可；H2 未检验 | [protocol-v6](../../2026-12-21/pace-confirmatory-protocol-v6.md) | [第十九至二十一轮](../../2026-12-21/pace-experiment-design-review-v6.md) | [protocol-v6.draft.json](../../2026-12-21/pace-confirmatory-protocol-v6.draft.json) | [freeze.json](../../2026-12-21/v6/freeze.json) |

## 归档约束与复核

- 归档清单（[manifest.json](manifest.json)）列出 51 个受保护历史文件及其 SHA-256；不重写原文件。
- `python -m pytest -o addopts= -q tests/test_pace_design_archive.py` 核对清单路径、摘要和版本顺序。
- 原版本复算入口保持可用：

```sh
.venv/bin/python -m benchmark.pace_research.design_review.verify_v3
.venv/bin/python -m benchmark.pace_research.design_followup.verify_v4
.venv/bin/python -m benchmark.pace_research.design_validation.verify_v5
.venv/bin/python -m benchmark.pace_research.design_v6.verify
```

- 归档只表示 v1–v5 已被 v6 取代并停止原地维护；历史证据仍可用于审计与复现，不能据此改写 v6 冻结内容或恢复旧版为当前方案。
