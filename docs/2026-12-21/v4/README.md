# v4 内部交接和离线核查

[方案](../pace-confirmatory-protocol-v4.md) · [第八至十一轮记录](../pace-experiment-design-review-v4.md) · [机器稿](../pace-confirmatory-protocol-v4.draft.json) · [项目 59 回执](../pace-r2-third-reader-upload.json)

## 1　保管者与第三人

**勿向初读专家转发本页。** 只发本批直达路径 `/projects/59/data?labeling=1` 及获准阅读的 8 份原始 PDF。工作机已备好 `tmp/pace-r2-project-59-sources.zip`，只供获准内部人员使用。文件名按 DOI 把斜线换成下划线。原文包未上传到平台，未纳入版本库。项目 59 已完成任务上传，勿再次导入。

按[交接手册](../pace-r2-third-reader-platform-preflight.md)收回完整原始 JSON。专家完成后退出，保管者换密并导出。检查是否接触旧意见、回改、待核项目、来源与资质，原件与锁件独立保管。若出现停止声明或身份交接不清，先保留原件，暂停整批。换密记录、联系方式、原始导出、明文意见和私有映射均留在受控环境。不要在聊天、命令行或版本库写入登录凭据。

后续命令从仓库根目录执行。CUSTODY 由保管者指定到隔离的私有目录。初读命令只执行一次，手册中已有同一操作，若已完成请沿用原锁件。

```sh
umask 077
.venv/bin/python -m benchmark.qa.label_studio_review export --kind r2-third-initial \
  --export-json "${CUSTODY:?}/full.json" --receipt docs/2026-12-21/pace-r2-third-reader-upload.json \
  --output "${CUSTODY:?}/initial.json"
```

## 2　整批锁定后再开仲裁

保管者在私有记录中核实上述交接、独立性、已换密、原件和初判清单，再使用下方参数确认核查完成。程序重算原始导出并与两个锁件逐字节比对。原始意见和专家自由文本由保管者另核是否含身份或其他不应展示的信息。有异常保留原件，暂停分派并另行处理。不得用测试导出代替真实初判。

```sh
.venv/bin/python -m benchmark.pace_research.design_followup.reconcile \
  --raw "${CUSTODY:?}/full.json" --initial "${CUSTODY:?}/initial.json" \
  --manifest "${CUSTODY:?}/initial.lock-manifest.json" --output "${CUSTODY:?}/second" \
  --handover-reviewed
```

- 在一个新私有目录生成 9 组仲裁任务、表单及私有映射。甲乙在组内固定，组间交替，顺序只生成一次并封存，不反复择序。每组三题附本人的初判和两份临床原审。四类列表共 449 个位置，另含适用性枚举。耗时、人员信息、派生关系、相似度和来源系统均不作为临床意见展示。派生意见在单独的语义审核阶段使用。
- 只将 `form.xml` 和 `tasks.json` 用于全新内部项目。关闭跳过、空提交和预测展示，一题一份标注。禁止使用 37、39、59 或旧项目。保管者检查表单、身份线索和完整任务内容。保管者专用的 `custodian-only.json` 含人员顺序映射，不得导入或转发。仅生成文件不会创建项目。当前未发布此批。
- 在分派前导出全部空白任务 JSON 至 `second-blank.json`，人工核实项目配置并绑定。确认保管者掌握任务清单指纹。只向指定仲裁人提供新入口及已核原文。仲裁人不必重新登录旧项目。

```sh
.venv/bin/python -m benchmark.pace_research.design_followup.return_review bind \
  --directory "${CUSTODY:?}/second" --initial "${CUSTODY:?}/initial.json" \
  --manifest "${CUSTODY:?}/initial.lock-manifest.json" --raw "${CUSTODY:?}/second-blank.json" \
  --receipt "${CUSTODY:?}/second-receipt.json"
```

整批仲裁完成后再次按原流程换密、导出、封存。保管者核对早期接触、异常和回改记录。已有登录时间不足以证明专家独立。

```sh
.venv/bin/python -m benchmark.pace_research.design_followup.return_review collect \
  --directory "${CUSTODY:?}/second" --initial "${CUSTODY:?}/initial.json" \
  --manifest "${CUSTODY:?}/initial.lock-manifest.json" --raw "${CUSTODY:?}/second-full.json" \
  --blank "${CUSTODY:?}/second-blank.json" --receipt "${CUSTODY:?}/second-receipt.json" \
  --output "${CUSTODY:?}/second-lock.json"
```

此步锁定 9 组原始处置建议，不从自由文本推断概念或裁决。按[旧版保管手册 §1](../../2026-12-20/v3/README.md)生成新空账本。以组号、行号查私有映射，逐项把专家结论回接到变体和 A/B 原始位置，再由第二人对照原文复核全部映射。每个暂不映射的条目均填理由。待补来源单列逐题结论，缺依据时保留未决。调用旧版 check-ledger 只核结构，另审等义、条件变化、语义隔离和医学用途，临床负责人签定开发量表版本。第二批程序的自动测试限本地模拟提交，尚未在正式项目验证第二批表单。

