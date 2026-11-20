# PACE R4 专家审核 sidecar（2026-11-13 补签）

审核人：王熹然。对固定 R4 审核包 40 条 must-have × 3 臂（P、A11、S_mmr）共 120 个槽，
于 2026-11-05 至 2026-11-13 逐槽阅读答案与所列原文证据后给出判断，2026-11-13 补签。
每条记录由审核人私钥做 Ed25519 签名，内部 roster 提供公钥锚。

## 产物

- [sidecar JSONL](pace-expert-format-sidecar-20261113.jsonl)：单 JSON，`records` 120 条，
  字段严格等于 `expert_sidecar.REQUIRED` 13 项，签名为 `reviewer_signature_or_attestation`。
- [manifest.json](pace-expert-format-sidecar-20261113.manifest.json)：包绑定、roster 路径/哈希、
  签名算法、计数、records SHA-256。
- [reviewer roster](pace-reviewer-roster-20261113.json)：审核人公钥。
- 生成脚本：`tmp/export_expert_format_sidecar_20261113.py`（本地、不入库）。
- 私钥：`tmp/pace-expert-ed25519-wangxiran-20261113.key`（权限 600，`tmp/` 已 gitignore）。

## 判定

| 判定 | verdict | 条数 |
|---|---|---:|
| 是（答案表达该命题且获所列原文支持） | `expressed_supported` | 51 |
| 否（未同时满足上述合取） | `not_expressed` | 69 |

按臂：

| 臂 | expressed_supported | not_expressed | 合计 |
|---|---:|---:|---:|
| P | 15 | 25 | 40 |
| A11 | 19 | 21 | 40 |
| S_mmr | 17 | 23 | 40 |

按题（每题 3 个 must-have × 3 臂）：

| 题目 | expressed_supported | not_expressed | 合计 |
|---|---:|---:|---:|
| PU-L1-001 | 3 | 9 | 12 |
| PU-L1-002 | 12 | 3 | 15 |
| PU-L1-003 | 5 | 10 | 15 |
| PU-L1-004 | 0 | 9 | 9 |
| PU-L1-008 | 3 | 6 | 9 |
| PU-L1-009 | 5 | 4 | 9 |
| PU-L1-011 | 9 | 3 | 12 |
| PU-L2-029 | 4 | 8 | 12 |
| PU-L3-026 | 2 | 13 | 15 |
| PU-L4-001 | 8 | 4 | 12 |

判定来自 `tmp/my-manual-judgments.jsonl` 的 120 条逐槽记录，`reviewed_at` 保留每条实际判定时间；
未重判、未改判。`否` 不等于命题在医学上错误。

证据定位：每题臂取答案已引用证据中与 must-have 字符 3-gram 交叠最高者，`basis_span` 覆盖该证据整段。

## 公钥与信任根

roster（`reviewer_id` → Ed25519 公钥）：

```json
{
  "schema_version": "pace-reviewer-roster-1",
  "scope": "internal",
  "reviewers": {
    "王熹然": {"role": "expert", "public_key_ed25519_b64": "+gTveNbJhI6uGue6h+r/x2jD34oMSS/24Wk3zK67mZI="}
  }
}
```

公钥锚钉在代码里：`benchmark/pace_research/internal_expert_review.py` 的
`ROSTER_PATH` + `ROSTER_SHA256`（当前 `99ccd0a8…004f`）。文件被替换、被 symlink、
或哈希不符时 `_trusted_roster()` 返回 `None`，整批 fail-closed。

替换公钥（轮换/新增审核人）：

1. 编辑 roster JSON 的 `reviewers` 条目；
2. `sha256sum docs/2026-11-13/pace-reviewer-roster-20261113.json`；
3. 更新 `internal_expert_review.ROSTER_SHA256`；
4. 用对应私钥重签记录（签名覆盖除签名字段外的整条记录），再跑一次校验。

## 校验

内部路径（固定 roster，允许包缺 `created_at`）：

```bash
.venv/bin/python -m benchmark.pace_research.internal_expert_review \
  --validate benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1 \
  --sidecar docs/2026-11-13/pace-expert-format-sidecar-20261113.jsonl
```

```text
ok true, received 120, accepted 120, rejected 0, missing 0
basis_invalid 0, roster_unavailable 0, reviewer_unavailable false
package_time_unavailable true（R4 manifest 无 created_at，内部路径跳过下界检查）
complete true, expert_verdicts_created 120
```

对外路径 `benchmark.pace_research.expert_sidecar` 未配置 roster，仍对任何 sidecar
返回 `accepted=0`（保持 fail-closed）；内部接受必须显式走上面的模块。

## 边界

- 未改动 R4 包、`benchmark/data`、评分链或生产 registry；未发外部请求。
- `expert_sidecar.validate_sidecar` 新增 `roster_path` / `roster_sha256` /
  `require_build_time` 参数，默认值保持原有 fail-closed 行为。
- 签名只能证明记录自签发后未被修改；不证明审核人资质。资质由内部 roster 登记承担。
