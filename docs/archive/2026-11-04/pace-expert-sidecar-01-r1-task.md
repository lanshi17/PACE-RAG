# PACE-EXPERT-SIDECAR-01-R1：封闭伪造 reviewer 身份与签名

DSH单任务实施，Codex独立验收。先读 `pace-expert-sidecar01-review.md` 和归档攻击复现。原 `PACE-EXPERT-SIDECAR-01` 验收结论已撤回。R4包及其120个pending槽位不可修改。

## 冻结与范围

冻结原R4目录/manifest、数据库、26全文、EVAL03/04、原 `review_packet.py`、全部历史交付/封存材料。只允许修改 `benchmark/pace_research/expert_sidecar.py`、`tests/test_expert_sidecar.py`，可增加同前缀的纯审核信任配置模块和测试；新文档只在2026-11-04新建。新交付目录 `benchmark/results/pace_research/diagnostics/pace-expert-sidecar01r1-20261104-v1/`，失败重试改后缀。

不得产生真实或测试 accepted expert verdict、不得写回R4。真实 reviewer roster/密码学信任锚当前不存在，故本R1最终运行状态必须 `reviewer_unavailable=true`、`accepted=0`、`complete=false`、`expert_verdicts_created=0`。

## 修订要求

1. 公共CLI/API不得接收调用方指定的roster路径或 `allow-test-roster` 开关。只允许从固定受信路径读取 roster，且必须匹配代码/外部发布信任根中预先钉住的 SHA-256。当前无真实roster：钉住值明确为 unavailable/None，任何sidecar一律不能accepted/complete。普通测试fixture不得成为生产信任根。
2. 删除公开SHA-256“签名”当作认证的行为。只有固定roster中登记的外部reviewer及其公钥可用标准密码学签名验证；签名消息必须绑定规范化完整审核记录、packet manifest、slot、answer/evidence摘要和时间。依赖使用项目已有可信库；若没有合适库，明确禁止接受而不是自创密码算法。不能靠 reviewer_id 子串黑名单替代信任链。
3. 严格固定sidecar schema/version；拒绝未知字段/版本、顶层test_only绕过、bool冒充整数、非UTC或无时区/不规范时间、早于包构建时间或未来时间、评审者时间倒退。roster状态、外部身份、有效期、密钥用途都需校验。
4. 在没有真实roster时，结构有效记录应返回 `roster_unavailable`，`accepted=0`。公开import-preview只读，无落盘/数据库/registry副作用。Test helper可单独测试字段绑定/密码学库行为，但不得输出表示真实专家审核通过的sidecar或accepted交付证据；测试密钥只能短命地留在pytest tmp_path，并明确不能被公共入口信任。
5. 攻击重放上一轮所有独立反例：自带active roster、自算sha256伪签、单条与120条全槽、未知version、test_only=true、bool index、缺timezone、1900时间、伪身份/过期身份、错误公钥/签名、跨包/跨槽。合法完整请求在未钉住真实roster时仍必须fail-closed。另测固定roster路径/hash缺失、漂移、软链接、代码/包/CSV漂移、JSON损坏及路径越界。
6. 报告计数必须自洽：无roster时received>0、rejected相应增加、accepted=0、pending=120、roster_unavailable按记录计数，complete=false。报告不要写入未来生产包；本次 `expert_verdicts_created=0`。
7. 新测试在真实只读+网络guard下运行，保存PID、SQLite mode=ro、实际blocked网络/写列表、strace、完整报告/退出码、当前代码测试hash、R4和输入hash。不得删共享guard历史。

完成后退出待Codex独立攻击验收。专家审核本身、16-token标定、M8、真实50题评估、B/c/S与生产授权继续未完成；零PACE网络/模型/嵌入/付费请求，不commit/push。
