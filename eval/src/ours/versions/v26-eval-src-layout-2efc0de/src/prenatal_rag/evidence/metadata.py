"""原文依据元数据 sidecar v2：严格加载、关系索引与比较预期方。

版本：``pace-metadata-20261030-v1``（schema ``pace-metadata-schema-20261030-v2``）。

严格性：
- 必需字段、精确类型（bool 必须是 bool，拒绝 "false"/0/1）、枚举、未知字段；
- 重复锚点/关系 ID、悬空引用、矛盾状态显式失败；
- ``reviewed_verified`` 必须有依据 span 且哈希与原文一致；
- ``verified_in_corpus`` 必须能在证据库定位到新旧来源/锚点，且文本哈希一致；
- 未知字段或旧版本 sidecar 一律拒绝，不静默套用。

关系索引方向：旧来源/旧条款 → 替代来源/条款。整文替代覆盖该来源所有锚点；
条款替代只覆盖声明的目标条款。比较配置的预期方独立于实际召回。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "MetadataError",
    "MetadataIndex",
    "AnchorMetadata",
    "SUPPORTED_VERSION",
    "SCHEMA_VERSION",
    "load_metadata",
]

SUPPORTED_VERSION = "pace-metadata-20261030-v3"
SCHEMA_VERSION = "pace-metadata-schema-20261030-v3"

ROLE_STATUS = {"reviewed_verified", "reviewed_unknown", "unreviewed"}
# ``guideline`` is level-1 authoritative guidance; ``case_data`` is level-2
# case-report / case-series evidence. Frozen metadata generated before the
# rename still says ``observation``; normalize that legacy label on load.
ROLES = {"guideline", "case_data", "background"}
_LEGACY_ROLES = {"observation": "case_data"}
REL_TYPES = {"supersedes", "conflict"}
REL_SCOPES = {"whole_source", "clause"}
REL_STATUS = {"verified_in_corpus", "verified_target_missing", "unknown"}

_ANCHOR_FIELDS = {
    "source_id",
    "anchor_id",
    "text_sha256",
    "role_status",
    "roles",
    "role_basis",
    "annotation",
    "review",
    "page_start",
    "page_end",
    "char_start",
    "char_end",
}
_RELATION_FIELDS = {
    "relation_id",
    "type",
    "scope",
    "status",
    "verified",
    "old_side",
    "new_side",
    "basis",
    "reference",
    "effective_at",
    "unknown_reason",
}


class MetadataError(RuntimeError):
    """sidecar 与当前证据不一致或结构非法（发送前失败）。"""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _require_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise MetadataError(f"{name} 必须是 bool，得到 {value!r}")
    return value


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MetadataError(f"{name} 必须是非空字符串，得到 {value!r}")
    return value


def _require_int(value: Any, name: str) -> int:
    if type(value) is not int:
        raise MetadataError(f"{name} 必须是 int，得到 {value!r}")
    return value


@dataclass(frozen=True)
class AnchorMetadata:
    source_id: str
    anchor_id: int
    text_sha256: str
    role_status: str
    roles: tuple[str, ...]
    role_basis: tuple[Mapping[str, Any], ...]
    expert_reviewed: bool
    agent_authored: bool


@dataclass
class MetadataIndex:
    version: str
    anchors: dict[tuple[str, int], AnchorMetadata]
    relations: tuple[Mapping[str, Any], ...] = ()
    comparison_groups: tuple[Mapping[str, Any], ...] = ()
    superseded_by_source: dict[str, Mapping[str, Any]] = field(default_factory=dict)
    superseded_by_clause: dict[tuple[str, int], Mapping[str, Any]] = field(default_factory=dict)
    comparison_sides: dict[tuple[str, int], tuple[str, str]] = field(default_factory=dict)
    source_of_anchor: dict[int, str] = field(default_factory=dict)

    # ── 角色 ────────────────────────────────────────────────────────────
    def role_for(self, source_id: str, anchor_id: int) -> tuple[tuple[str, ...], str]:
        item = self.anchors.get((source_id, anchor_id))
        if item is None:
            return (), "unreviewed"
        if item.role_status != "reviewed_verified":
            return (), item.role_status
        return item.roles, "reviewed_verified"

    # ── 版本 ────────────────────────────────────────────────────────────
    def version_for(self, source_id: str, anchor_id: int) -> Mapping[str, Any] | None:
        clause = self.superseded_by_clause.get((source_id, anchor_id))
        if clause:
            return dict(clause)
        whole = self.superseded_by_source.get(source_id)
        return dict(whole) if whole else None

    # ── 比较 ────────────────────────────────────────────────────────────
    def comparison_for(self, source_id: str, anchor_id: int) -> tuple[str, str] | None:
        return self.comparison_sides.get((source_id, anchor_id))

    def comparison_requirements(self) -> dict[str, tuple[frozenset[str], bool, str]]:
        return {
            str(group["group_id"]): (
                frozenset(side["side"] for side in group["expected_sides"]),
                bool(group.get("verified")),
                str(group.get("reason") or ""),
            )
            for group in self.comparison_groups
        }

    def comparison_group_for_question(self, question_id: str) -> str | None:
        for group in self.comparison_groups:
            if question_id in (group.get("question_ids") or []):
                return str(group["group_id"])
        return None


def _check_basis(text: str, basis: Mapping[str, Any], label: str) -> str:
    start = _require_int(basis.get("char_start"), f"{label}.char_start")
    end = _require_int(basis.get("char_end"), f"{label}.char_end")
    if not (0 <= start < end <= len(text)):
        raise MetadataError(f"{label} span 越界: [{start},{end}) len={len(text)}")
    if _sha(text[start:end]) != _require_str(basis.get("basis_sha256"), f"{label}.basis_sha256"):
        raise MetadataError(f"{label} 依据哈希与原文不符")
    quote = basis.get("quote")
    if not isinstance(quote, str) or quote != text[start:end]:
        raise MetadataError(f"{label} 引文与 span 切片不一致")
    return quote


def load_metadata(directory: Path, *, store: Any | None = None) -> MetadataIndex:
    directory = Path(directory)
    schema_path = directory / "schema.json"
    if not schema_path.is_file():
        raise MetadataError(f"缺少 schema.json: {schema_path}")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if schema.get("sidecar_version") != SUPPORTED_VERSION:
        raise MetadataError(f"不支持的 sidecar 版本: {schema.get('sidecar_version')!r}")
    if schema.get("schema_version") != SCHEMA_VERSION:
        raise MetadataError(f"不支持的 schema 版本: {schema.get('schema_version')!r}")

    owned_store = None
    if store is None:
        from prenatal_rag.evidence_store import EvidenceStore

        owned_store = EvidenceStore(Path("eval/src/benchmark/data/evidence_store"), read_only=True)
        store = owned_store
    try:
        return _load_metadata_body(directory, store)
    finally:
        if owned_store is not None:
            owned_store.close()


def _load_metadata_body(directory: Path, store: Any) -> MetadataIndex:
    texts = {chunk.anchor_id: chunk for chunk in store.iter_chunks()}
    source_of = {aid: chunk.source_id for aid, chunk in texts.items()}

    anchors_path = directory / "anchor-metadata.jsonl"
    if not anchors_path.is_file():
        raise MetadataError("缺少 anchor-metadata.jsonl")
    anchors: dict[tuple[str, int], AnchorMetadata] = {}
    for line in anchors_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        unknown = set(raw) - _ANCHOR_FIELDS
        if unknown:
            raise MetadataError(f"锚点记录含未知字段: {sorted(unknown)}")
        source_id = _require_str(raw.get("source_id"), "source_id")
        anchor_id = _require_int(raw.get("anchor_id"), "anchor_id")
        key = (source_id, anchor_id)
        if key in anchors:
            raise MetadataError(f"重复锚点: {key}")
        chunk = texts.get(anchor_id)
        if chunk is None or source_of[anchor_id] != source_id:
            raise MetadataError(f"锚点与证据库身份不符: {key}")
        if _sha(chunk.text) != _require_str(raw.get("text_sha256"), "text_sha256"):
            raise MetadataError(f"锚点文本哈希不符: {key}")
        status = _require_str(raw.get("role_status"), "role_status")
        if status not in ROLE_STATUS:
            raise MetadataError(f"非法 role_status: {status}")
        raw_roles = raw.get("roles")
        if not isinstance(raw_roles, list):
            raise MetadataError(f"非法 roles: {raw_roles!r}")
        roles = [_LEGACY_ROLES.get(role, role) for role in raw_roles]
        if any(role not in ROLES for role in roles):
            raise MetadataError(f"非法 roles: {raw_roles!r}")
        if status == "reviewed_unknown" and roles:
            raise MetadataError(f"reviewed_unknown 不得携带已核实角色: {key}")
        basis = raw.get("role_basis")
        if not isinstance(basis, list):
            raise MetadataError(f"role_basis 必须是数组: {key}")
        if status == "reviewed_verified" and not basis:
            raise MetadataError(f"reviewed_verified 必须有依据: {key}")
        for item in basis:
            if not isinstance(item, Mapping):
                raise MetadataError(f"role_basis 元素必须是对象: {key}")
            if item.get("anchor_id") is not None and _require_int(
                item.get("anchor_id"), f"{key}.role_basis.anchor_id"
            ) != anchor_id:
                raise MetadataError(f"role_basis.anchor_id 与锚点不一致: {key}")
            _check_basis(chunk.text, item, f"{key} role_basis")
            kind = _LEGACY_ROLES.get(item.get("kind"), item.get("kind"))
            if kind not in ROLES:
                raise MetadataError(f"非法依据类型: {item.get('kind')!r}")
        annotation = raw.get("annotation")
        if not isinstance(annotation, Mapping) or set(annotation) != {
            "agent_authored",
            "expert_reviewed",
        }:
            raise MetadataError(f"annotation 结构非法: {key}")
        normalized_basis = tuple(
            {**item, "kind": _LEGACY_ROLES.get(item.get("kind"), item.get("kind"))}
            for item in basis
        )
        anchors[key] = AnchorMetadata(
            source_id=source_id,
            anchor_id=anchor_id,
            text_sha256=raw["text_sha256"],
            role_status=status,
            roles=tuple(roles),
            role_basis=normalized_basis,
            expert_reviewed=_require_bool(annotation["expert_reviewed"], "expert_reviewed"),
            agent_authored=_require_bool(annotation["agent_authored"], "agent_authored"),
        )

    relations: list[Mapping[str, Any]] = []
    rel_path = directory / "relations.jsonl"
    if rel_path.is_file():
        seen: set[str] = set()
        for line in rel_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rel = json.loads(line)
            unknown = set(rel) - _RELATION_FIELDS
            if unknown:
                raise MetadataError(f"关系含未知字段: {sorted(unknown)}")
            rid = _require_str(rel.get("relation_id"), "relation_id")
            if rid in seen:
                raise MetadataError(f"重复关系 ID: {rid}")
            seen.add(rid)
            if rel.get("type") not in REL_TYPES:
                raise MetadataError(f"非法关系类型: {rel.get('type')!r}")
            if rel.get("scope") not in REL_SCOPES:
                raise MetadataError(f"非法关系范围: {rel.get('scope')!r}")
            status = _require_str(rel.get("status"), "status")
            if status not in REL_STATUS:
                raise MetadataError(f"非法关系状态: {status}")
            verified = _require_bool(rel.get("verified"), "verified")
            if status == "unknown" and verified:
                raise MetadataError(f"unknown 关系不得 verified: {rid}")
            if status != "unknown" and not verified:
                raise MetadataError(f"非 unknown 关系必须 verified: {rid}")
            for side in ("old_side", "new_side"):
                side_payload = rel.get(side)
                if not isinstance(side_payload, Mapping):
                    raise MetadataError(f"{rid}.{side} 必须是对象")
                _require_str(side_payload.get("source_id"), f"{rid}.{side}.source_id")
            if verified:
                new_source = rel["new_side"]["source_id"]
                for label in ("basis", "reference"):
                    detail = rel.get(label)
                    if detail is None:
                        if label == "basis":
                            raise MetadataError(f"{rid} 缺原文依据")
                        continue
                    if not isinstance(detail, Mapping):
                        raise MetadataError(f"{rid}.{label} 必须是对象")
                    anchor = _require_int(detail.get("anchor_id"), f"{rid}.{label}.anchor_id")
                    chunk = texts.get(anchor)
                    if chunk is None or chunk.source_id != new_source:
                        raise MetadataError(f"{rid}.{label} 锚点不存在或不属于新端来源")
                    _check_basis(chunk.text, detail, f"{rid}.{label}")
                    declared = detail.get("text_sha256")
                    if declared is not None and declared != _sha(chunk.text):
                        raise MetadataError(f"{rid}.{label} 依据锚点全文哈希不符")
            if verified:
                # 所有 verified 模式（含 verified_target_missing）的在库端都强制校验。
                for side in ("old_side", "new_side"):
                    side_payload = rel[side]
                    in_corpus = _require_bool(side_payload.get("in_corpus"), f"{rid}.{side}.in_corpus")
                    if not in_corpus:
                        continue
                    source_id = side_payload["source_id"]
                    anchor_id = side_payload.get("anchor_id")
                    if anchor_id is not None:
                        chunk = texts.get(_require_int(anchor_id, f"{rid}.{side}.anchor_id"))
                        if chunk is None or chunk.source_id != source_id:
                            raise MetadataError(f"{rid}.{side} 锚点/来源不匹配")
                    elif source_id not in {chunk.source_id for chunk in texts.values()}:
                        raise MetadataError(f"{rid}.{side} 来源不在语料")
                    expected_hash = side_payload.get("text_sha256")
                    if expected_hash is None:
                        raise MetadataError(f"{rid}.{side} 缺少 text_sha256（在库端必须绑定）")
                    try:
                        document_text = store.load_text(source_id)
                    except Exception as exc:  # noqa: BLE001
                        raise MetadataError(f"{rid}.{side} 无法读取来源文本") from exc
                    if _sha(document_text) != expected_hash:
                        raise MetadataError(f"{rid}.{side} 文本哈希不符")
            relations.append(rel)
    else:
        raise MetadataError("缺少 relations.jsonl")

    groups: list[Mapping[str, Any]] = []
    cmp_path = directory / "comparison-config.json"
    if cmp_path.is_file():
        cfg = json.loads(cmp_path.read_text(encoding="utf-8"))
        for group in cfg.get("groups") or []:
            gid = _require_str(group.get("group_id"), "group_id")
            sides = group.get("expected_sides") or []
            if len({side.get("side") for side in sides}) != len(sides):
                raise MetadataError(f"比较组 {gid} 的 side 重复")
            _require_bool(group.get("verified"), f"{gid}.verified")
            groups.append({"group_id": gid, "expected_sides": sides,
                           "verified": group["verified"], "reason": str(group.get("reason") or ""),
                           "question_ids": list(group.get("question_ids") or [])})

    superseded_source: dict[str, Mapping[str, Any]] = {}
    superseded_clause: dict[tuple[str, int], Mapping[str, Any]] = {}
    for rel in relations:
        if rel["type"] != "supersedes" or not rel["verified"]:
            continue
        old = rel["old_side"]
        if not old.get("in_corpus"):
            continue
        payload = {
            "relation_id": rel["relation_id"],
            "scope": rel["scope"],
            "target_source_id": rel["new_side"]["source_id"],
            "target_anchor_id": rel["new_side"].get("anchor_id"),
            "basis_text": (rel.get("basis") or {}).get("quote"),
        }
        if rel["scope"] == "whole_source":
            superseded_source[old["source_id"]] = payload
        else:
            if old.get("anchor_id") is None:
                raise MetadataError(f"{rel['relation_id']} 条款替代缺旧锚点")
            superseded_clause[(old["source_id"], int(old["anchor_id"]))] = payload

    comparison_sides: dict[tuple[str, int], tuple[str, str]] = {}
    for group in groups:
        for side in group["expected_sides"]:
            source_id = side.get("source_id")
            if not source_id:
                continue
            for anchor_id, chunk in texts.items():
                if chunk.source_id == source_id:
                    comparison_sides[(source_id, anchor_id)] = (group["group_id"], side["side"])

    return MetadataIndex(
        version=SUPPORTED_VERSION,
        anchors=anchors,
        relations=tuple(relations),
        comparison_groups=tuple(groups),
        superseded_by_source=superseded_source,
        superseded_by_clause=superseded_clause,
        comparison_sides=comparison_sides,
        source_of_anchor=source_of,
    )
