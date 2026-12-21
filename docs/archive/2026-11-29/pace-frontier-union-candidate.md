# Protected baseline + corrective union 候选

PRE holdout 固定门限 `<0.15` 的直接替换策略没有收益（整体 Δ -0.0003）。因此对已经冻结的 baseline 与 corrective 候选做了一个后验诊断：保留 baseline，并将 corrective 候选按 anchor 去重后并入，再截断到候选上限。

| union 上限 | 平均 proxy Δ | 胜/平/负 |
|---:|---:|---:|
| 8 | +0.0192 | 4/8/0 |
| 12 | +0.0311 | 6/6/0 |

机器结果：[pace-frontier-union-candidate.json](pace-frontier-union-candidate.json)。

该结果不等同于生产收益：当前 union 诊断尚未执行 token 预算、来源多样性和 evidence role 选择，也是在 holdout gold 后做的后验分析。下一步应把 union 作为 gold-blind 候选池交给现有 `select_joint`，再用新的固定题集验证；不得直接替换生产上下文。
