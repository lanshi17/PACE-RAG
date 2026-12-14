# Union 路由信号扫掠

在 PRE holdout 冻结的 baseline/corrective 结果上，比较三种 gold-blind 路由信号；触发后才将 corrective-only anchor 并入候选池，随后统一交给 PACE `select_joint`（`k=16`、8192 token、guideline role）。

| 路由 | union 上限 | 触发题数 | proxy mean Δ | 胜/平/负 |
|---|---:|---:|---:|---:|
| agreement-only (`<0.15`) | 8 | 9 | +0.0100 | 3/8/1 |
| agreement-only (`<0.15`) | 12 | 9 | +0.0077 | 3/8/1 |
| coverage-gap-only | 8 | 7 | +0.0123 | 4/7/1 |
| **coverage-gap-only** | **12** | **7** | **+0.0174** | **5/6/1** |
| agreement OR coverage gap | 12 | 11 | +0.0174 | 5/6/1 |

机器结果：[pace-frontier-union-selector-sweep-v2.json](pace-frontier-union-selector-sweep-v2.json)。

coverage-gap 信号只使用 baseline 文本与 deterministic planned facets 的词面缺口，不读取 gold，不代表语义支持。coverage-gap-only/limit-12 作为下一轮答案级评测候选；本轮仍不改生产逻辑。
