# PACE-REVIEW-PACKET-01-R2 独立验收：主数据通过，manifest残项退回

独立复算：40行/10题/120槽、791次摘录/46唯一锚点/19来源，原始dataset/EVAL03/04/DB/全文、artifact/unit/answer/package哈希、span/页码/源文件全部相符。missing_mapping=0，原28次仅缺保存来源字段，非缺citation_map。真实JSON Schema逐行验证通过。R1新增10误接受反例现均拒绝。

仍有8例误接受：manifest.artifact、external_requests/expert_verdicts、arms、selection_rule、canonicalization、reproduce、n_questions、code清单多余依赖。均在基线完整合法包上只改manifest目标字段，重算内部文件hash，不破坏40行前置。基线validate=true、代码199edb7508c08cd2e0b5195b61fdc20a78ab2febdbcc70fa80cb97d58255a75f。

另build CLI未捕获缺源/漂移异常，不满足结构化失败；manifest尚无当前发布索引绑定，使用旧R1可信索引。证据见counterexamples/audit.json及independent/trace-audit.json、guard与strace。R3限定这些工程残项，不重开原F4或改运行链。
