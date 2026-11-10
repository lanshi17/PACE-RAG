# PACE-EVAL-05-PREFLIGHT-R1：校验/状态机与历史重建的限定修订

状态：已发布，离线/本地，零付费额度。DSH实现，Codex独立验收。[原评审](pace-eval05-preflight-review.md)、[机器反例](pace-eval05-preflight-review-evidence.json)是依据。只改当前eval05_preflight.py及其新增测试/离线依赖；54生产文件、已验收诊断代码/测试全部不改。输出新 `benchmark/results/pace_research/eval/pace-eval05-preflight-r1-20261102-v1/`、说明 `docs/2026-11-02/pace-eval-05-preflight-r1-delivery.md`。旧27文件/说明/失败报告/反例冻结。

## 1. 真实可审查的草案与严格验证

保留源candidate与50题/5块/预算/模型/顺序不变。总spec/块spec按实际run_gate与EVAL04原完整spec的结构生成，不混入另一套接口：endpoints含generate/judge，各POST /v1/responses；safety_judge为bool，顶层safety_question_ids按总/块范围；每块有明确cost_cap_usd；metadata含真实gate要求的version/dir/files/完整源文绑定，完整8文件与source hashes不能只列4个。仍batch_id=null、authorized=false、executed=false，无生产acceptance/账本。

对总/每块所有冻结行为字段、身份、次序、请求算术、预算、未授权状态均校验；金额有限非负Decimal、整数严格排bool。总臂EXTRA、假模型、块authorized=true、错price/endpoint/safety范围及伪余量0必须拒绝；舍入余量必须精确等于cap−sum，不仅≤上限。不能只在CLI靠protocol文件hash拒绝所有修改就声称结构验证充分；实际spec_errors在合法对象上施加反例也要拒绝。

## 2. 计划校验完整身份/顺序/依赖与已知token

基于冻结protocol检查150单元及309步骤的完整题/臂/repeat/块顺序，不只对数。kind必须等于key声明；Judge前置生成必须实际排在前面；安全步同理；题单整体改名、B2先于B1、同数乱序也拒绝。有效源协议只读加载，API校验也验证其冻结身份。每个生成步骤绑定当前已知canonical哈希、原消息token+16估算及完整4096输出cap对应金额；这是发送前可复算估计而非真实预留，Judge仍runtime_required，不能填空答案算真实预留。

## 3. 纯状态机正确表达预算与首异常停机

模拟器仍无sender，不实现生产协调。追踪每笔reserve（唯一handle/逻辑键）、pending、known、unknown，occupied=known+pending+unknown；不能等settle才占额度。每块候选cap与全局cap同时约束，非法负数/NaN/Inf/bool金额拒绝，已有pending不得超分配。结算必须对应且只结一次，未知不回收；超预留/非法结算显式停机，不用未定义数冲账。闭块不能再预留，仍pending时不得假作正常完成后开放下一块。

首异常之后当前已开始块也停止，不能只禁止未开始块；无需把调用者先close当前块作为硬停正确的前提。依原协议所有未开始块均禁止继续；原单元/步骤不重试，封存不可重开。正常B1关闭只能表示B2具备被另行发布的条件，不是自动获授权。

真实重放评审反例：1USD内pending0.8再0.8拒绝；负reserve拒绝；B1未知结算+全局halt后同B1下一步拒绝。再覆盖重复结算/未知后新块/块cap/原键重试/非法金额，保存每次事件与可复算占用，不用手填all_hold掩盖。

## 4. 历史逐笔消息重建（不是余量标定）

使用原units/partial内保存的全文package items、原答案、冻结gold和未变消息构造，逐笔重建EVAL04/LIVE02生成/答案Judge消息，核对账本reserve的messages_sha256（其口径为join(text_parts)哈希，不能与canonical JSON哈希混淆）、分项token、+16、预留输入和实际usage；usage未知保持null。

已有可复算反例message-counterexample.json证明8262和a7b76668…匹配。其余逐笔尝试，不能全填not_reconstructable；真的缺少字段才给具体缺失/已尝试路径。保存messages hash与source unit路径/指针/哈希，必要片段按内容hash去重。生成消息重建须同时核canonical/hash与reserve不同口径；未表达任何临床改判。安全Judge无历史样本要明确分母0，不用stub当数据。

至少69笔有usage的原差值应仍−6，70次reserve/1未知不变。16tokens仍估算，不能据此声明未来充分上界或改参数。

## 5. 原库保护与测试证据

本轮测试及CLI也受原库只允许SQLite URI mode=ro约束。不要直接在原工作区跑会构造原EvidenceStore的旧全套fixture。54生产文件未变，可先只跑受影响的新模块相关测试；如重跑旧套件，复制必要代码/材料和数据库到隔离根，或明确仅测试用的DB重定向接缝，确保子进程也不触原库读写/DDL，原权限/锁/旁文件不改。记录路径、来源hash、隔离方式与测试代码hash；这不证明生产readonly已就绪。

旧791报告与边界局限保留，不能重写为隔离运行。新报告在新目录，阶段报告不覆盖；改测试本身不计作生产通过。hard网络guard，资产缓存，项目.venv，无生产凭据、无real入口。

最终release-readiness仍明确生产只读/生产协调/尚未运行本地闭环blocked；本任务不改生产runner，不因返修去声称它们已ready。新manifest/报告/来源绑定与冻结/探针/DB前后核验完整；CLI非法输入非零/零有效输出，目录冲突零写入。50题离线150选集/600哈希与原基线继续一致。先完成这些实质问题，再交付退出由Codex独立验收。无PACE/嵌入请求、路由探针、生产批次、重开补跑、commit/push。
