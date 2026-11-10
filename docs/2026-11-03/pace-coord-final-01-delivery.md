# PACE-COORD-FINAL-01 交付说明

状态：**当前代码本地最终闭环已完成，等待 Codex 独立验收。** 本地 loopback stub 结果不证明真实效果/临床正确性；不宣称父目标或生产完成。零生产生成/Judge/嵌入/探针/付费，无 commit/push。

## 1. 当前代码与回归

- 本轮仅修改 `coord01_local.py` 的报告/验证/故障驱动；`run_gate.py` 未改；账本、coordinator、pace_eval 与冻结测试保持。
- 当前代码指纹 56 文件；`current-code.json` 绑定。
- 28 项（原 22 账本 + 6 集成）当前代码 **28 passed / exit 0**；small/full/faults 均由当前 driver 运行并绑定。

## 2. small 与 full

- small：PU-L1-001 + PU-L4-001，实际 **15 HTTP / 6 completed**，15 双预留/双结算，两块+全局正常封存。
- full：五块 60/60/60/60/69，50 题，**309 HTTP / 150 completed**，309 双预留/双结算，五块+全局封存。
- 600 生成 canonical 摘要对照固定只读基线 **600/600**；统一 Holm paired **50 对 / 0 排除**。
- 309 逐笔 `full/messages-check.json`：150 生成 + 150 答案 Judge + 9 安全 Judge；Judge 按冻结题目/gold/答案/包上下文或 flags 用 `build_judge_messages`/`build_safety_messages` 重建，逐条核对 body system/user、canonical、global handle、local seq、双账本、request_key、远端 id、request/response model、endpoint、usage、exact/upper。`ok=true`，0 mismatch。
- 309 settle 的 request_model/remote id/response_model/endpoint 空值均为 0。

## 3. 故障矩阵

18 个独立场景（生成 429/断连、答案与安全 Judge 解析/usage、未知 usage、超预留、全局/块 cap、global/local reserve/settle IO、评分、partial、report、两块 429），每个 **两合法块**：

- 首异常立即 halt，当前块异常封存；B2 `not_started`、无 block 目录/ledger/HTTP；
- 原始 `http-capture.json`、`scenario.json`（含 spec/acceptance hash）、`units.partial.jsonl`、failure-record、两账本、`coord-closed.json` 全部归档在 `failure-*/`；
- 保留 pending/unknown、答案/payload/usage/来源三态；next reserve 由 R2/R3 契约拒绝。

## 4. 守卫/冻结

- 原库只读、仅 loopback；`logs/driver.strace` 原库 O_RDONLY、无非 loopback。
- 6065 冻结项核对，授权仅 `coord01_local.py`；账本 `840f76dd…`、coordinator、pace_eval、run_gate、原测试均未改。
- 原库 SHA256、26 文本、协议/metadata/cache/policy/价表/评分/Judge 未变；历史失败/探针/交付未改。

## 5. 待批准候选（未执行）

`proposed/real-50-candidate.json`：PROPOSED 五块 60/60/60/60/69、309 请求、US$20 候选；**未建生产 ledger/claim、未发送请求**。`proposed/external-dependencies.md` 列中国原文、专家、16-token、B/c/S、生产凭据、M8 账单未知等外部依赖。官方价折算不是服务实际账单；US$20 不是支出授权。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-final01-20261103-v1/`：prerequisite、current-code、small、failure-*/、full、proposed、logs、manifest、report。

## 7. 未完成/边界

真实 50 题付费评估、临床原文/专家审核、16-token 实测、B/c/S 冻结、效果/临床正确性未完成；`production_ready=false`。
