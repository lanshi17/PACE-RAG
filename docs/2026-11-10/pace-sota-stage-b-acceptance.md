# 阶段 B 验收记录

- 配置：`benchmark/config/stage_b/pace-sota-stage-b-v1.json`
- 结果：`benchmark/results/pace_research/stage_b/pace-sota-b-01-offline-20261110-v1.json`
- 汇总：`benchmark/results/pace_research/stage_b/summary.json`
- 测试：`tests/test_stage_b_selection.py` 与 `tests/test_pace_mmr.py`
- 网络/模型/嵌入请求：0
- 基线及历史产物：未修改

验收命令：

```text
pytest -q tests/test_stage_b_selection.py tests/test_pace_mmr.py
python benchmark/pace_research/run_stage_b.py
```

验收结论：通过离线可复现性、预算约束、命题覆盖、价值拆分和 hard-negative 结构检查。结果只支持继续设计隐藏集评测，不支持质量优越性或生产发布结论。
