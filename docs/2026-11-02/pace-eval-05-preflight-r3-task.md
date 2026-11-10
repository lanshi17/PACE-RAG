# PACE-EVAL-05-PREFLIGHT-R3：四项拒绝契约收口

状态：已发布。DSH现有单任务实现，Codex独立验收。先读R2独立review/evidence与持久档案 `benchmark/results/pace_research/eval/pace-eval05-preflight-r2-review-20261102-v1/`，其r2-source为送审版本。只改eval05_preflight.py/test及必要新独立离线依赖；54生产runtime及已验收诊断代码不改。新输出 `benchmark/results/pace_research/eval/pace-eval05-preflight-r3-20261102-v1/`、说明 `docs/2026-11-02/pace-eval-05-preflight-r3-delivery.md`，实际绑定本轮inputs/release，旧产物/说明/失败报告/探针不改。

R2已有实质通过：只读接缝与父子保护、1947冻结/54生产、150完整消息估算与600哈希、70历史重建/69差−6/1未知、安全分母0、6门禁schema、块累计/非法金额保留/超预留actual足额入账。保留这些实现，不扩展生产能力、不调权重配置。

仅收口下列四项：

1. **最终校验失败必须失败且不写有效输出**。R2档案late-failure.py在真实bound_schedule后改input=0，明确schedule_ok=false但return0、写27文件、readiness计划pass。修run在out.mkdir前统一检查最终schema/schedule/gate/offline/simulation/历史重建等本任务应通过的条件；生产readonly/协调/local15的允许blocked不算致命。失败非零且输出目录不存在（或只有明确失败证据，无有效执行包；优先零输出）。readiness/blocked_count从实际状态计算，不写死pass。用有效输入加晚期故障注入验证调度失败及至少另一项最终校验失败；确保未注入的正常包通过。CLI坏协议/目录冲突原契约保留。
2. **计划完整身份/字段契约**。schedule_errors自身先对冻结protocol身份校验，不依赖调用方先spec_errors；R2档案完整protocol+计划+输入hash映射一致改题仍被放过。验证全部unit身份与generate_step/judge_step/safety_step/is_safety，全部step身份、顶层output_cap_tokens及其binding cap/状态一致；整数严格排bool/float。R2的top-level output cap=1、unit.generate_step=WRONG必须拒绝。正向从真正绑定后的计划通过，不能全拒绝来替代检查；保留此前kind/前置/块序/改题/错误binding等反例。
3. **规格剩余固定字段/类型**。selection_config_version必须与冻结生成/参考配置一致，总/每块都校验；n_questions/n_safety/n_units/order等声明为整数的字段逐一严格type(int)，排除同值float/bool，特别B1 n_safety=false。总/块的授权状态、模型/端点/价格/metadata等已通过项保留。对总+块独立替换字段测试，不能嵌套共享引用掩盖漏验。
4. **非法handle/重复结算后硬停**。两者必须halt并锁止当前/下一块，金额仍可复算；不是只抛SimulationError让调用者还能继续reserve。保留invalid amount原pending、over_reservation已知actual、未知不回收等正确状态。新增两类失败后在当前块/后续块reserve都拒绝的反例，事件与costs保存真实结果。

继续仅相关模块测试，项目.venv与本地缓存，硬外网guard、原库SQLite URI mode=ro/query_only；原EvidenceStore构造/DDL、权限/锁/旁文件操作均禁止。保护CLI与子进程并保存审计/跟踪。实际报告退出码/path/hash/代码与本轮inputs/release一致，最终manifest自检且所有冻结输入匹配。

同步短测试命令优先（已知相关套件约20秒），避免固定sleep150–200秒；后台任务可用job_output/完成通知。交付后退出由Codex验收。

PACE生产/嵌入/探针/生产批次0、无旧批次重开补跑、无commit/push。生产readonly/协调/local15继续blocked；20USD仅候选未授权；16-token仍估算，B/c/S未冻结。DSH助手推理继续沿用授权路由。
