# Ours（PACE）流水线迭代快照

`eval/src/ours/` 保存 PACE（项目内评测系统名 `ours`）在每个 git 迭代点的**自包含代码快照**，
用于后续消融实验、基线对照和历史复现，无需切换分支或回退工作区。快照与 `eval/` 下的
评测协议、报告和 EvalKit 实验程序配合使用。

每个版本目录保留仓库的**原始相对路径**与原始文件内容，不手工改写：

- `versions/<id>/prenatal_rag/...` 或 `versions/<id>/src/prenatal_rag/...`：PACE 核心包
- `versions/<id>/reme_pace_adapter/...` 或 `versions/<id>/pace_runtime/...` / `src/pace_runtime/...`：运行时适配层；`v01`–`v17` 为历史 `reme_pace_adapter`，`v18` 起为 `src/pace_runtime`
- `versions/<id>/benchmark/medical/systems/ours.py` 或 `versions/<id>/eval/benchmark/medical/systems/ours.py`：公开医学 benchmark 的 `Ours` 系统适配器（`v14`–`v17` 位于 `benchmark/`，`v18`–`v19` 位于 `eval/benchmark/`；后续仅布局迁移至 `eval/src/benchmark/`，不作为流程版本）
- `versions/<id>/pyproject.toml`：该提交点的项目打包配置
- `manifest.json`：版本元数据、git 提交、变更文件、内容哈希、合并的非流程提交与别名
- `tools/snapshot.py`：从 git 历史重建/校验快照（纯标准库）

> 快照是 git 历史的原样副本，不手工修改，也不改变文件路径。`tools/snapshot.py check`
> 逐文件核对快照与 git 提交内容一致；`manifest.json` 的 `captured_prefixes` /
> `captured_files` 记录纳入快照的原始路径集合。凭据、评测驱动脚本、测试和
> `eval/src/benchmark` 其余评测代码不在快照范围内。

## 版本索引

版本按时间顺序编号，目录名包含序号、主题和提交短哈希。**注意布局阶段差异**：

- `v01`–`v17`：包位于仓库根目录（`prenatal_rag/`、`reme_pace_adapter/`）。
- `v14`–`v17`：医学 `Ours` 适配器位于 `benchmark/medical/systems/ours.py`。
- `v18` 起：核心包迁入 `src/` 布局（`src/prenatal_rag/`、`src/pace_runtime/`），合并了 4 个前置非流程提交（runtime 改名、遗留适配器清理、src/eval 布局迁移）。
- `v18`–`v19`：benchmark 评测代码位于 `eval/benchmark/medical/systems/ours.py`。
- `v24` 起仅有非流程变更（Phenopacket 代码整理、gRPC 传输适配、`eval/src` 路径迁移），不纳入消融实验版本；当前 HEAD 的基准适配器路径已迁至 `eval/src/benchmark/medical/systems/ours.py`。

| 版本 | 日期 | 迭代内容 | 相关实验/报告 |
| --- | --- | --- | --- |
| `v01-conditional-retrieval-e9fb9b2` | 2026-09-28 | 条件化证据检索栈初版：适用性、条件抽取/过滤、证据库与检索基础包 | 初始基线 |
| `v02-condition-prefilter-3e6331e` | 2026-10-09 | 检索通道条件池前置过滤与 diverse top-k | — |
| `v03-bm25-candidate-pool-8c38f72` | 2026-10-10 | BM25 候选池过滤改到完整打分后、截断前 | — |
| `v04-graph-seed-anchors-ddb561e` | 2026-10-10 | 图检索纳入 seed anchors；62 题宽候选快照 | 62 题检索 |
| `v05-stage-b-eval-9e56a4c` | 2026-11-10 | stage-B 评测栈、四框架报告与 PACE 证据包 | B0/B1、四框架 |
| `v06-reme-integration-25df753` | 2026-11-20 | ReMe+ 证据流水线、晋升门与审计工具 | ReMe+ 审计 |
| `v07-pace-service-split-bb48119` | 2026-11-23 | PACE KB service 与 ReMe 适配器拆分 | 服务边界 |
| `v08-v33-minimality-5ec5bd7` | 2026-11-27 | v33 证据最小化与 luna 诊断 | v33 诊断 |
| `v09-v33-retrieval-guard-a9861da` | 2026-11-27 | v33 检索与诊断防护加固 | v33 诊断 |
| `v10-facet-candidates-6195e9c` | 2026-11-27 | 查询融合中保留分面候选 | 分面消融 |
| `v11-protected-facets-2ec388b` | 2026-11-27 | 受保护分面候选打分 | 分面消融 |
| `v12-truth-store-qa-e26240f` | 2026-12-04 | 检索绑定真值库；QA 由 ReMe compaction 门控；新增 application/postcheck | 机制/QA 入口 |
| `v13-bm25-stale-failclosed-e8b2b91` | 2026-12-04 | BM25 索引覆盖漂移 fail-closed | 检索安全 |
| `v14-medical-ours-e1-e7-06e1137` | 2026-12-04 | 医学 E1–E7 矩阵框架；新增 generalized PACE `Ours` 适配器（M1–M4） | E1–E7 |
| `v15-medical-paired-stats-1598302` | 2026-12-14 | E1–E7 改为题目级配对统计；`Ours` 决策/提示更新 | E1–E7 |
| `v16-two-level-evidence-0004560` | 2026-12-16 | 两级证据层级与总览图；证据选择/检索更新 | 证据层级、效果报告 |
| `v17-v6-freeze-4aa52cf` | 2026-12-21 | 确认性设计 v6 冻结配套的流水线对齐 | v6 冻结 |
| `v18-snapshot-regressions-15d61fe` | 2026-12-23 | 修复评测证据与快照回归；合并 4 个前置非流程提交 | 流程快照（含非流程合并） |
| `v19-phenopacket-v2-1721781` | 2026-12-24 | 集成 GA4GH Phenopacket v2 患者上下文、条件投影与提示/服务契约 | Phenopacket 集成 |

