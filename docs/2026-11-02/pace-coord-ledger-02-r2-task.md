# PACE-COORD-LEDGER-02-R2：封存摘要完整性

DSH实施/Codex独立验收。先读pace-coord-ledger-02-r1-review.md和runtime/pace-coord-ledger02-r1-review-20261102-v1及本任务输入。仅可改`benchmark/pace_research/coord_ledger.py`、`tests/test_pace_coord01.py`及纯账本新测试；旧产物/源码/评审冻结；禁止HTTP/旧回归/公共编排。

`inspect()`在closed运行上必须将`coord-closed.json.snapshot`与journal状态机重放出的完整snapshot逐字段比较（金额字符串、status/halt、requests/next_index、sealed_blocks、exact/upper/unknown计数及total等），并校验closed checkpoint seq/hash、manifest。closed snapshot任何篡改、缺字段、类型漂移、旧快照替换都fail-closed且不写文件。异常封存同样校验pending/known/unknown与abnormal；正常封存总额和标签一致。新增独立篡改测试（known、pending、sealed_blocks、status各一例）和正常/异常回放，外层guard+strace、零HTTP。新交付`runtime/pace-coord-ledger02-r2-20261102-v1/`与说明；失败另目录保留，零生产/付费/探针/嵌入，无commit/push。
