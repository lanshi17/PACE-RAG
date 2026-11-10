# PACE-EVAL-04 交付：v3 元数据 50 题三臂开发评估

批次：`pace-eval04-20261030-v1`。状态：**三项前置关闭；唯一批次在首个答案 Judge 连接中断处 hard_stop 并封存。64/309 请求、31/150 completed，成功计量未达成。**

## 1. 前置（A1/A2/A3）

### A1 可复现分析入口

新增 `benchmark/pace_research/pace_paired_analysis.py`（零网络）：

```sh
.venv/bin/python -m benchmark.pace_research.pace_paired_analysis \
  --units <units.json> --protocol <protocol.json> --out <new.json>
```

- 中位数改为标准样本中位数（偶数取中央两项平均）；EVAL-03 重算得 **−0.006915266**、**−0.026242997**，与原均值/区间/p/逐题分数一致。
- 更正写入新目录 `eval/pace-eval03-analysis-20261030-v2/`（`paired-analysis-v2.json`、`correction.json`），声明原 units/paired-analysis 的路径与哈希、被更正字段与理由；原批次文件未改。
- 支持 v4 协议：n_nonzero≥10 用双侧 Wilcoxon（wilcox、无连续性修正、auto），否则精确符号检验；全平局 p=1；n=0 为 null；Holm 跨两项且不缩小族大小。

### A2 v3 哈希必需性

- 在库端点 `text_sha256` 由可选改为**必需**，并与规范化全文比对；缺失/null/错类型/错哈希均拒绝。
- `basis` / `reference` 的锚点身份、span、`basis_sha256` 与引文逐字一致；若提供 `text_sha256`，必须等于依据锚点全文哈希。
- 新增反例：删 `new_side.text_sha256`、错 `basis.text_sha256`、错 reference 全文哈希；原四例继续拒绝；合法 v3 8 文件原样加载。

### A3 不可变报告与当前绑定

- 阶段报告 `pytest-report-20261030-eval04-base.txt`（727 passed，SHA256 `033efd4a…`）；本地验收绑定该报告与 **49 项**当前代码，运行 15 请求/6 completed，合法负面安全 final=0。
- 最终报告另存 `pytest-report-20261030-eval04-final.txt`（727 passed，SHA256 `df34481e…`）；已被引用的 base 报告未覆盖。
- 50 题回放 `per_question.jsonl`/`summary.json` 与 spec 冻结的 v3 基线**逐字节一致**（`5a24a0f9…`、`488f0f0f…`），150 条、版本 886+76=962、最大 8173 tokens。

## 2. 唯一批次

| 项 | 值 |
|---|---|
| 计划 / 实际请求 | 309 / **64** |
| 成功响应 | 63 |
| 错误 | 1（答案 Judge：`Server disconnected without sending a response`，`PU-L1-011\|A11\|0`） |
| completed | **31 / 150** |
| not_started | 118 |
| hard_stop | true |
| 已知折算成本 | **US$1.44507175**（63 精确、0 上界、1 未知） |
| 总费用 | null（含 1 笔未知） |

停机合规：首个异常后无新请求；已完成单元保留答案/Judge/评分；对账与封存完成；余量作废、不可重开。

## 3. 分析（v4 协议，实际完整配对 10 题）

| 对比 | 均值 | 中位数 | bootstrap 95% | 改善/变差/平 | Wilcoxon p | Holm p |
|---|---:|---:|---|---:|---:|---:|
| P−A11 | −0.031039 | −0.023088 | [−0.058559, −0.008919] | 2/8/0 | 0.019531 | **0.039063** |
| P−S_mmr | −0.030332 | −0.014765 | [−0.062714, −0.003485] | 2/8/0 | 0.105469 | 0.105469 |

10 个完整配对、40 题未完成（不计入、不填 0）。这是**不完整开发探索**：P 在本批 10 题上低于两对照，但样本小且批次中途停止，不作优越性/劣势结论，也不据此改权重。

## 4. 产物

`benchmark/results/pace_research/eval/pace-eval04-20261030-v1/`：`ledger.jsonl`、`units.json`、`units.partial.jsonl`、`reconciliation.json`、`paired-analysis.json`、`closed.json`、`manifest.json`（8 文件哈希自检一致，`3ec7a151…`）。

前置目录 `eval/pace-eval04-preflight-20261030-v1/`：`metadata-binding.json`、`local-acceptance.json`、`local-run/`、`offline/`、`manifest.json`（`3544715e…`）。

## 5. 验收表

| 验收面 | 结果 |
|---|---|
| A1 分析与更正 | **通过**：中位数 −0.006915266/−0.026242997；版本化更正 |
| A2 哈希必需性 | **通过**：四类反例拒绝；合法 v3 原样加载 |
| A3 报告与绑定 | **通过**：base/final 分离、49 项指纹、当前验收只读复验 |
| 真实成功计量 | **未通过**：64/309、31/150；首个连接中断停机 |
| 停机与封存 | **通过**：无补发、对账、封存、不可重开 |
| 分析 | **通过**：v4 协议、10 配对、Holm；明示不完整 |

## 6. 未完成

完整 50 题开发评估未达成；专家审核、真实中国原文、16-token 标定仍未完成；B/c/S 未冻结。本批不重开、不补跑。
