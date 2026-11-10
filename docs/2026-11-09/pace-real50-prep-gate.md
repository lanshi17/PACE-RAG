# PACE 真实 50 题开发评估准备材料（2026-11-09）

- 候选目录：`benchmark/results/pace_research/runtime/pace-real50-prep-20261109-v1`
- 状态：`BLOCKED_PENDING_INDEPENDENT_GATE`
- 模型请求：0（本轮未调用 generate/judge/embedding/production API）
- 生产授权：false；执行：false；reviewer release：未登记

## 固定请求计划与预算

| Block | 题数 | arms | planned requests | safety judge | block cap (USD) |
|---|---:|---|---:|---:|---:|
| B1 | 10 | P/A11/S_mmr | 60 | 0 | 3.883495 |
| B2 | 10 | P/A11/S_mmr | 60 | 0 | 3.883495 |
| B3 | 10 | P/A11/S_mmr | 60 | 0 | 3.883495 |
| B4 | 10 | P/A11/S_mmr | 60 | 0 | 3.883495 |
| B5 | 10 | P/A11/S_mmr | 69 | 9 | 4.466019 |

全局：309 requests；$20.000000 cap（候选 block cap 合计 $19.999999，cap 不是授权）。每题 3 arms、每 arm generate + judge_answer；B5 的 3 个 L4 安全题各增加 judge_safety。

## 独立门禁结果

- 结构字段：通过（50 unique questions、B1–B5、309、P/A11/S_mmr、k=16、MMR λ=0.7、token budget=8192、max_per_source=2、重复=1）。
- 只读 bundle：未通过，原因：`ModuleNotFoundError: No module named 'dotenv'`。
- 凭据：PACE_REAL_GENERATE_KEY、PACE_REAL_JUDGE_KEY、RAG_API_KEY、JUDGE_API_KEY、OPENAI_API_KEY 均未设置（仅核对存在性，未读取或输出值）。
- 路由：DNS 解析到 `['40.160.33.47']`；GET `https://linxi.chat/v1` 返回 `404`，仅作路由可达性检查，未调用模型 endpoint。
- 门禁结论：阻断；在依赖补齐、独立 bundle 验收和 reviewer release 登记前，不得运行 `real_cli run`。
