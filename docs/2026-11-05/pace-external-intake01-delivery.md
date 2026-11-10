# PACE-EXTERNAL-INTAKE-01 交付说明

状态：**外部输入接收材料已整理，等待 Codex 独立验收。** 专家审核未完成；120 槽 pending，accepted=0，production_ready=false。

## 1. 索引与计数

- 从冻结 R4 包生成 120 槽无判断索引：10 题、40 must_have、P/A11/S_mmr 各 40；slot 唯一；每项绑定 package/answer/evidence hash 与原包相对引用。
- `slot-index.jsonl` 不含任何 verdict、reviewer、时间或 agent_reviewed 字段。
- `verification.json` 机器复算原包顺序、hash、evidence digest、计数与无判断字段。

## 2. 外部输入与时间

- `required-inputs.json` 登记真实身份/资质/角色/COI/公钥/授权/逐槽判断/中国原文/M8；全部真实值 null，状态 `awaiting_external_input`。
- `time-binding-proposal.json`：R4 无 `created_at`，不采用 mtime；未来新包须另行固定可信发行时间并与旧包 sha/槽/答案/证据绑定；旧记录不可自动迁移，`status=proposal_only`。
- `source-gaps.json`：China-screening-2022 身份未确认；`20250725163640.pdf` 是 2022 方法学原则，不是中国产前筛查指南；不联网、不猜年份。

## 3. 就绪与边界

- `readiness.json`：prepared_for_external_handoff=true，expert_reviews_completed=0，pending_slots=120，accepted=0，complete=false，production_ready=false，production_authorized=false，production_requests=0。
- 未创建任何判词、roster、私钥、信任根、生产批次、账本/claim；未向他人发消息。
- US$20 仅候选；真实50题、16-token、M8、B/c/S 未完成。

## 4. 产物/守卫

`benchmark/results/pace_research/data/pace-external-intake01-20261105-v1/`：README、slot-index、required-inputs、time-binding-proposal、source-gaps、readiness、verification、freeze-audit、guard-run、strace、tools、manifest。

`freeze-audit.json` 核对 264 项冻结输入；实际 guard 先安装后生成，strace 记录 network/openat，未发 PACE 请求。

## 5. 后续

收到真实专家身份/公钥/COI/逐槽材料与 China 原文身份后，另发限定的信任接入任务并独立验收；当前 `validate_sidecar`/`import-preview` 仍 fail-closed。
