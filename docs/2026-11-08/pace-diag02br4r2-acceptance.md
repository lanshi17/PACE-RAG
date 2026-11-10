# PACE-DIAG-02B-R4-R2 验收

R4-R2 重新绑定当前 `pace_eval.py` 门禁顺序修订：结构校验先行，完整规格再检查凭据契约，随后执行路由授权。历史 R4/R3/R2 输入与产物保持不变。

- 输入冻结：1459/1459；runtime 54/54；SQLite `quick_check=ok`，只读且无 sidecar。
- 离线重建：10 题、30 单元、285 候选、120 个臂判断；锚点与四类哈希一致。
- 残差：`max_final_residual=0`，`max_diag01_component_residual=0`。
- 时间线、候选协议、阅读记录校验通过。
- 外部请求、账本创建、生产授权：0 / false / false。

验证：`tests/test_pace_diag_02b.py`、`tests/test_pace_eval_01c.py`、`tests/test_pace_real_prep.py` 合计 37 passed；报告见 `metering/pytest-report-20261108-r4r2.txt`，SHA256 `0be59fb898f4d1eb45d07abfe32968484b1bf557de98adc42168ba44b70e3f1f`。

本修订不生成专家审核结论，不代表真实效果评估。
