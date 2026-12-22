# v5 实验设计复现与审计

v5 是未签署的研究设计草案。项目 59 初读已技术封存，项目 60 仲裁任务已发布。最近只读 SQL 状态为 2026-12-21 08:03:40 UTC，共 9 题，0 提交、0 取消、0 预测、0 完成、0 草稿。此仓库不含私有评审原文、盲码映射、身份资料或任何答案。

## 结论

v5 目前没有通过实验设计复审。H2 未支持，确认性 N 未定，隐藏题为 0，临床与统计签核均未取得。离线回放停在答案生成之前，非医学评分控制不验证临床量表。新排程是建议，尚未签署。

## 归档材料

| 文件 | 用途 | 证据范围 |
| --- | --- | --- |
| `initial-lock.json`、`expert-audit.json` | 项目 59 初判锁和结构性审计摘要 | 不生成临床 gold，559 个位置待人工回接 |
| `arbitration-upload.json` | 项目 60 上传回执摘要 | 只证明发布时任务配置，不证明提交完成 |
| `dual-replay.json`、`census.json` | 两套编码器的开发回放和候选库存 | 暴露开发数据，不含答案 |
| `mechanism.json`、`mechanism-plan.md` | 选择和重排交叉对照 | 机制探索，不生成答案 |
| `scoring-controls.json` | 非医学评分控制 | 无临床有效性结论 |
| `dependence.json`、`source-dependence-plan.md` | 来源连通反例与独立抽样约束 | 合成结果不能估计隐藏来源依赖 |
| `time-audit.json`、`time-plan.md`、`index-effects.json`、`index-plan.md` | PDF 元数据与完整索引子集敏感性 | 首页卷期年不等于实际公开/生效时间 |
| `schedule-audit.json`、`schedule-plan.md` | 波次完全混杂问题与未来排程草案 | 合成日程结构检查，不验证真实服务漂移 |
| `pace-confirmatory-protocol-v5.draft.json` | v5 的机器可核对约束 | 未签署，不是运行许可 |

## 复核命令

在项目根目录运行轻量核查。

```sh
.venv/bin/python -m benchmark.pace_research.design_validation.verify_v5
```

该核查验证 v4/v5 文档和绑定哈希、初读摘要、上传回执、模拟边界及排程。它不连接标注平台，也不检查平台的当前提交数量。

完成全部本地开发回放可运行。

```sh
OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 \
PYTHONDONTWRITEBYTECODE=1 LITELLM_LOCAL_MODEL_COST_MAP=True \
TIKTOKEN_CACHE_DIR="$PWD/eval/benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/runtime/tiktoken-cache" \
.venv/bin/python -m benchmark.pace_research.design_validation.verify_v5 --full
```

此选项会重放历史 v3/v4 与 v5 离线分析，可能耗时数分钟。它不发送题目、不调用生成模型、不向标注平台写入数据。

如需在受控本机核对私有原件，显式给出保管目录。输出只包含核对计数和布尔状态。

```sh
.venv/bin/python -m benchmark.pace_research.design_validation.verify_v5 \
  --custody /home/yangzs/.local/share/pace-r2-custody/project59-20261221T040953Z
```

私有目录及原始文件不得复制进仓库、提交版本控制或贴入聊天。该核查只检查本地绑定与格式。临床解释和量表签核由预定的人类复核流程完成。

## 固定边界

- 不编辑或覆盖 v3/v4 冻结材料。
- 公开 JSON 仅保存脱敏汇总、散列和测试记录。
- 不把平台写入时间用作人工工时。
- 不由评分脚本、模型或仲裁结构自动创建金标准。
- 项目 60 新提交须在受控目录另存原始导出，并追加新的时间戳和锁摘要。不能覆盖本次 0 提交状态快照。
- 只有完整人类复核、来源独立性、样本可行性、成本、运行环境和专业签核全部具备后，才可另立签署版和确认试验。
