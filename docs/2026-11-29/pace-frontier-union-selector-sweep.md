# Protected-union selector 候选池扫掠

在 PRE holdout 已冻结的 baseline/corrective anchor ID 上，使用真实 PACE `build_joint_candidates + select_joint`，固定 `k=16`、token budget `8192`、guideline role 和 reserve 约束，扫掠 union candidate pool 上限。

| 候选池上限 | proxy mean Δ | 胜/平/负 | 平均 token |
|---:|---:|---:|---:|
| 8 | +0.0123 | 4/7/1 | 7782.9 |
| **12** | **+0.0174** | **5/6/1** | **7865.6** |
| 16 | +0.0174 | 5/6/1 | 7865.6 |

结果文件：[pace-frontier-union-selector-sweep.json](pace-frontier-union-selector-sweep.json)。

后续答案级评测固定使用 union limit 12；本轮仍是 gold 后验 proxy，不修改生产默认，不宣称医学质量或安全收益。
