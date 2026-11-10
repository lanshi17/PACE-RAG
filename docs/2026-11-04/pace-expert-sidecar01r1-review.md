# PACE-EXPERT-SIDECAR-01-R1 独立复核：身份绕过已封堵，报告/签名残项退回

R1撤销了调用方roster参数；独立伪造120条记录的攻击现全部 `accepted=0`, `complete=false`, `pending=120`, `roster_unavailable=120`。未知sidecar版本、test_only、bool索引、缺时区、1900时间和未来时间均拒绝；API不再接受roster_path。R4保持未改。

仍有机械缺口：`reviewer_signature_or_attestation` 只检查非空字符串，没有密码学验证；当前绝无合法accepted路径，故其不可被利用来实际accepted，但不能宣称完成签名验证。恶意slot_id/verdict使用list触发未捕获于逐项处理的TypeError，导致 `received=1`、`rejected=0`，结构化报表计数不完整。单个non-object记录虽 rejected=1，却 `roster_unavailable=0`。manifest文件mtime被回拨可改变同一sidecar错误类别（其余仍拒绝），时间参考不应依赖可变mtime。

详细复现见本目录attack/residual audit和pytest guard。R2仅要求用标准公钥签名正确验证、稳健计数/报告和稳定包时间，不扩展真实专家/roster任务。没有可信公开密钥/roster，生产 accepted 必须继续关闭。
