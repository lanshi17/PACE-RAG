# PACE-EVAL-01C 验收：固定候选接线通过，逐步写入失败停机尚有一项残留

评审日期：2026-10-29（Asia/Shanghai）。评审方只验收与发布任务；未修改实现，未执行外部模型请求。

结论：**F7 的固定候选凭据/参数/材料绑定通过；F6 响应标识残留关闭；F8 的评分/汇总异常封存通过，逐步写入失败的停机未通过。** 不将本轮整体标为无条件完成。下一任务 [PACE-LIVE-02](pace-live-02-task.md) 将唯一必要的前置修复与一次定额真实验证合并发布：先以零 API 证据关闭该分支、重新绑定验收，再在同一任务内执行固定批次，无需新增一轮任务发布。

## 1. 独立核对

- 相关回归：**684 passed in 35.58s，exit 0**，使用真实 SDK/LiteLLM 与本地 HTTP。
- **180 项文件哈希核对无不符**：本轮 manifest 的 52 项输出、46 项运行代码、测试报告、材料/cache，以及既有交付与封存材料。
- 临时目录重放 50 题：offline-plan、offline-summary、request-plan 均逐字节一致。
- 对 normal 的 6 个单元，使用保存的证据包、Judge/safety payload、评分选项，独立调用原 `score_question`，完整 final 6/6 一致。
- normal 6 个答案 Judge 的上游 request_id 均非空。
- 安全结算失败保留 `judge_safety-5`、`gpt-5`、prompt_tokens=340；5 请求后停机，其余 4 单元 not_started，与交付一致。
- 11 个门禁拒绝产物均记录目录/账本未创建。代码检查确认校验先于 `_ensure_new_dir`；评分配置与补入的公共评分依赖进入实际门禁清单。
- 评分异常的 2 请求停机、partial 原始内容与封存，以及汇总异常的独立失败记录与封存，已有可复现的本地通过证据。

独立测试命令：

```sh
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py \
  tests/test_prenatal_*.py -o addopts='' -q -p no:cacheprovider
```

## 2. 凭据与实际请求的独立复验

额外使用 `local_fixture=false`、专用环境变量和显式假 key，走与未来真实运行相同的环境变量解析分支，HTTP 仍只访问 localhost：

- 6 次请求、3 completed，全部带认证且认证摘要只有一种；未记录 Authorization 原文或用户密钥。
- 将 Judge 上限设为 128，实际捕获为 `[4096,128]×3`，与预留一致。
- 上游答案 Judge ID 为 `judge_answer-2/4/6`，正常封存。

结合 `k=1/B=512` 本地绑定产物，固定候选所需的 F7 接线判定通过。下一批运行直接调用 `run_gated` 并绑定发布规格，不依赖额外 CLI 覆盖参数。

## 3. 唯一发送前残留：逐步写入失败被吞掉

定位：`prenatal_rag/pipeline/qa_unit.py` 的 `_persist`（当前约第 527 行）。它捕获逐步留存异常，只写 notes 后继续。

独立本地注入：**仅首次 `generated` 日志写入抛 OSError，后续写入仍可用**。实测：

| 项 | 实际 |
| --- | --- |
| 模型 HTTP 请求 | 6 |
| 完成单元 | 3 |
| hard_stop | false |
| failure_record | null |
| 首单元 notes | 逐步留存失败(generated): OSError |
| 封存 | 正常结束，historical.hard_stop=false |

这种状态不满足 F8“持久化失败即停止后续发送”的要求。临时故障后最终文件恢复可写，也不能抹去已经触发的停机条件。

本轮不要求证明进程强杀或整盘损坏可恢复；只要求这个已复现的可捕获写入异常停止 Judge 和后续单元，保留内存中已取得的答案/usage/标识，生成失败记录、对账和封存。

## 4. 处置

发布 [PACE-LIVE-02](pace-live-02-task.md)，固定批次 `pace-live02-20261029-v1`。发送授权带明确前置条件：执行方只修上述留存分支，先完成本地反例与相关回归，使用修复后的指纹和报告建立本批新验收记录；全部门禁通过后，才能在同一任务内执行一次最多 6 请求、官方价折算 US$1 的真实运行。条件未满足时只交付前置失败证据，不能发送。

本轮没有创建本批运行验收记录、账本或发送请求；发布规格不是运行验收。旧批次继续封存，M8 不作前置，B/c/S 不冻结。真实成功计量与效果优越性尚未证明。

完整机器证据：[pace-eval01c-review-evidence.json](pace-eval01c-review-evidence.json)。
