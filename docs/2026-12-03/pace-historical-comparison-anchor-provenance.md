# 历史跨框架对照的锚点对应检查

本检查只读取历史共享来源对照输入，不调用网络或模型。按照每条 PACE 选中片段的 `(anchor_id, source_id)` 查找 ReMe 输入的锚点清单：787 条片段出现次数中，758 次的锚点和来源均对应；22 次的锚点不在清单中；7 次的锚点存在，但清单中的来源不同。后两类合计涉及 8 道题、3 个不同锚点。数字按片段出现次数计，并非不同文档数。

例如，历史比较中 `PU-L4-001` 有 anchor 684、来源 `FDA-ultrasound-imaging` 的 PACE 片段，而清单中 684 对应 `PMC-3410507`。不同构建过程可能分别分配锚点编号，这个结果本身不能证明内容错误；它说明不能以数字锚点作为共同身份，也不能仅因来源名出现在清单中就证明同一语料或内容已经对齐。

`build_paired_cases` 对 PACE 片段检查来源是否出现在清单的来源集合中，没有逐项验证 PACE 的锚点与清单来源相同。由于本批材料中编号空间实际不一致，直接要求编号相等会错误拒绝这些历史材料；未来比较应先建立按来源身份和内容哈希验证的跨索引映射，并分别绑定实际索引和语料版本。现有代码对选中片段的检查不足以单独证明完整语料一致。此结果进一步支持此前撤回的跨框架优势结论，不能推断任何一方准确率高低。

检查输入 SHA-256：

- `tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json`: `35b2eb2fd6d488790cac69e398e7a831f41002957bf1e4e80c972f44a6f870e5`
- `tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json`: `6d500c0abf522d0392d21dc8bd4d95210e3ea336a770705276e67ce981279b57`
- `tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json`: `1e5ec976c501863859a5d1f521c4f1d7cb7a59f271dce1fc6492e76a131f9b58`
