# PACE-COORD-LEDGER-02 独立验收：退回 R1

16项交付自测通过，冻结输入/源码无漂移；纯账本范围仍不通过。独立证据：`benchmark/results/pace_research/runtime/pace-coord-ledger02-review-20261102-v1/`，含 guard/strace、源码副本和全新临时案例。

独立失败项：

1. 构造器先对外部manifest调用 `validate_manifest`，再深拷贝；外部清空原始 `blocks` 后，内部 `v["blocks"]` 也为空，下一reserve抛 ValueError 且未进入统一halt。校验必须基于不可变深拷贝，所有非法输入统一 fail-closed。
2. 同一pending handle 可重复 `bind_local`，第二个绑定覆盖/追加成功，违反一次绑定和真实本地序约束。
3. `settle(sent_status="MAYBE", actual=.01, exact=False, upper_bound=False)` 被接受，无法区分三态且 exact/upper 标签不自洽；必须严格校验 sent ∈ {sent, not_sent, unknown}，actual/usage/标签关系一致。
4. 封存 `coord-closed.json` 写失败时，`closed` journal事件已经追加、内存status已closed且锁仍占用，导致缺封存文件的历史状态；封存写入应先准备并原子替换，失败保守 halted/abnormal，不能写 closed 事件后假装成功。
5. checkpoint 写失败后事件可能已追加；应保持可验证的保守 pending/unknown/tip，或回滚事件与checkpoint一致，inspect拒绝不一致，不能返回已知金额而继续可用。
6. 只读inspect允许对 halt 后伪造并重新哈希的 reserve 事件重放，状态虽 halted 但 requests 增长；状态机必须在 halt/closed 后拒绝任何后续reserve/bind/settle（除合法closed事件），并校验事件成员、next_index与请求唯一。
7. `inspect`/registry只读修复需覆盖正常完整运行和异常封存两类，旧事件不能通过缺少closed/错误snapshot/重哈希绕过。

初始 probe 中把 tag 与registry目录复用导致的 FileExistsError 不是实现缺陷，已在新独立案例中更正；该修正不改变上述结论。不得修改旧交付或把父COORD/R1写成通过。下一步仅修以上账本问题；公共编排、来源透传和309运行继续阻塞。