## 3　独立保管的试标核查

1. 使用 [contract.exposure_keys](../../../eval/benchmark/pace_research/design_followup/contract.py) 得到 218 个规范化文本对应的本地排除键及旧 ID 和模板。并入独立登记后按 [v3 §2](../../2026-12-20/v3/README.md) 先处理整张关联图。另行无提示语义审查。不能仅凭题号或字面相似度判断。
2. 双通道检索使用 plan_search_facets，选材后用 answer_projection 从原始分面候选映射投影到回答分面。只在已经固定的共同池上调用 common_response 重算各臂证据和路由。投影后的请求描述回答范围，不把它送回检索器。另行保留原全部检索记录。检查两种投影的入包 ID、完整文字、费用与资格一致，不能把对手路由复制过来。
3. 在生成前私下封存 plan，每题一行，含 family、variant、pool_sha256、P 和 S。每臂含 selection_sha256 和 first_prompt_sha256。选材摘要绑定完整有序证据、核验输入、缺口和路由。无直接支持时首次消息为 null，不能用后来的技术故障回填。保管者在另一位置留存 fingerprint(plan) 和运行版本。
4. 依 [v3 执行与双审](../../2026-12-20/v3/README.md) 导出实际执行日志。改用 [pilot.audit_handoff](../../../eval/benchmark/pace_research/design_followup/pilot.py) 额外核对预先封存的 plan。每槽记录到达的阶段，技术失败必有原因，未运行的全部阶段为 null。程序拒绝不完整或不一致的分派，先查偏离，原名册保留。用返回的交付摘要和独立分派摘要调用 ratings.join_reviews。
5. 解盲后，对 A、B 和终裁三套结果分别运行 pilot.describe，核四类贡献、实际交付区间、压力差和平均对数因子。再看原方案交付分解、配对范围、严重事件与一致性。层数不全时只报告描述。正式配额另用原 analysis.analyze 和 stress.evaluate，不能从试标调用结果推断执行许可。
6. 保留各层完整家族配对向量与资源实测范围，按原 feasibility.assess_grid 进行事前选定的全部备择和规模评估。不得用本页固定稿、旧面板或假设压力场景填入真实试标。缺独立容量和人时不出正式 N。

## 4　离线复现

快速核查重算 v3 绑定、初读回执、原审汇总、固定稿和概率反例，检查模拟计数及归档。完整核查另需本地原始语料、PDF 文本工具、补源库、向量、分面及 tokenizer 缓存，重新运行 v3、v4 的本地回放和全部 92 个模拟场景。两种模式均不联网核对平台完成状态。缺少本地依赖或历史快照时不能把快速核查表述成完整复算。

```sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 LITELLM_LOCAL_MODEL_COST_MAP=True
export TIKTOKEN_CACHE_DIR="$PWD/eval/benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1/runtime/tiktoken-cache"
.venv/bin/python -m benchmark.pace_research.design_followup.verify_v4
.venv/bin/python -m benchmark.pace_research.design_followup.verify_v4 --full
.venv/bin/python -m pytest -o addopts='' -q tests/test_pace_design_followup.py tests/test_pace_design_v3.py tests/test_pace_design_review.py tests/test_pace_review_export.py
ruff check eval/benchmark/pace_research/design_followup eval/benchmark/qa/label_studio_review.py tests/test_pace_design_followup.py tests/test_pace_review_export.py
git diff --check
```

如需在受控位置另验两份历史导出或本机原文包，追加下方参数。原件不放入仓库。历史导出仅重做核对和恢复，不改动原件。

```sh
.venv/bin/python -m benchmark.pace_research.design_followup.verify_v4 \
  --raw-a "${CUSTODY:?}/original-37.json" --raw-b "${CUSTODY:?}/original-39.json" \
  --source-zip tmp/pace-r2-project-59-sources.zip
```

| 证据 | 可复算的范围 |
| --- | --- |
| [初读表单实测](form-smoke.json) | 临时实例浏览器试验的归档，检查模板与任务指纹，不重建实例或重复上传 |
| [原审](reader-audit.json) | 适用性、共同提示、写入顺序、来源关联组 |
| [同池对照](priority.json) | 三策略、目标消融、首次资格、直接及其他材料、回答分面投影 |
| [上限](headroom.json) | 由同池结果计算有条件的目标空间 |
| [分面和语言](contract.json) | 扩展词固定稿、原题 BM25 负对照、向量缓存匹配、最低排除清单 |
| [引用归属](verification.json) | 7 个先导试探与 72 个合成固定稿 |
| [压力测试](fixed-gates.json) | 15 种假设、3 种规模，2,000 项研究每格。编码沿用 v3 |
| [配对反例](limits.json) | 相同边际的两种家族联合分布、三项分布枚举、联合概率上界 |

本地核查可以识别材料发生变化，无法证明人员身份、意见独立、内容正确、签署有效或平台实时状态。任何实际进展另存快照，保留本版记录。
