# PACE 实验设计归档 v1–v6

2026-12-22 归档 · [文档归档索引](../README.md) · [机器可核清单](manifest.json) · 当前冻结设计 [v7](../../2026-12-22/pace-confirmatory-protocol-v7.md) · [v7 冻结记录](../../2026-12-22/v7/freeze.json)

**归档方式**　按引用索引（`index_by_reference`），保留原始日期路径、字节和版本状态。移动或改写已绑定文件会破坏复算验证。

**归档状态**　v1–v5 保留原归档标记 `archived_superseded_by_v6`。v6 标为 `archived_superseded_by_v7`，保留[v6 冻结记录](../../2026-12-21/v6/freeze.json)。v7 继承 v6 的主比较与终局判读，修订样本量模拟如何计算成功次数。归档不赋予签核、注册或执行许可。

**元数据记录**　2026-12-21 的日期归档与运行时更名、2026-12-22 的源码目录迁移更新了旧版引用与摘要。本次索引按迁移后提交 `3a621cd` 的字节核对历史文件。v6 最初的冻结提交为 `4aa52cf`，v7 冻结提交为 `14ea603`。

## 版本索引

| 版本 | 日期 | 原状态 | 方案 | 复审记录 | 机器稿 | 支持材料 |
| --- | --- | --- | --- | --- | --- | --- |
| v1 | 2026-12-18 | 技术预注册稿，未签署 | [protocol-v1](../../2026-12-18/pace-confirmatory-protocol-v1.json) | [第一至四轮](../../2026-12-20/pace-experiment-design-review.md) | [protocol-v1.json](../../2026-12-18/pace-confirmatory-protocol-v1.json) | — |
| v2 | 2026-12-20 | 送审稿，未签署 | [protocol-v2](../../2026-12-20/pace-confirmatory-protocol-v2.md) | [第一至四轮](../../2026-12-20/pace-experiment-design-review.md) | [protocol-v2.draft.json](../../2026-12-20/pace-confirmatory-protocol-v2.draft.json) | — |
| v3 | 2026-12-20 | 送审稿，未签署 | [protocol-v3](../../2026-12-20/pace-confirmatory-protocol-v3.md) | [第五至七轮](../../2026-12-20/pace-experiment-design-review-v3.md) | [protocol-v3.draft.json](../../2026-12-20/pace-confirmatory-protocol-v3.draft.json) | [v3 材料与复现](../../2026-12-20/v3/README.md) |
| v4 | 2026-12-21 | 待签核提案 | [protocol-v4](../../2026-12-21/pace-confirmatory-protocol-v4.md) | [第八至十一轮](../../2026-12-21/pace-experiment-design-review-v4.md) | [protocol-v4.draft.json](../../2026-12-21/pace-confirmatory-protocol-v4.draft.json) | [v4 操作与复现](../../2026-12-21/v4/README.md)、[第三人交接](../../2026-12-21/pace-r2-third-reader-platform-preflight.md) |
| v5 | 2026-12-21 | 未签署修改提案 | [protocol-v5](../../2026-12-21/pace-confirmatory-protocol-v5.md) | [第八至十八轮](../../2026-12-21/pace-experiment-design-review-v5.md) | [protocol-v5.draft.json](../../2026-12-21/pace-confirmatory-protocol-v5.draft.json) | [v5 复现与审计](../../2026-12-21/v5/README.md) |
| v6 | 2026-12-21 | 已冻结，未签署 | [protocol-v6](../../2026-12-21/pace-confirmatory-protocol-v6.md) | [第十九至二十一轮](../../2026-12-21/pace-experiment-design-review-v6.md) | [protocol-v6.draft.json](../../2026-12-21/pace-confirmatory-protocol-v6.draft.json) | [v6 复核与复算](../../2026-12-21/v6/README.md) |

## 当前设计

| 版本 | 状态 | 方案 | 复审记录 | 机器稿与冻结记录 |
| --- | --- | --- | --- | --- |
| v7 | 设计冻结，H2 待检验，确认性 N 未定 | [protocol-v7](../../2026-12-22/pace-confirmatory-protocol-v7.md) | [第二十二至二十四轮](../../2026-12-22/pace-experiment-design-review-v7.md) | [freeze.json](../../2026-12-22/v7/freeze.json) |

## 归档约束与复核

- [归档清单](manifest.json)保留原 51 个文件的 SHA-256，并新增 14 个 v6 文件，共 65 个历史文件。
- `python -m pytest -o addopts= -q tests/test_pace_design_archive.py` 核对清单路径、摘要和版本顺序。
- 原版本复算入口保持可用：

```sh
.venv/bin/python -m benchmark.pace_research.design_review.verify_v3
.venv/bin/python -m benchmark.pace_research.design_followup.verify_v4
.venv/bin/python -m benchmark.pace_research.design_validation.verify_v5
.venv/bin/python -m benchmark.pace_research.design_v6.verify
.venv/bin/python -m benchmark.pace_research.design_v7.verify
```

- v6 及更早回放可能需要本地输入。v7 的公开核对仅使用版本库内的材料和项目环境。恢复旧版为当前设计需要另立版本并复审。