说明：`v14`/`v15` 在受管流水线路径中只改动了医学 `Ours` 适配器；快照仍保留该提交点
的完整核心包，便于将适配器与其对应核心版本一起使用。更早的 `prenatal_rag` 迭代从
`v01` 开始记录；`v01` 之前的准备性文档/数据提交不含本流水线代码。

### 合并但不单列快照的非流程提交

以下提交只改变运行时适配层命名、清理、打包/路径布局、辅助函数位置或传输适配，
不改变 PACE 的检索/选择/生成/核验流程，因此合并进后续保留的完整快照，不单独保留版本目录：

| Git 提交 | 日期 | 内容 | 合并入 |
| --- | --- | --- | --- |
| `2838235` | 2026-12-21 | 采用 `pace_runtime` 适配层（改名为重构） | `v18-snapshot-regressions-15d61fe` |
| `26b07b6` | 2026-12-21 | 删除遗留 `reme_pace_adapter` 与文档清理 | `v18-snapshot-regressions-15d61fe` |
| `3a621cd` | 2026-12-22 | 包迁入 `src/` 布局（内容不变） | `v18-snapshot-regressions-15d61fe` |
| `0494593` | 2026-12-23 | benchmark 评测套件迁入 `eval/` 及路径更新 | `v18-snapshot-regressions-15d61fe` |


### 不纳入消融实验版本的非流程提交

以下提交在最后保留的流程版本 `v19` 之后，仅包含代码整理、传输适配或路径迁移，不改变 PACE 的检索/选择/生成/核验流程，也不创建快照版本目录：

| Git 提交 | 日期 | 内容 | 处理 |
| --- | --- | --- | --- |
| `8ee0885` | 2026-12-24 | Phenopacket 辅助函数/常量位置重构，行为不变 | 不保留为独立版本 |
| `d8ce7ac` | 2026-12-29 | 新增 gRPC 传输适配，PACE 搜索/QA 流程不变 | 不保留为独立版本 |
| `2efc0de` | 2026-12-29 | benchmark 迁入 `eval/src/` 及路径重绑，流程不变 | 不保留为独立版本 |

完整说明记录在 `manifest.json.merged_commits` 与 `manifest.json.omitted_commits`；`snapshot.py check` 同时校验这些元数据。

### 语义别名（`manifest.json.aliases`）

| 别名 | 指向 | 含义 |
| --- | --- | --- |
| `latest` | `v19-phenopacket-v2-1721781` | 最近保留的 PACE 流程消融版本（最后一项实质流程更新） |

## 使用方式

在仓库根目录执行。先列出/校验快照：

```bash
python3 eval/src/ours/tools/snapshot.py list
python3 eval/src/ours/tools/snapshot.py check
```

将某个版本放到 `PYTHONPATH` 最前面即可优先导入快照代码（按版本布局二选一）：

```bash
# v01-v17：包位于版本目录根部（例如 v17）
V=eval/src/ours/versions/v17-v6-freeze-4aa52cf
PYTHONPATH="$V${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B -c \
  "import prenatal_rag; print(prenatal_rag.__file__)"

# v18-v19：核心包位于版本目录的 src/
V=eval/src/ours/versions/v19-phenopacket-v2-1721781
PYTHONPATH="$V/src${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B -c \
  "import prenatal_rag; print(prenatal_rag.__file__)"
```

使用 `-B`（或 `PYTHONDONTWRITEBYTECODE=1`）避免在快照目录生成 `__pycache__`；
`tools/snapshot.py check` 会把任何额外文件视为快照不一致。

`ours.py` 适配器依赖 `benchmark` 包的其余模块，不能仅靠快照路径作为完整 `benchmark`
包导入；需要时将当前 `eval/` 评测包与对应快照核心包一起加入路径，并按文件路径加载快照
适配器：

```bash
V=eval/src/ours/versions/v19-phenopacket-v2-1721781
PYTHONPATH="$PWD/eval/src:$V/src${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B - <<'PY'
import importlib.util, sys
from pathlib import Path
path = Path("eval/src/ours/versions/v19-phenopacket-v2-1721781/eval/benchmark/medical/systems/ours.py")
spec = importlib.util.spec_from_file_location("ours_snapshot", path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
print(module.__file__)
PY
```

历史快照只包含流水线代码与 `pyproject.toml`，不包含当时的 `eval/src/benchmark` 驱动脚本、
测试数据或 `.env` 凭据；运行旧版本时需要当前仓库的评测驱动/数据，并确认旧代码与当前
调用面的接口兼容。历史代码可能存在已删除的依赖或旧路径假设，这些应按版本快照内容
在其隔离环境中复现，而不是修改快照文件。

## 新增后续迭代

当新的提交修改了 `prenatal_rag`、`src/prenatal_rag`、`reme_pace_adapter`、`pace_runtime`、
`src/pace_runtime` 或任一 `ours.py` 适配器路径时：

```bash
python3 eval/src/ours/tools/snapshot.py build   # 重建全部受管版本快照与 manifest
python3 eval/src/ours/tools/snapshot.py check   # 校验与 git 历史逐文件一致
```

`snapshot.py` 从 `git rev-list --reverse HEAD -- <pipeline paths>` 生成版本序列；未在
`SLUGS` 中登记的新提交会自动以提交主题生成 slug。不要手工修改 `versions/` 下的文件，
否则 `check` 会失败。
