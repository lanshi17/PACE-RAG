# PACE-EVAL-06-PREFLIGHT-01 本地 stub 硬停矩阵复核

复核时间：2026-11-08（Asia/Shanghai）

本次只运行本地 pytest 与进程内/本地 HTTP stub，没有生产模型、嵌入服务、路由探针或外部网络请求，也没有创建生产 batch 或 ledger。

## 结果

首轮硬停矩阵相关套件共 102 项，全部通过：

- `test_pace_smoke_runner.py`（32）
- `test_pace_budget_metering.py`（25）
- `test_pace_eval_01c.py`（16）
- `test_pace_eval_02_preflight.py`（12）
- `test_pace_coord_integration.py`（6）
- `test_pace_runtime_ro01.py`（11）

覆盖正常闭环、预算/预留不足、超预留、usage 缺失、429/5xx/超时、Judge 解析或评分失败、生成失败、安全判定失败、持久化失败、后续单元停止、发送前门禁拒绝、只读账本与无重试硬停。断言结果符合矩阵规则：失败单元不标记 `completed`，后续单元保持 `not_started` 或对应阻断状态，发送前拒绝不产生输出目录。

补充三臂、release-lock 与核心闭环套件单独运行时通过：三臂 CLI 8、三臂 runtime 10、release-lock 6、core02 E2E 7，共 31 项。

## 失败差异

修订后将全部 133 项按文件顺序合并运行，结果为 `133 passed, exit 0`。`sys.addaudithook` 进程级且不可卸载，guard 反例现改在独立子进程验证；生产 `install_guards` 未修改，文件、网络、子进程和 SQLite 保护语义保持不变。

## 修复后复核（2026-11-09）

`test_driver_guard_blocks_files_subprocess_and_network` 改为在独立子进程安装并验证 audit guard。原因是 Python `sys.addaudithook` 进程级且不可卸载；生产 guard 实现未修改，保护范围和拒绝行为保持不变。原库、历史 ledger、历史 manifest 均未修改。

按原 102+31 顺序合并运行：`133 passed, exit 0`。此前的 6 个 core02 setup error 与 1 个 artifact failure 已消失。

## 复现命令

```bash
./.venv/bin/pytest -q \
  tests/test_pace_smoke_runner.py tests/test_pace_budget_metering.py \
  tests/test_pace_eval_01c.py tests/test_pace_eval_02_preflight.py \
  tests/test_pace_coord_integration.py tests/test_pace_runtime_ro01.py

./.venv/bin/pytest -q \
  tests/test_pace_three_arm_cli.py tests/test_pace_three_arm_runtime.py \
  tests/test_pace_core02_e2e.py tests/test_pace_release_lock.py
```
