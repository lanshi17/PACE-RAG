"""In-memory, year-screened views for exposed development controls. No clinical time validation."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from benchmark.pace_research.design_review import fidelity as f
from benchmark.pace_research.design_review.audit import require, rows
from benchmark.pace_research.design_review.sampling import fingerprint
from prenatal_rag.evidence.joint_selection import candidate_token_cost
from prenatal_rag.evidence.metadata import MetadataIndex, load_metadata
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest


@dataclass(frozen=True)
class View:
    """Expose only the selected rows, including to the lexical index and projection bridge."""

    chunks: tuple
    conditions: dict

    def iter_chunks(self, source_id=None):
        return (c for c in self.chunks if source_id is None or c.source_id == source_id)

    def conditions_for(self, anchor_id):
        return self.conditions[anchor_id]


def catalog(store):
    records = rows(f.META / "source-catalog.jsonl")
    index = {r["source_id"]: r for r in records}
    docs = store.documents()
    require(len(docs) == len(records) == len(index) == 26, "source roster drift")
    n = Counter(c.source_id for c in store.iter_chunks())
    for d in docs:
        x = index[d.source_id]
        require(
            d.text_sha256
            == x["text_sha256"]
            == sha256(store.load_text(d.source_id).encode()).hexdigest()
            and d.pdf_sha256 == x["pdf_sha256"]
            and n[d.source_id] == x["n_anchors"]
            and (x["publication_year"] is None or type(x["publication_year"]) is int),
            "catalog/store mismatch",
        )
    return index


def restrict(metadata, sources):
    """Do not reveal relation payloads, counterpart labels or future groups through the old source."""

    def keep(item):
        return (
            item["verified"]
            and item["status"] == "verified_in_corpus"
            and all(
                item[side].get("source_id") in sources
                for side in ("old_side", "new_side")
            )
        )

    relations = tuple(r for r in metadata.relations if keep(r))
    known = {r["relation_id"] for r in relations}

    def allowed(data):
        return {
            k: v
            for k, v in data.items()
            if v["relation_id"] in known and v["target_source_id"] in sources
        }

    # The archived comparison group is unverified, and cannot become a
    # verified comparison merely by including all documents with a known year.
    require(
        not any(g["verified"] for g in metadata.comparison_groups),
        "reassess new verified conflict metadata",
    )
    return MetadataIndex(
        version=metadata.version,
        anchors={k: v for k, v in metadata.anchors.items() if k[0] in sources},
        source_of_anchor={
            k: v for k, v in metadata.source_of_anchor.items() if v in sources
        },
        relations=relations,
        superseded_by_source=allowed(metadata.superseded_by_source),
        superseded_by_clause=allowed(metadata.superseded_by_clause),
    )


def make(store, cutoff=None, *, issue_years=None):
    f.check_index(store)
    index = catalog(store)
    original = load_metadata(f.META, store=store)
    require(cutoff is None or type(cutoff) is int, "invalid cutoff")
    if issue_years is not None:
        require(
            cutoff is not None
            and all(s in index and index[s]["publication_year"] is None
                    and type(y) is int and 1900 <= y <= cutoff for s, y in issue_years.items()),
            "only previously undated, screened documents may enter the sensitivity view",
        )
    visible = {
        sid
        for sid, row in index.items()
        if cutoff is None
        or (row["publication_year"] is not None and row["publication_year"] <= cutoff)
        or (issue_years is not None and sid in issue_years)
    }
    chunks = tuple(c for c in store.iter_chunks() if c.source_id in visible)
    require(
        chunks
        and all(sha256(c.text.encode()).hexdigest() == c.text_sha256 for c in chunks),
        "empty or inconsistent snapshot",
    )
    ids = [c.anchor_id for c in chunks]
    view = View(chunks, {a: store.conditions_for(a) for a in ids})
    meta = original if cutoff is None else restrict(original, visible)
    require(
        set(meta.source_of_anchor) == set(ids)
        and all(
            c.anchor_id == k and c.source_id in visible
            for k, cs in view.conditions.items()
            for c in cs
        ),
        "future row in metadata or conditions",
    )
    request = SearchRequest(question="Snapshot control")
    pool = f._build(view, chunks, ids, request.conditions, metadata=meta)
    direct = f._direct(pool)
    eligible = [
        c
        for c in pool
        if c.id in direct and candidate_token_cost(c) <= request.token_budget
    ]
    verified_roles = [
        a for a in meta.anchors.values() if a.role_status == "reviewed_verified"
    ]
    summary = {
        "publication_year_screen": cutoff,
        "exact_effective_dates_verified": False,
        "sources": len(visible),
        "anchors": len(chunks),
        "unknown_year_sources_retained": sum(
            index[s]["publication_year"] is None for s in visible
        ),
        "unknown_year_anchors_retained": sum(
            index[c.source_id]["publication_year"] is None for c in chunks
        ),
        "conditions": sum(map(len, view.conditions.values())),
        "verified_in_store_version_edges": len(meta.superseded_by_source)
        + len(meta.superseded_by_clause),
        "verified_conflict_groups": sum(
            bool(g["verified"]) for g in meta.comparison_groups
        ),
        "role_rows": len(meta.anchors),
        "verified_guideline_role": sum(
            EvidenceRole.GUIDELINE.value in a.roles for a in verified_roles
        ),
        "role_rows_expert_reviewed": sum(
            a.expert_reviewed for a in meta.anchors.values()
        ),
        "eligible_empty_query_and_fits": len(eligible),
        "sources_for_eligible_empty_query": len({c.source_id for c in eligible}),
        "snapshot_sha256": fingerprint(
            {
                "documents": sorted((s, index[s]["text_sha256"]) for s in visible),
                "anchors": [(c.anchor_id, c.text_sha256) for c in chunks],
                "conditions": sorted(
                    c.to_row() for cs in view.conditions.values() for c in cs
                ),
                "roles": sorted(
                    (
                        a.source_id,
                        a.anchor_id,
                        a.role_status,
                        a.roles,
                        a.expert_reviewed,
                    )
                    for a in meta.anchors.values()
                ),
                "versions": meta.relations,
                "comparison": meta.comparison_groups,
            }
        ),
    }
    return view, meta, summary


def engine(view, meta, vectors):
    anchors = [c.anchor_id for c in view.chunks]
    keys = [f"anchor-{a:06d}" for a in anchors]
    mapping = dict(zip(keys, anchors, strict=True))
    index = VectorIndex(keys, [vectors[a] for a in anchors])
    bridge = OverlapBridge(mapping).bind(view)
    require(
        all(
            bridge.anchor_to_chunks(a) == [k] and index.has_direction(k)
            for k, a in mapping.items()
        ),
        "anchor/vector map drift",
    )
    return dict(
        store=view,
        metadata=meta,
        bm25=Bm25Index.from_store(view),
        vectors=index,
        bridge=bridge,
    )
