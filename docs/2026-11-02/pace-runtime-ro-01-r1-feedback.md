# R1执行中的独立反馈

评审停止attempt17以便在正式交付前纳入以下已复现反例；不是完成，也不要求重做已通过检查。R1继续执行，父task/release/冻结边界不变，原产物不删不覆盖，scratch1/2/3试验也保留。

独立`cleanup-finally.py`使用真实原库只读store，仅注入依赖异常：run_local的stub.stop抛错、第二次_assert_readonly_store后检抛错，各导致1个store漏关。证据已保存于review supplement。当前R1虽然补了初始化的except，正常finally仍旧stop→assert→close串行；初始化except也是stop→close串行。请满足R1原要求：即使stop/postcheck/其他清理抛错，也保证close；不要仅修happy path。_Stub构造若抛错也应在store保护内。建议让store取得后立即进入资源作用域，清理层再嵌套finally，避免每新增初始化项再漏一处。不要改评分/请求语义。

顺便复核run_gate._verify_metadata新加的con.execute(PRAGMA query_only)当前在try/finally之前；若它失败，con也漏关。让连接成功后的初始化受finally保护，增加错误注入测试。readonly库构造自身已有失败close，勿破坏。

独立scratch（原库写操作守卫已开）API7/原test18/full gated15/600哈希已通过；R1本轮只需检查修订相关项及正式新本地证据，避免盲目重复。新driver现无spec_for属内部重构，评审已用冻结spec独立构造，不要求恢复它。重点收尾完整15body全部三类/5个真反例/初始化与清理错误覆盖/600逐项/guard实际反例/strace/冻结自检/准确manifest。

不要把/tmp作为需要跨工具读取的试验产物：你的bash工具每次bwrap临时/tmp独立。新试验用repo/tmp下唯一子目录，失败保留，别重复使用已执行batch ID；最终out不存在才执行，存在则新版本目录，保留并登记来源。源码准备完整再运行，不rm -rf。

结束交付一次并退出供独立验收。零生产请求/探针/批次，20USD未授权，整体production_ready=false。
