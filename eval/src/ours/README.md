# Ours（PACE）流水线迭代快照

`eval/src/ours/` 保存 PACE（项目内评测系统名 `ours`）在每个 git 迭代点的**自包含代码快照**，
用于后续消融实验、基线对照和历史复现，无需切换分支或回退工作区。快照与 `eval/` 下的
评测协议、报告和 EvalKit 实验程序配合使用。

每个版本目录保留仓库的**原始相对路径**与原始文件内容，不手工改写：

- `versions/<id>/prenatal_rag/...` 或 `versions/<id>/src/prenatal_rag/...`：PACE 核心包
- `versions/<id>/reme_pace_adapter/...` 或 `versions/<id>/pace_runtime/...`（及 `src/` 布局）：运行时适配层；前者为历史遗留，`v19` 起已删除
- `versions/<id>/benchmark/medical/systems/ours.py` 或 `versions/<id>/eval/benchmark/medical/systems/ours.py`：公开医学 benchmark 的 `Ours` 系统适配器（`v14` 引入，`v21` 起位于 `eval/`）
- `versions/<id>/pyproject.toml`：该提交点的项目打包配置
- `manifest.json`：版本元数据、git 提交、变更文件、内容哈希与别名
- `tools/snapshot.py`：从 git 历史重建/校验快照（纯标准库）

> 快照是 git 历史的原样副本，不手工修改，也不改变文件路径。`tools/snapshot.py check`
> 逐文件核对快照与 git 提交内容一致；`manifest.json` 的 `captured_prefixes` /
> `captured_files` 记录纳入快照的原始路径集合。凭据、评测驱动脚本、测试和
> `eval/benchmark` 其余评测代码不在快照范围内。

## 版本索引

版本按时间顺序编号，目录名包含序号、主题和提交短哈希。**注意布局阶段差异**：

- `v01`–`v19`：包位于仓库根目录（`prenatal_rag/`、`reme_pace_adapter/` 或 `pace_runtime/`）。
- `v14`–`v20`：医学 `Ours` 适配器位于 `benchmark/medical/systems/ours.py`。
- `v20` 起：核心包迁入 `src/` 布局（`src/prenatal_rag/`、`src/pace_runtime/`）。
- `v21` 起：benchmark 评测代码迁入 `eval/`（`eval/benchmark/medical/systems/ours.py`）。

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
| `v18-pace-runtime-2838235` | 2026-12-21 | 采用 `pace_runtime` 适配层（此时遗留 `reme_pace_adapter` 仍在） | 运行时收敛 |
| `v19-drop-reme-adapter-26b07b6` | 2026-12-21 | 删除遗留 `reme_pace_adapter`，仅保留 `pace_runtime` | 运行时收敛 |
| `v20-src-layout-3a621cd` | 2026-12-22 | 主包迁入 `src/` 布局：`src/prenatal_rag`、`src/pace_runtime` | 打包布局 |
| `v21-eval-layout-0494593` | 2026-12-23 | benchmark 评测套件迁入 `eval/`；`ours.py` 路径变更 | 布局整理 |
| `v22-snapshot-regressions-15d61fe` | 2026-12-23 | 修复评测证据与快照回归（当前 `latest`） | 当前主线 |

说明：`v14`/`v15` 在受管流水线路径中只改动了医学 `Ours` 适配器；快照仍保留该提交点
的完整核心包，便于将适配器与其对应核心版本一起使用。更早的 `prenatal_rag` 迭代从
`v01` 开始记录；`v01` 之前的准备性文档/数据提交不含本流水线代码。

### 语义别名（`manifest.json.aliases`）

| 别名 | 指向 | 含义 |
| --- | --- | --- |
| `latest` | `v22-snapshot-regressions-15d61fe` | 当前仓库 HEAD 的流水线代码 |

## 使用方式

在仓库根目录执行。先列出/校验快照：

```bash
python3 eval/src/ours/tools/snapshot.py list
python3 eval/src/ours/tools/snapshot.py check
```

将某个版本放到 `PYTHONPATH` 最前面即可优先导入快照代码（按版本布局二选一）：

```bash
# v01-v19：包位于版本目录根部（例如 v17）
V=eval/src/ours/versions/v17-v6-freeze-4aa52cf
PYTHONPATH="$V${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B -c \
  "import prenatal_rag; print(prenatal_rag.__file__)"

# v20-v22：核心包位于版本目录的 src/
V=eval/src/ours/versions/v22-snapshot-regressions-15d61fe
PYTHONPATH="$V/src${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B -c \
  "import prenatal_rag; print(prenatal_rag.__file__)"
```

使用 `-B`（或 `PYTHONDONTWRITEBYTECODE=1`）避免在快照目录生成 `__pycache__`；
`tools/snapshot.py check` 会把任何额外文件视为快照不一致。

`ours.py` 适配器依赖 `benchmark` 包的其余模块，不能仅靠快照路径作为完整 `benchmark`
包导入；需要时将当前 `eval/` 评测包与对应快照核心包一起加入路径，并按文件路径加载快照
适配器：

```bash
V=eval/src/ours/versions/v22-snapshot-regressions-15d61fe
PYTHONPATH="$PWD/eval:$V/src${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python -B - <<'PY'
import importlib.util, sys
from pathlib import Path
path = Path("eval/src/ours/versions/v22-snapshot-regressions-15d61fe/eval/benchmark/medical/systems/ours.py")
spec = importlib.util.spec_from_file_location("ours_snapshot", path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
print(module.__file__)
PY
```

历史快照只包含流水线代码与 `pyproject.toml`，不包含当时的 `eval/benchmark` 驱动脚本、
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
