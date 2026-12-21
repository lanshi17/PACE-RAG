# PACE-MANUAL-WEB-01 独立验收：通过

本地 Web 交互已完成并通过独立黑盒验收。服务器只绑定127.0.0.1，页面从固定R4包加载120槽；显示题目、must_have命题、当前臂完整答案、全部证据quote/source/anchor/page/span；只提供“是/否/跳过/保存退出”和对应键盘操作。

HTTP黑盒通过：GET页面、过滤后的state、严格bool judgment逐笔保存、重复槽拒绝、未知槽/NaN/list/额外字段拒绝、非法question过滤400、错误Host拒绝、非支持方法405、quit统计。服务器重新绑定slot与answer/evidence/package hash，输出复用CLI的JSONL schema与fsync恢复规则，`expert_signoff=false`，不生成专家sidecar/评分/生产记录。

Headless Google Chrome DOM复现通过：页面实际渲染中文标题、判断问题、答案和四个按钮；点击流程通过独立API黑盒确认。环境没有Python Playwright包和Chromium，无法运行Playwright；该限制已记录在web-blackbox.json，未伪称Playwright通过。执行者自身6 passed；未新增真实人工判断。

执行者交付的400项冻结输入0漂移，R4 manifest仍为3a047e886a8ad72e2b61efd9ec780aa2428b862afdadc22676da962187f343d4；代码/测试/报告manifest哈希一致。guard先于导入，SQLite原库只读。strace包含本地测试服务器的loopback连接和Unix nscd查询，无外部网络；未发送模型/嵌入/生产请求。

结论：Web展示交互工程任务通过。用户应把输出放在tmp等未冻结目录；本地人工判断仍不是专家审核，accepted=0、production_ready=false。
