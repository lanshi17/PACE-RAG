# PACE-COORD-01-R1：关闭独立反例并重新交付

状态：发布。DSH单任务/MCP桥接实施，Codex独立验收。完整继承pace-coord-01-task.md，不缩减其未完成义务。先读pace-coord-01-review.md及独立反例/源码。原v1/v1b/v1c/v1d、原delivery说明/测试证据/新评审证据均冻结，不能事后改成通过。新交付`benchmark/results/pace_research/runtime/pace-coord01-r1-20261102-v1/`，新说明`docs/2026-11-02/pace-coord-01-r1-delivery.md`。

## 权限

只可改pace_eval.py、run_gate.py及本任务新建coord_ledger.py、coord01_local.py、tests/test_pace_coord01.py；可新增公共coordinator模块/新测试。其他52运行源码、已验收runtime driver/test、原库26文本/DB/stat/历史/探针/输入全部不改。新依赖完整注册新指纹。若需范围外修改，给证据。原任务release/input继续有效；本修订inputs附加冻结旧交付和独立评审。原库仅URI mode=ro/query_only，禁止解除冻结解决问题。

## 必须修复与验收

1. **身份与只读重放**：公开协调入口先验完整不可变spec、所有块验收/材料/报告/新依赖。run_id绑定唯一规范位置与注册记录（注册不放在任意可替换out下面）；atomic claim/路径与spec漂移/并发同身份先拒绝。已用身份不能换目录、改caps或新进程重开。历史journal一律只读取证，禁止resume发送，包括pending、无closed、空闲但已经登记运行；禁止构造器提供暗续跑。异常/崩溃不能恢复额度。可本地隔离registry，但同一namespace内身份不可重置，registry位置被固定协议绑定；不能每个run自己发明registry。
2. **完整严格校验先于执行目录/账本**：金额正/有限/非bool，次数严格正int，不接受bool/浮点/字符串强转；块/批次/题/请求键唯一；cap/次数/顺序/题臂repeat/kinds/冻结L4清单完整一致；先校验所有块，坏B5不能写B1或执行目录。local stub认证报告须真实当前代码+driver+guard+tests hash/exit绑定。反例含坏后块、各cap/请求上限非法不一致、重复/漏请求、report/metadata/新依赖漂移、生产路由；拒绝均零执行目录/ledger/HTTP。验收文件准备区可在执行外，但不得把提前建执行目录算通过。
3. **原子顺序与首异常**：请求index必须等于唯一下一位置，block/local_batch/kind/qid/arm/repeat匹配计划；前请求须完成、前块正常封存才可后块；不能跳/交叉/错batch。封块必须校验计划执行完成和正常本地封存，不可空封骗后块。检查+预留+落盘+状态在同一线程锁和进程独占下；并发同对象/同身份不可超额或乱序。非法/未知/重复handle与请求、NaN/inf/负值、预算拒绝、未知usage、持久化失败均在公共操作自身全局停机，下一预留被拒绝，不能依赖外层local driver事后弥补。
4. **真实持久化与回放**：bind_local作为耐久事件保存local_seq/path/batch、request与canonical消息标识，不能仅存内存；结算保留真实sent三态、usage/request_id/request/response_model/endpoint/http/error来源、exact/upper_bound与标签。全局known上界独立汇总，pending或unknown时total=null，混合exact+upper保持上界标签；实际超预留足额入账。flush/fsync/封存/目录元数据及checkpoint/链式校验等保证重放能拒绝坏序、非法成员/超额、修改与截断（含丢完整尾事件）。实际open/write/flush/fsync/封存失败要内存先failclosed并保留保守占用，无法写halt不能假装持久成功；下一操作与新进程也不可续发。不要只fail_*属性模拟IO。锁/资源finally释放，公开只读inspect/replay不创建/修改原运行。
5. **公共编排真实接线**：新增可复用coordinator统一调run_gated，不仅local driver。全局预留→本地预留→HTTP→本地结算→全局结算耐久关联。run_gated的预留/结算/解析/usage/评分/partial/report失败即时传播全局；已启动块封存，未来块not_started且无ledger，保留首异常和内容。双存储失败保守pending/unknown，未知不回收；正常负面安全completed/final0。直接调用有coordination的run_gated也必须满足停机/绑定，不能绕过公共校验导致发错块。
6. **证据与测试**：把review13个反例变成有意义回归；新增真正线程/进程并发、只读重放/篡改/尾截断、实际IO异常、封存换目录反例。真实hook异常至少两块（不是只有B1），覆盖生成/答案/安全的解析/usage/结算、未知发送、local reserve、global reserve/settle IO、partial、评分、报告失败；每例后块零HTTP/no local ledger、not_started原因、占用复算。真实body逐笔落盘（local假key无敏感凭据），对比canonical/双账本/结算ID与哈希。不要改请求客户端/评分/本地账本来假造成功。先决全部当前代码通过后，在全新唯一ID/目录跑small15/6和full50/150/309五块60/60/60/60/69，600hash保持、统一Holm，全部明确stub。CLI只有实际计数/绑定/哈希与所有预期异常检查一致才exit0，closed本身不代表成功。已封存产物不再重跑，失败另新ID/目录保留。

复用只读硬守卫与strace-f、tokenizer缓存/本地成本表，禁止原库写与外网/未保护子进程。新增manifest绑定真实报告源码与输出，输入哈希全部核对。7项旧test pass不能代替反例关闭。

零PACE生产模型/嵌入/路由探针/付费批次，US$20仍未授权，无commit/push。用户PDF已由Codex核实为指南制定方法学（非产前筛查指南），独立身份记录在data/pace-user-pdf-review-20261102-v1；不得用它伪称补齐China-screening-2022，也不修改冻结临床材料。DSH助手继续现有Qwen路由。结束交付后退出待验收；短命令+job_output，别长sleep。无需再请用户重复授权已限定工程工作。
