# gpt-6-luna:stable 离线修订任务（2026-11-09）

本任务只做离线工程适配，不发送外部请求，不重写历史批次或既有 gpt-5 产物。

当前仓库可以记录 `gpt-6-luna:stable` 作为候选模型身份，但不能把它当作生产模型运行：没有可核对的 provider、production route/api_base、credential_env 或 OpenAI 官方 Standard 价格。Responses 契约仍固定为 `POST /v1/responses`，消息使用 `input=[{"role":"system","content":...},{"role":"user","content":...}]`，生成与 Judge 输出上限均为 4096；这只是接口契约记录，不代表路由已可用。

门禁将 `gpt-6-luna:stable` 标记为 `identified_unresolved` 并在发送前拒绝。候选 batch spec 的预算金额和 planned requests 保持未决，避免猜测供应商价格或授权额度。独立的 loopback stub spec 仅用于本地契约测试，使用 `LOCAL_STUB_KEY`，不具备生产授权。

待 provider/route/credential_env/官方价由外部事实补齐后，才能另开生产注册修订；在此之前不得创建真实 ledger、claim 或发送记录。
