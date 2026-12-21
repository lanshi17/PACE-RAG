# PACE-RELEASE-LOCK-01：批准撤销后context不可恢复

DSH单任务实现，Codex独立验收。先读独立反例（通过公开validate_and_build(real=True)创建合法隔离context，撤销index后preflight拒绝，但status=open；恢复同一index、替换为新合法批准记录、随后reserve均被接受）。这是原REAL-PREP-R2明确要求的残项，本任务补齐，旧已验收的其他证据不改。

## 范围

只允许修改 benchmark/pace_research/coord_coordinator.py、production_release.py、real_cli.py；可新增tests/test_pace_release_lock.py及同前缀纯本地fixture/模块。coord_ledger.py、原22+6测试及全部原测试、预算/选择/评分/计量/传输/其他门禁和已验收审核包代码冻结；生产registry必须继续不存在或空。历史候选/批准/账本/所有旧产物与文档冻结。交付新目录 benchmark/results/pace_research/runtime/pace-release-lock01-20261104-v1/（失败换后缀），新文档2026-11-04仅新建。

## 必须行为

1. 初始化真实context时绑定固定reviewer index条目/实际release内容的初始身份，及全部acceptance文件实际hash；release记录必须明确绑定本次全部acceptance摘要，缺项/多项/改字节/缺文件在创建coord目录/claim/ledger/凭据/网络之前拒绝。不得以调用方selfhash或公开常量伪造批准；不加自动批准/任意release路径参数。正确记录只在隔离fixture构造。
2. 每次context.preflight/reserve都先检查同一批准身份及acceptance文件未变化，再执行下游操作。不能只重新load_release并接受“另一个当前也合法的批准”。撤销、替换、修改、文件缺失/非法内容/acceptance漂移的首次观察：立刻设置不可恢复的context失败闩锁，并尝试run.halt持久停机；此后即便恢复完全相同文件也必须持续拒绝，valid=false。若halt写盘也失败，内存闩锁仍生效；保留原错误及停机失败证据，不吞掉异常继续。
3. 停机不释放/改写已有pending/known/unknown；无请求状态不得冒称费用0。保存现有单元/账本，不补跑/恢复此run_id；重新构造同一已claim身份仍拒绝（既有账本语义不改）。本地real=False不需要reviewer release，原本地功能保持。
4. real_cli和公开factory统一使用同一release/acceptance绑定；缺批准/错acceptance先于执行目录/凭据解析/HTTP。未授权生产入口仍fail-closed，不创建任何有效生产release。精确金额和请求数类型不要int截断/布尔冒充；若触及校验则保留原精确契约，不顺带扩大重构。

## 验收证据

- 通过公开validate_and_build构造合法真实模式隔离fixture（只绑定loopback；不需发送HTTP）：基线preflight/reserve可达，撤销preflight与reserve分别拒绝+halted，恢复同记录仍拒绝；合法替换（同时更新fixture index以使load_release单独检查可通过）仍识别身份漂移且不可恢复。
- 初始release缺acceptance绑定/错hash/缺文件，公开factory和CLI在目录/claim/ledger/凭据/HTTP前拒绝；context创建后任意acceptance改动/删除或release/index变化，同样永久停机。必须确保合法前置通过，不靠无关代码指纹/旧报告失败。
- 对上述失败再注入halt持久化异常，证明锁仍拒绝后续操作；已有一笔pending保留、费用不伪造。当前真实production registry仍空并核验历史指纹。
- 原22+6冻结回归与现有test_pace_real_prep.py必须通过；新测试真实触发各分支。仅因该门禁变化需要的话跑一次公开real_cli的隔离假批准loopback闭环（单题6HTTP/3completed即可，不跑309），捕获实际请求/账本/usage与封存。
- 真实guard先安装后调用（禁原证据树写/非loopback网络/未保护子进程）、strace network/openat、当前代码/测试指纹与报告/退出码、机器反例报告、冻结索引前后核验、manifest。不要用写死0当网络证据，不删除历史探针/共享guard记录。

零生产模型/嵌入/路由探针/付费批次，不跑309，不commit/push。US$20仅候选，不是授权；16-token未标定、M8未知、B/c/S未冻结、专家审核和真实50题仍外部待办、production_ready=false。完成退出，Codex独立验收。
