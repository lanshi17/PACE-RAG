# PACE-RUNTIME-RO-01-R2：仅补驱动硬守卫与先决源码绑定

状态：发布。DSH同一单任务实施，Codex独立验收。先读R1-review与对应review.json/driver-guards.json（真实反例，无实际写入/发网）。**当前54运行源码全部冻结**，不再改原4源码。仅允许改`benchmark/pace_research/runtime_ro01_local.py`、`tests/test_pace_runtime_ro01.py`或新增独立守卫/测试；旧test已有用例保持，新用例可增。R2 release绑定冻结范围。旧2149输入、额外104文件、所有已交付/评审/失败产物/说明/试验均保留，不改删不移动。

只修3点，不重做选择器/只读API/评分/预算：

1. 驱动硬拒绝原evidence_store树的写open（包括DB与texts）及mkdir/remove/rename/chmod等文件变更，操作前拒绝。已有网络DNS/connect/sendto保护保留。驱动内硬禁止任何未受保护子进程启动（subprocess.Popen、os.system/posix_spawn/exec等本项目使用入口）；禁止直接赋0冒充统计。可选直接禁止子进程，CLI外层strace -f独立覆盖；不要禁止正常HTTP服务线程。加入安全反例：用sys.audit发事件而不真正修改原库/联网，或在临时复制树实际验证。反例应证明旧版本失败、新版本拒绝。
2. 先决和最终report均写入driver/test/新guard等新增源码相对路径+SHA256，与当前54完整map并列；先决report必须执行实际对应检查且exit0，门禁acceptance绑定该报告path/hash。报告生成后若任何对应源码变化，必须fail-closed或新目录重新做先决，不能事后把manifest当前hash替代旧报告。manifest对报告内hash/当前源码做自检。
3. 保持完整15body保存，驱动增加三类实际system/user消息与包/答案构建的canonical消息比对（答案Judge及安全Judge也比，不只reserve自洽）；区别canonical JSON摘要和newline join reserve摘要。独立R1已经证实全部15实际正确，故是补检查证据，勿改消息内容。

准备完成再正式一次新执行：`runtime/pace-runtime-ro01-r2-20261102-v1/`，新说明`docs/2026-11-02/pace-runtime-ro-01-r2-delivery.md`；全新`local-ro01r2-`唯一id，已有目录拒绝不清理，失败保留另新版本。正常gated15请求/15预留/15结算/6completed；另生成429 1/5及安全非法9/2，5个真正完整门禁反例保持。全部只loopback假key。当前54与选择/600哈希未变，无须盲目重复跑已通过21项（可引用R1独立21项对应hash）；仅新守卫/绑定/驱动检查相关测试和正式CLI，外层strace -f + SQL trace +原库写守卫。环境显式使用LITELLM_LOCAL_MODEL_COST_MAP=True、PYTHONDONTWRITEBYTECODE=1、TIKTOKEN_CACHE_DIR为diagnostics/pace-diag02ar3-20261031-v1/runtime/tiktoken-cache，避免冷tokenizer下载等待。用job_output实际完成通知，不sleep40/70/80。

交付前冻结输入/额外文件/当前54/旧54快照/原探针/DB与26原文hash/stat/旁文件全部一致。准确manifest，声明早期v1重复删除重建不被洗掉，本轮新id封存不重开。零PACE生产模型/嵌入/探针/批次，20USD未授权，无commit/push；助手Qwen路由授权沿用，crossblock blocked，production_ready=false。完成退出等待独立验收。
