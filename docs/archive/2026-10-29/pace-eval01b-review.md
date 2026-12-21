# PACE-EVAL-01B 验收：核心修复通过，真实入口未放行

评审日期：2026-10-29（Asia/Shanghai）。评审方仅验收与发布任务；未改实现，零外部模型请求，未发布付费 batch_id。

结论：**F3 关闭；F6 原停机反例关闭，响应标识留存仍有残留；真实运行准备未通过。** 新发现的实际凭据/规格绑定与异常封存问题须在付费运行前修复。下一项为 [PACE-EVAL-01C](pace-eval-01c-task.md)，不重做已通过的选择算法、完整评分或官方价公式。

## 1. 已独立核对的通过项

- 独立回归：**670 passed in 28.43s，exit 0**。测试范围与前轮一致，新增用例一并纳入，使用本地 HTTP。
- 共 118 项文件哈希核对无不符，包含交付 manifest 的 45 项输出、40 项代码、测试报告、材料/cache 与历史产物。声明的 40 项清单确已进入运行门禁。
- 临时目录重放全部 50 题，`offline-plan.jsonl`、`offline-summary.json`、`request-plan.json` 均与交付逐字节相同。
- 对 normal 的 6 个单元，用当前证据包、既有 `supported_statements` 和保存的 Judge/safety payload **直接调用原 `score_question`**，6/6 完整 final 一致。A11/L4 合法负面安全判定的 final=0，仍为质量结果。
- 空 Judge payload 拒绝、生成/答案 Judge 结算失败停机、超预留停机、首个 L4 的非法 verdict 停机，原反例已有通过证据。没有否定这些修复。
- 历史封存账本、LIVE-01 封存、官方价 v2 对账、CORE-01/CORE-02/EVAL-01A 既有产物核对未变。本次 `benchmark/qa/judge.py` 有实现变化，已纳入新指纹；旧 18 项验收不再适用于新入口。

独立测试命令：

```sh
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py \
  tests/test_prenatal_*.py -o addopts='' -q -p no:cacheprovider
```

## 2. F7：通过验收的配置没有完整控制实际运行

### 2.1 真实生成仍使用固定 stub 凭据

定位：`benchmark/pace_research/pace_eval.py:738`、`:1022`、`:1093`。

`_generate_callback` 无条件执行 `build_client(..., api_key="local-stub-key")`，`run_gated` 也复用它。真实路径还在未配置环境变量时填入 stub key。

独立实验仅使用本地 HTTP 与显式假凭据：为生成/Judge 配置同一个测试 key，捕获 Authorization 后只保存相等性布尔值。结果 3 次生成均使用固定 stub key，3 次 Judge 均使用配置的假 key。**配置真实 key 也不会改变生成的当前实现路径。** 未读取、保存或输出用户密钥。

这使本地正向通过不能证明未来批次使用了指定的同一 key/路由。必须取消真实路径的测试凭据默认值，缺凭据在发送前拒绝。

### 2.2 同一份 spec 和验收记录可共同声明错误的实际边界

定位：`pace_eval.py:1066`、`:1085`、`:1096`，`run_gate.py:149`。

建立专用本地测试规格及其匹配验收记录：`k=1`、`B=512`、`repeats=2`、`judge_max_output_tokens=128`、`planned_requests=6`。全部代码/材料/报告哈希均匹配，门禁通过，最终 6 请求、3 completed、无 hard_stop。

实际捕获与结果：

| 声明 | 实际 |
| --- | --- |
| k=1、B=512 | P 选中 7 块、8172 tokens；两对照各 4 块、7956 tokens |
| Judge 输出上限 128 | 预留记录为 128，HTTP 请求体仍为 4096 |
| repeats=2 | 只执行 repeat=0；门禁请求数公式也未计 repeats |

选择仍使用模块常量；Judge 构造未传 spec 的输出上限。**本例没有远程请求或真实费用**，证明“记录与 spec 相等”尚不能证明实际参数受该 spec 约束。可直接拒绝不支持的非固定规格，无需增加更多模型/重复次数功能。

### 2.3 门禁顺序与依赖绑定尚有遗漏

`run_gated` 在 `verify_run_gate` 前调用 `_ensure_new_dir`。独立执行缺验收记录场景后，输出目录已存在，账本未创建、请求为 0；不符合原任务“校验通过后再创建运行目录”。

评分实际依赖的 `benchmark/common/answers.py`、`benchmark/common/scoring_options.py`、公共导出与 `benchmark/qa/schema.py` 不在 40 项清单；`benchmark/qa/dataset/scoring_config.yaml` 也未列入材料绑定。现有 `snapshot` 参数传入运行，但材料校验固定读取默认 snapshot 路径。后两项为代码检查发现的绑定缺口，不冒充请求级实验。

## 3. F8：意外异常跳过答案落盘与封存

定位：`pace_eval.py:1114`、`:1136`、`:1140`、`:1174`。

`run_gated` 仅在循环正常退出后封存和写 `units.json`，finally 只关闭 EvidenceStore。

独立本地实验：在首个单元的生成和答案 Judge 成功后，令完整评分函数抛出 `RuntimeError`。结果：

- 已有 2 次 HTTP 请求、2 笔预留、2 笔成功结算。
- 异常向外抛出；未写 `units.json`、没有 `.closed.json`。
- 目录只剩账本与 manifest；已生成答案和 Judge payload 未持久留存。

这不是对本地 stub 分数的效果评估，而是受控的运行故障实验。需要在后检/评分等可失败步骤前保存已取得的响应，并保证意外异常也执行停止、对账和封存。

## 4. F6 的两个标识留存残留

- `judge_adapter.py:149` 先通过 `_usage_payload` 丢弃 request_id，随后又从处理后的 usage 读取 request_id。既有 `judge_answer` 把成功 request ID 放在原 usage 中；交付 normal 的 **6/6 答案 Judge request_id 均为 null**，独立本地 gated 捕获也重现。应从原始响应结果提取后再归一化。
- `qa_unit.py:852` 的安全结算失败分支未向 `_make` 传已构造的 `safety_meta`。独立注入安全账本写入失败，正确停机为 `safety_settlement_failed`，但 `safety_judge=null`，已知 request ID/response model 丢失；failure list 只留下 usage。这不影响已通过的非法安全 verdict 分支判定，但尚不满足所有失败分支保留响应证据。

## 5. 处置

发布零 API 的 [PACE-EVAL-01C](pace-eval-01c-task.md)，限于真实凭据/参数/依赖绑定、响应标识和异常留存封存。固定候选仍是一题三臂、6 请求、gpt-5/Responses/4096、官方价折算 US$1；不扩展实验，不等待服务方。

任务通过后再发布新的真实 batch_id。当前无新付费批次；旧批次继续封存，B/c/S 不冻结，真实成功计量与效果结论保持未验证。

机器证据：[pace-eval01b-review-evidence.json](pace-eval01b-review-evidence.json)。测试和临时 HTTP 实验均未改交付文件或实现。
