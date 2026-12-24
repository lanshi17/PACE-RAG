# 文档归档索引

本仓库的历史研究证据按日期目录保存，并由各版本机器稿的 SHA-256 清单绑定。`docs/` 顶层仅保留最近 14 天的日期目录。本次窗口为 2026-12-10 至 2026-12-23，更早的 52 个日期目录已移入 `docs/archive/YYYY-MM-DD/`。设计版本 v1–v6 按引用归档，保留原路径并登记摘要。

## 归档入口

- [PACE 实验设计历史版本 v1–v6](pace-design/README.md)
- [机器可核清单](pace-design/manifest.json)
- 日期目录归档：`docs/archive/2026-08-09/` 至 `docs/archive/2026-12-03/`（共 52 个），文件内容保持原样；根 README 等索引中的链接已改指向这里。

当前冻结设计为 [v7](../2026-12-22/pace-confirmatory-protocol-v7.md)，详见[复审记录](../2026-12-22/pace-experiment-design-review-v7.md)与[冻结清单](../2026-12-22/v7/freeze.json)。

## 约束

- 归档版本只读；不得原地修改或覆盖。
- 需要变更协议时另立新版本并重新复核。
- 归档清单记录每个归档文件的 SHA-256，可用测试或脚本复核。
