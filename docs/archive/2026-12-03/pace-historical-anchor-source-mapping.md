# 历史对照：三处编号不一致的来源映射

对[上一轮发现的三处不同锚点](pace-historical-comparison-anchor-provenance.md)，按 `source_id` 查找清单，并核对 PACE 本地证据正文头中的 `SOURCE_URL` 和 `SOURCE_SHA256`、对照清单中的 URL 和 `raw_sha256`，以及本地原始文件的实际 SHA-256。三处的声明 URL 与哈希均对应，且原始文件实际哈希与声明一致：

| 来源 | PACE 本地证据锚点 | 对照侧清单锚点 | 原始文件 SHA-256 |
|---|---:|---:|---|
| FDA-ultrasound-imaging | 684 | 683 | `289e40b0deb07f2afcc0b6f5aea736e96db053dc8ddc33ad4f584f57a976789c` |
| PMC-3410507 | 686 | 684 | `bb3fa12cd03a1b4886c224dff237d2acc7306e43187e0c02a1144f60d24fe325` |
| PubMed-24258515 | 688 | 685 | `f080dab247371d4d3e85f013713311add6aa9f09671ffaaee86db90629cc1d08` |

这些检查支持三处编号分别指向同一原始来源的映射，解释了此前 29 次锚点与清单直接比较不一致。它们不是对整个语料的逐项验证：PACE 证据正文包含来源头和页面标记，三条正文的完整文本哈希与清单的 `text_sha256` 均不相同。原始文件哈希一致也不保证两侧提取、分块、索引内容或召回结果一致；正文头记录的是来源声明，不能替代提取过程验证。历史对照仍不足以证明同语料、公平比较或框架优势。

本地证据库 `tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store/evidence.sqlite3` SHA-256 为 `9d46a64bd0dfe665334fcc194e9d63bd9000acef38e2b40e6dacb40309094736`；清单及历史比较文件哈希见上一轮报告。本检查仅使用本地文件，没有请求外部服务。
