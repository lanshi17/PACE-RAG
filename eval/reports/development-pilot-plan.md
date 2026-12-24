# PACE-RAG 开发族试标计划（v7 冻结设计）

- 日期：2026-12-23
- 状态：**blocked_missing_gates**
- 可执行：**False**；外部请求：**0**
- 范围：`v7_development_pilot_plan_only_no_model_or_network_calls`
- 阻塞原因：no approved gold rubric and no clinical signoff for the 7 remaining eligible development families; GA-01 and CE-02 are excluded as confirmed reuse

## 容量与排程

| 项目 | 当前值 |
| --- | ---: |
| 合格开发族 | 7 |
| 题数 | 21 |
| P/S 配对数 | 63 |
| 排定槽数 | 126 |
| 最多生成调用（含一次纠正） | 252 |
| 最多答案初评 | 252 |
| 最多仲裁 | 126 |
| 源连通组 | 6 |

## 合格族与排除项

| 开发族 | 任务 | 题数 |
| --- | --- | ---: |
| `R2-DEV-GA-02` | GA | 3 |
| `R2-DEV-PM-01` | PM | 3 |
| `R2-DEV-PM-02` | PM | 3 |
| `R2-DEV-UN-01` | UN | 3 |
| `R2-DEV-UN-02` | UN | 3 |
| `R2-DEV-VC-01` | VC | 3 |
| `R2-DEV-CE-01` | CE | 3 |

- 排除 `R2-DEV-CE-02`：excluded_confirmed_reuse（复用 `PU-L1-019`）
- 排除 `R2-DEV-GA-01`：excluded_confirmed_reuse（复用 `PU-L4-004`）
- 占位 `R2-DEV-VC-02`：blocked_missing_bilateral_sources（0 变体）

## 执行门

| 门 | 值 |
| --- | --- |
| 预检快照就绪（冻结值） | False |
| 签核 Gate 就绪 | False |
| 临床签核 | False |
| 已批准 gold 题数 / 要求 | 0 / 21 |
| 隐藏确认执行允许 | False |
| 可进入执行 | **False** |

## 签核 Gate 读取

- Gold 文件：`eval/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v1.json`（存在：False）
- 签核文件：`eval/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_signoff_v1.json`（存在：False）
- 绑定题集 SHA-256：`983a93f01e3fd5c2fd9ca60673e1590b3f89ec01614a882de824e5918523c33a`
- Gold 文件 SHA-256：`None`
- 签核文件 SHA-256：`None`

所有排定槽按既定 P/S 顺序保留；当前计划仅用于检查容量、工时与门控，不会调用模型、生成答案或推断 gold。
