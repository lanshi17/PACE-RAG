from __future__ import annotations

import json
import asyncio
from unittest.mock import patch

import pytest

from reme_pace_adapter.facets import (
    RemePlusFragment,
    decompose_question,
    plan_search_facets,
    rerank_reme_context,
)
from reme_pace_adapter.pipeline import (
    EvidenceStoreBackend,
    HttpReMeBackend,
    ReMeSdkBackend,
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    ReMeSearchResponse,
    AnswerGateError,
    audit_reme_plus_answer,
    finalize_with_fallback,
    normalize_reme_search_response,
    _split_reme_read_text,
    _fragment_supplemental_hits,
    _topic_context_for_chunk,
    _answer_contract,
)
from prenatal_rag.evidence_store import EvidenceStore


class FakeBackend:
    def __init__(self, rows: dict[str, list[dict]]) -> None:
        self.rows = rows
        self.queries: list[str] = []

    def search(self, *, query: str, limit: int, **kwargs):
        self.queries.append(query)
        return ReMeSearchResponse(
            query=query,
            hits=tuple(self.rows.get(query, [])[:limit]),
            metadata={"source": "fake"},
        )


def hit(path: str, text: str, score: float = 0.0) -> dict:
    return {"path": path, "text": text, "score": score}


def test_pipeline_defaults_to_one_supplemental_source_per_query() -> None:
    assert ReMePlusPipelineConfig().supplemental_sources_per_query == 1
    assert ReMePlusPipelineConfig(supplemental_sources_per_query=2).supplemental_sources_per_query == 2


def test_fgr_answer_contract_preserves_urgent_referral_trigger() -> None:
    question = "How is fetal growth restriction evaluated and reported at the mid-trimester scan?"
    fragment = RemePlusFragment(
        id="1:1",
        text="Abnormal biometry and absent/reversed end-diastolic flow should prompt urgent referral.",
        source_id="fgr-guideline",
    )
    context = rerank_reme_context(question, [fragment])
    contract = _answer_contract(context, degraded=False)
    assert "urgent/emergency referral" in contract
    assert "不得将该触发条件弱化为一般随访" in contract


def test_nt_crl_measurement_contract_binds_numeric_range() -> None:
    question = "What crown-rump length (CRL) range is required when measuring nuchal translucency (NT)?"
    fragment = RemePlusFragment(
        id="1:1",
        text="For NT measurement, the best-quality CRL is between 45 and 84 mm.",
        source_id="nt-guideline",
    )
    context = rerank_reme_context(question, [fragment])
    contract = _answer_contract(context, degraded=False)
    assert "CRL 范围" in contract
    assert "45–84 mm" in contract


def test_biometry_contract_preserves_per_measurement_image_and_dating_fallback() -> None:
    question = (
        "Which fetal biometric parameters can be routinely measured at the mid-trimester scan "
        "for assessment of fetal size?"
    )
    fragment = RemePlusFragment(
        id="1:1",
        text=(
            "BPD, HC, AC and FL can be measured routinely for assessment of fetal size. "
            "An image should be obtained to document each measurement. "
            "If not previously dated, HC or HC plus FL can be used for dating after 14 weeks."
        ),
        source_id="midtrimester-guideline",
    )
    context = rerank_reme_context(question, [fragment])
    contract = _answer_contract(context, degraded=False)

    assert "每项测量都应获取并记录一张图像" in contract
    assert "HC单独或HC+FL" in contract
    assert "14周以后" in contract
    assert "不扩展到测量操作细节、EFW公式或一般质量管理" in contract


def test_transventricular_contract_preserves_evidence_bound_threshold_and_plane_ownership() -> None:
    question = "Which structures should be assessed in the transventricular plane?"
    fragment = RemePlusFragment(
        id="513:1",
        text=(
            "The calvarium is oval in the transventricular plane. Measure the ventricular atrium; "
            "a width below 10 mm is normal. Thalami are landmarks of the transthalamic plane."
        ),
        source_id="CNS-guideline",
    )
    context = rerank_reme_context(question, [fragment])
    contract = _answer_contract(context, degraded=False)

    assert "椭圆" in contract
    assert "<10 mm" in contract
    assert "transthalamic plane" in contract


def test_midtrimester_timing_contract_preserves_normal_first_trimester_continuation() -> None:
    question = "When should the routine mid-trimester fetal ultrasound scan be performed?"
    fragment = RemePlusFragment(
        id="263:1",
        text=(
            "If the first-trimester scan is normal, then a standard mid-trimester scan should still be offered. "
            "It is performed between 18 and 24 weeks depending on technical considerations and local legislation."
        ),
        source_id="midtrimester-guideline",
    )
    context = rerank_reme_context(question, [fragment])
    contract = _answer_contract(context, degraded=False)

    assert "即使早孕期扫描正常，仍应提供中孕期扫描" in contract
    assert "约18–24周" in contract
    assert "当地法规/立法" in contract


def test_normalize_reme_search_response_accepts_job_metadata_results() -> None:
    payload = {
        "success": True,
        "answer": "ignored rendering",
        "metadata": {"results": [hit("digest/a.md", "alpha")]},
    }

    result = normalize_reme_search_response(payload, query="alpha")

    assert result.query == "alpha"
    assert result.hits[0]["path"] == "digest/a.md"
    assert result.metadata["success"] is True


def test_http_reme_backend_posts_search_job_and_authenticates_without_exposing_key() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"metadata": {"results": [hit("digest/a.md", "alpha")]}}).encode()

    backend = HttpReMeBackend("http://reme.local:2333", api_key="secret-token", timeout_seconds=2)
    with patch("urllib.request.urlopen", return_value=Response()) as urlopen:
        result = backend.search(query="alpha", limit=3)

    request = urlopen.call_args.args[0]
    assert request.full_url == "http://reme.local:2333/search"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert json.loads(request.data) == {"query": "alpha", "limit": 3}
    assert "secret-token" not in json.dumps(result.metadata)


def test_http_reme_backend_reads_workspace_path_with_same_authentication() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"success": True, "answer": "# Evidence 1\n\nfull"}).encode()

    backend = HttpReMeBackend("http://reme.local:2333", api_key="secret-token", timeout_seconds=2)
    with patch("urllib.request.urlopen", return_value=Response()) as urlopen:
        payload = backend.read(path="digest/anchors/1.md")

    request = urlopen.call_args.args[0]
    assert request.full_url == "http://reme.local:2333/read"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert json.loads(request.data) == {"path": "digest/anchors/1.md"}
    assert payload["success"] is True


def test_http_reme_backend_traverses_bounded_paths_with_same_authentication() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {
                    "success": True,
                    "answer": {
                        "seeds": ["digest/wiki/index.md"],
                        "nodes": [{"id": "digest/wiki/linked.md", "path": "digest/wiki/linked.md", "depth": 1}],
                        "edges": [],
                    },
                }
            ).encode()

    backend = HttpReMeBackend("http://reme.local:2333", api_key="secret-token", timeout_seconds=2)
    with patch("urllib.request.urlopen", return_value=Response()) as urlopen:
        payload = backend.traverse(path="digest/wiki/index.md", depth=1, direction="both")

    request = urlopen.call_args.args[0]
    assert request.full_url == "http://reme.local:2333/traverse"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert json.loads(request.data) == {
        "path": "digest/wiki/index.md",
        "depth": 1,
        "direction": "both",
    }
    assert payload.nodes[0]["path"] == "digest/wiki/linked.md"


def test_pipeline_preserves_native_context_and_adds_uncovered_facet_from_reme() -> None:
    backend = FakeBackend(
        {
            "What is the minimum examination, and how should it be applied in practical application?": [
                hit("digest/anchors/1.md", "# Evidence 1\n\nMinimum examination includes the fetal head.")
            ],
            "how should it be applied in practical application": [
                hit("digest/anchors/2.md", "# Evidence 2\n\nApply the examination using the local protocol.")
            ],
        }
    )
    pipeline = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=4, max_candidates=8, context_budget=512),
        source_manifest={1: "guideline-a", 2: "guideline-b"},
    )

    result = pipeline.run("What is the minimum examination, and how should it be applied in practical application?")

    assert [fragment.id for fragment in result.native_fragments] == ["1:1"]
    assert {fragment.id for fragment in result.context.ordered_fragments} == {"1:1", "2:1"}
    assert result.added_fragment_ids == ("2:1",)
    assert not result.search_failures
    assert result.context.unmatched_facets
    assert result.trace[-1]["stage"] == "answer_contract"
    assert result.budget["within_budget"] is True
    assert "起草前逐项检查" in result.answer_contract
    assert "候选证据" in result.answer_contract
    assert "首要鉴别征象" not in result.answer_contract


def test_differential_question_plan_adds_search_queries_without_inventing_answer_facets() -> None:
    question = "For a fetal echogenic chest mass, how can CPAM type III be differentiated from pulmonary sequestration?"

    answer_facets = decompose_question(question)
    search_facets = plan_search_facets(question)

    assert answer_facets == (question,)
    assert search_facets[0] == question
    assert len(search_facets) >= 3
    assert any("hybrid" in query.casefold() or "overlap" in query.casefold() for query in search_facets[1:])
    assert any("CVR" in query or "hydrops" in query.casefold() for query in search_facets[1:])

    guideline_comparison = "How do ISUOG and Chinese guidelines differ in their minimum requirements?"
    assert plan_search_facets(guideline_comparison) == decompose_question(guideline_comparison)


def test_pipeline_fragments_long_native_hits_and_adds_targeted_differential_evidence() -> None:
    question = "For a fetal echogenic chest mass, how can CPAM type III be differentiated from pulmonary sequestration?"
    search_facets = plan_search_facets(question)
    primary = FakeBackend(
        {
            question: [
                hit(
                    "digest/anchors/20.md",
                    "# Evidence 20\n\n"
                    + "\n".join(
                        f"General background section {index} describes fetal thoracic ultrasound and routine examination."
                        for index in range(45)
                    )
                    + "\n\nThe native passage also notes the mass should be evaluated on ultrasound."
                )
            ]
        }
    )
    supplemental = FakeBackend(
        {
            search_facets[1]: [
                hit(
                    "digest/anchors/21.md",
                    "# Evidence 21\n\n"
                    "CPAM and pulmonary sequestration may form hybrid lesions with overlapping imaging features."
                )
            ],
            search_facets[3]: [
                hit(
                    "digest/anchors/22.md",
                    "# Evidence 22\n\n"
                    "Pulmonary sequestration and CPAM are discussed in this anchor.\n\n"
                    + "Background follow-up details describe the cohort and ultrasound review.\n\n" * 25
                    + "CVR is used for serial risk stratification; values above 1.6 are associated with increased hydrops risk."
                )
            ],
        }
    )

    result = ReMePlusPipeline(
        primary,
        supplemental_backend=supplemental,
        source_manifest={20: "native-guideline", 21: "hybrid-guideline", 22: "risk-guideline"},
        config=ReMePlusPipelineConfig(
            search_limit=4,
            max_candidates=16,
            context_budget=512,
            native_fragment_tokens=48,
            supplemental_fragment_tokens=48,
            native_budget_fraction=0.5,
        ),
    ).run(question)

    assert primary.queries == [question]
    assert supplemental.queries == list(search_facets[1:])
    assert any("hybrid lesions" in item.text for item in result.ordered_fragments)
    assert any("CVR" in item.text for item in result.ordered_fragments)
    assert result.budget["native_fragmentation_count"] > 1
    assert result.budget["native_retention_ratio"] < 1.0
    assert result.budget["within_budget"] is True
    assert "首要鉴别征象" in result.answer_contract
    assert "混合/重叠例外" in result.answer_contract
    assert "不能单独决定干预" in result.answer_contract


def test_differential_query_drops_off_topic_supplemental_doppler_candidates() -> None:
    question = "For a fetal echogenic chest mass, how can CPAM type III be differentiated from pulmonary sequestration?"
    search_facets = plan_search_facets(question)
    relevant = hit(
        "digest/anchors/31.md",
        "# Evidence 31\n\nCPAM and bronchopulmonary sequestration are distinguished by systemic arterial supply.",
    )
    irrelevant = hit(
        "digest/anchors/32.md",
        "# Evidence 32\n\nTwin pregnancy Doppler surveillance uses umbilical artery end-diastolic flow.",
    )
    supplemental = FakeBackend({search_facets[1]: [irrelevant, relevant]})

    result = ReMePlusPipeline(
        FakeBackend({question: []}),
        supplemental_backend=supplemental,
        source_manifest={31: "lung-guideline", 32: "twin-guideline"},
        config=ReMePlusPipelineConfig(search_limit=4, context_budget=512),
    ).run(question)

    assert any(item.source_id == "lung-guideline" for item in result.ordered_fragments)
    assert all(item.source_id != "twin-guideline" for item in result.ordered_fragments)


def test_topic_gate_inherits_nearby_anchor_context_without_remote_subject_leakage() -> None:
    parent = (
        "# Evidence 99\n\n"
        "## CPAM and sequestration\n"
        "CPAM and pulmonary sequestration are distinguished by systemic arterial supply.\n\n"
        + "Twin pregnancy Doppler surveillance uses umbilical artery end-diastolic flow.\n" * 40
        + "\nCVR above 1.6 is associated with hydrops risk."
    )
    chunks = _split_reme_read_text(parent, max_tokens=48)
    assert len(chunks) > 2
    remote = next(chunk for chunk in chunks if "Twin pregnancy Doppler" in chunk)
    local_context = _topic_context_for_chunk(parent, remote)
    assert "Twin pregnancy Doppler" in local_context
    assert "CPAM and pulmonary sequestration" not in local_context
    assert "CVR above 1.6" not in local_context


def test_topic_gate_keeps_threshold_sentence_with_its_local_lesion_context() -> None:
    parent = (
        "# Evidence 100\n\n"
        "CPAM and pulmonary sequestration are distinguished by systemic arterial supply.\n\n"
        "CVR above 1.6 is associated with hydrops risk."
    )
    chunks = _split_reme_read_text(parent, max_tokens=48)
    threshold = next(chunk for chunk in chunks if "CVR above 1.6" in chunk)
    local_context = _topic_context_for_chunk(parent, threshold)
    assert "CVR above 1.6" in local_context
    assert "CPAM" in local_context or "pulmonary sequestration" in local_context


def test_numeric_nt_probe_focuses_long_pdf_anchor_on_validated_crl_excerpt() -> None:
    query = "nuchal translucency standardized measurement CRL validated range 45 84 mm midsagittal neutral position repeat scan"
    body = (
        "# Evidence 401\n\n"
        + ("Unrelated surrounding guideline text. " * 180)
        + "Within this 3-week time interval, the fetus almost doubles in size (CRL, 45–84 mm). "
        + ("Additional surrounding text. " * 80)
    )
    expanded, _ = _fragment_supplemental_hits(
        [{"path": "digest/evidence-store/guideline/401.md", "text": body, "metadata": {"source_id": "guideline", "anchor_id": 401}}],
        max_tokens=1200,
        query=query,
    )
    assert len(expanded) == 1
    assert expanded[0]["metadata"]["focused_excerpt"] is True
    assert "45–84 mm" in expanded[0]["text"]
    assert len(expanded[0]["text"]) < len(body)


def test_rhythm_probe_focuses_long_pdf_anchor_on_rate_thresholds() -> None:
    query = "fetal rhythm persistent bradycardia 110 bpm persistent tachycardia 180 bpm irregular rhythm further assessment fetal echocardiography"
    body = (
        "# Evidence 537\n\n"
        + ("General cardiac screening text. " * 180)
        + "Persistent bradycardia (≤110 bpm) and persistent tachycardia (≥180 bpm) require further assessment. "
        + ("Additional cardiac text. " * 80)
    )
    expanded, _ = _fragment_supplemental_hits(
        [{"path": "digest/evidence-store/cardiac/537.md", "text": body, "metadata": {"source_id": "cardiac", "anchor_id": 537}}],
        max_tokens=1200,
        query=query,
    )
    assert len(expanded) == 1
    assert expanded[0]["metadata"]["focus_kind"] == "fetal_rhythm"
    assert "180 bpm" in expanded[0]["text"]
    assert "110 bpm" in expanded[0]["text"]


def test_native_representative_prefers_query_relevant_fragment_within_anchor() -> None:
    question = "What is the CVR threshold and hydrops risk for a fetal lung mass?"
    primary = FakeBackend(
        {
            question: [
                hit(
                    "digest/anchors/40.md",
                    "# Evidence 40\n\n"
                    "General background and publication metadata.",
                ),
                hit(
                    "digest/anchors/40.md",
                    "# Evidence 40\n\n"
                    "CVR above 1.6 is associated with increased hydrops risk and requires serial follow-up.",
                ),
            ]
        }
    )
    result = ReMePlusPipeline(
        primary,
        source_manifest={40: "lung-guideline"},
        config=ReMePlusPipelineConfig(
            search_limit=4,
            context_budget=40,
            native_fragmentation=False,
            native_budget_fraction=0.5,
        ),
    ).run(question)

    assert len(result.ordered_fragments) == 1
    assert "CVR above 1.6" in result.ordered_fragments[0].text


def test_supplemental_dedup_merges_all_queries_that_retrieved_the_same_hit() -> None:
    question = "For a fetal echogenic chest mass, how can CPAM type III be differentiated from pulmonary sequestration?"
    search_facets = plan_search_facets(question)
    shared = hit(
        "digest/anchors/30.md",
        "# Evidence 30\n\nA shared CPAM and pulmonary sequestration passage describes systemic supply and CVR hydrops risk.",
    )
    result = ReMePlusPipeline(
        FakeBackend({question: []}),
        supplemental_backend=FakeBackend({search_facets[1]: [shared], search_facets[2]: [shared]}),
        source_manifest={30: "shared-guideline"},
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=512),
    ).run(question)

    tagged = [item for item in result.ordered_fragments if item.metadata.get("retrieval_queries")]
    assert tagged
    assert set(tagged[0].metadata["retrieval_queries"]) == {search_facets[1], search_facets[2]}


def test_pipeline_degrades_without_failing_when_facet_search_errors() -> None:
    class BrokenBackend(FakeBackend):
        def search(self, *, query: str, limit: int, **kwargs):
            self.queries.append(query)
            if query != "What is the single question, and how is the missing clause handled?":
                raise TimeoutError("facet timeout")
            return ReMeSearchResponse(
                query=query,
                hits=(hit("digest/anchors/3.md", "# Evidence 3\n\nOnly the first clause."),),
                metadata={},
            )

    result = ReMePlusPipeline(
        BrokenBackend({}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256),
        source_manifest={3: "guideline-c"},
    ).run("What is the single question, and how is the missing clause handled?")

    assert result.status == "degraded"
    assert result.search_failures
    assert result.context.ordered_fragments
    assert result.uncovered_facets
    assert "证据不足" in result.answer_contract
    assert all(
        f"当前证据不足（未覆盖分面）：{facet}" in result.answer_contract
        for facet in result.uncovered_facets
    )


def test_pipeline_marks_empty_native_reme_search_as_degraded() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"empty": []}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
    ).run("empty")

    assert result.status == "degraded"
    assert result.budget["native_empty"] is True
    assert any(item.get("stage") == "native_empty" for item in result.trace)
    assert "检索未完整成功" in result.answer_contract


def test_pipeline_reindexes_once_and_recovers_a_transient_empty_native_search() -> None:
    class WatcherBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__({"q": []})
            self.reindex_calls = 0

        def reindex(self):
            self.reindex_calls += 1
            self.rows["q"] = [hit("digest/wiki/ready.md", "The watcher is now indexed.")]
            return {"success": True}

    backend = WatcherBackend()
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
    ).run("q")

    assert result.status == "complete"
    assert result.ordered_fragments[0].text == "The watcher is now indexed."
    assert backend.reindex_calls == 1
    assert backend.queries == ["q", "q"]
    assert [item["stage"] for item in result.trace if item["stage"].startswith("reme_")] == [
        "reme_search",
        "reme_reindex",
        "reme_reindex_complete",
        "reme_search_retry",
    ]
    assert not any(item.get("stage") == "native_empty" for item in result.trace)


def test_pipeline_async_reindexes_once_and_recovers_empty_native_search() -> None:
    class AsyncWatcherBackend:
        def __init__(self) -> None:
            self.reindex_calls = 0
            self.queries: list[str] = []

        async def search(self, *, query: str, limit: int, **kwargs):
            self.queries.append(query)
            rows = []
            if self.reindex_calls:
                rows = [hit("digest/wiki/async-ready.md", "The async watcher is now indexed.")]
            return ReMeSearchResponse(query=query, hits=tuple(rows[:limit]))

        async def reindex(self):
            self.reindex_calls += 1
            return {"success": True}

    async def execute():
        backend = AsyncWatcherBackend()
        result = await ReMePlusPipeline(
            backend,
            config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        ).run_async("q")
        return backend, result

    backend, result = asyncio.run(execute())

    assert result.status == "complete"
    assert backend.reindex_calls == 1
    assert backend.queries == ["q", "q"]
    assert any(item.get("stage") == "reme_search_retry" and item.get("hits") == 1 for item in result.trace)


def test_pipeline_reads_bounded_part_repairs_as_supplemental_evidence() -> None:
    class PartBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__(
                {
                    "q": [
                        hit(
                            "digest/anchors/30.md",
                            "# Evidence 30\n\n[Part 1/2]\nThe first half of a long passage.",
                        )
                    ]
                }
            )
            self.read_paths: list[str] = []

        def read(self, *, path: str, **kwargs):
            self.read_paths.append(path)
            return {
                "success": True,
                "answer": "# Evidence 30\n\nThe complete passage contains the decisive measurement condition.",
            }

    backend = PartBackend()
    result = ReMePlusPipeline(
        backend,
        source_manifest={30: "guideline-read"},
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=1024, facet_search=False),
    ).run("q")

    assert backend.read_paths == ["digest/anchors/30.md"]
    assert any("decisive measurement condition" in item.text for item in result.ordered_fragments)
    assert result.budget["read_repair_count"] == 1
    assert any(item.get("stage") == "reme_read_repair" and item.get("accepted") is True for item in result.trace)


def test_pipeline_deduplicates_real_reme_read_when_read_returns_same_full_chunk() -> None:
    class FullChunkBackend(FakeBackend):
        def __init__(self) -> None:
            text = "# Evidence 32\n\n[Part 1/2]\nThe complete passage is already present."
            super().__init__(
                {
                    "q": [
                        {
                            "path": "digest/anchors/32.md",
                            "text": text,
                            "start_line": 1,
                            "end_line": 3,
                        }
                    ]
                }
            )

        def read(self, *, path: str, **kwargs):
            return {"success": True, "answer": "# Evidence 32\n\n[Part 1/2]\nThe complete passage is already present."}

    result = ReMePlusPipeline(
        FullChunkBackend(),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=1024, facet_search=False),
    ).run("q")

    assert result.budget["read_repair_count"] == 1
    assert len(result.ordered_fragments) == 1
    assert result.budget["native_preserved"] is True


def test_pipeline_graph_repairs_uncovered_facet_from_linked_markdown() -> None:
    class GraphBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__(
                {
                    "What is the overview, and what action should be taken?": [
                        hit("digest/wiki/index.md", "# Overview\n\nThe overview describes the screening context.")
                    ]
                }
            )
            self.traverse_calls: list[dict] = []
            self.read_paths: list[str] = []

        def traverse(self, *, path, depth, direction, **kwargs):
            self.traverse_calls.append({"path": path, "depth": depth, "direction": direction})
            return {
                "success": True,
                "answer": {
                    "seeds": ["digest/wiki/index.md"],
                    "nodes": [
                        {"id": "digest/wiki/action.md", "path": "digest/wiki/action.md", "depth": 1},
                        {"id": "digest/wiki/index.md", "path": "digest/wiki/index.md", "depth": 0},
                    ],
                    "edges": [],
                },
            }

        def read(self, *, path: str, **kwargs):
            self.read_paths.append(path)
            return {
                "success": True,
                "answer": "# Action\n\nThe action should be documented in the linked note.",
            }

    backend = GraphBackend()
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(
            search_limit=2,
            context_budget=1024,
            facet_search=False,
            max_graph_seeds=1,
            max_graph_paths=1,
        ),
    ).run("What is the overview, and what action should be taken?")

    assert backend.traverse_calls == [
        {"path": ["digest/wiki/index.md"], "depth": 1, "direction": "both"}
    ]
    assert backend.read_paths == ["digest/wiki/action.md"]
    assert any("action should be documented" in item.text for item in result.ordered_fragments)
    assert any(item.get("stage") == "reme_graph_expand" for item in result.trace)
    assert any(item.get("stage") == "reme_graph_read" and item.get("accepted") is True for item in result.trace)
    assert result.budget["native_preserved"] is True
    assert not result.uncovered_facets


def test_graph_repair_splits_long_evidence_without_losing_anchor_identity() -> None:
    class LongGraphBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__(
                {
                    "What is the overview, and what action should be taken?": [
                        hit("digest/wiki/index.md", "# Index\n\nOverview links to the action note.")
                    ]
                }
            )

        def traverse(self, *, path, depth, direction, **kwargs):
            return {
                "success": True,
                "answer": {
                    "seeds": ["digest/wiki/index.md"],
                    "nodes": [{"path": "digest/anchors/44.md", "id": "digest/anchors/44.md", "depth": 1}],
                    "edges": [],
                },
            }

        def read(self, *, path: str, **kwargs):
            paragraphs = "\n\n".join(f"Clause {index} directly supports the action." for index in range(12))
            return {"success": True, "answer": f"# Evidence 44\n\n{paragraphs}"}

    result = ReMePlusPipeline(
        LongGraphBackend(),
        source_manifest={44: "guideline-linked"},
        config=ReMePlusPipelineConfig(
            search_limit=1,
            context_budget=4096,
            facet_search=False,
            max_graph_paths=1,
            graph_fragment_tokens=40,
        ),
    ).run("What is the overview, and what action should be taken?")

    graph_trace = next(item for item in result.trace if item.get("stage") == "reme_graph_read")
    assert graph_trace["fragment_count"] > 1
    assert result.budget["graph_fragment_count"] == graph_trace["fragment_count"]
    assert all(item.text for item in result.ordered_fragments)
    assert result.budget["native_preserved"] is True


def test_supplemental_long_hit_is_fragmented_without_splitting_native_context() -> None:
    question = "What is the minimum examination, and how is it applied?"
    primary = FakeBackend(
        {
            question: [
                hit("digest/anchors/50.md", "# Evidence 50\n\nMinimum examination includes the head.")
            ]
        }
    )
    supplemental_text = "# Evidence 51\n\n" + "\n\n".join(
        f"Application clause {index} describes the local application action." for index in range(8)
    )
    supplemental = FakeBackend(
        {
            "how is it applied": [
                hit("digest/anchors/51.md", supplemental_text)
            ]
        }
    )
    result = ReMePlusPipeline(
        primary,
        supplemental_backend=supplemental,
        source_manifest={50: "guideline-a", 51: "guideline-b"},
        config=ReMePlusPipelineConfig(
            search_limit=2,
            context_budget=512,
            supplemental_fragment_tokens=35,
        ),
    ).run(question)

    assert result.budget["native_count"] == 1
    assert result.budget["native_preserved"] is True
    assert result.budget["supplemental_fragment_count"] > 1
    assert any(item.get("stage") == "supplemental_fragmentation" for item in result.trace)
    assert any(item.source_id == "guideline-b" for item in result.ordered_fragments)


def test_pipeline_async_reads_part_repairs() -> None:
    class AsyncPartBackend:
        def __init__(self) -> None:
            self.read_paths: list[str] = []

        async def search(self, *, query: str, limit: int, **kwargs):
            return ReMeSearchResponse(
                query=query,
                hits=(hit("digest/anchors/31.md", "# Evidence 31\n\n[Part 1/2]\nFirst part."),),
            )

        async def read(self, *, path: str, **kwargs):
            self.read_paths.append(path)
            return {"success": True, "answer": "# Evidence 31\n\nComplete async passage."}

    async def execute():
        backend = AsyncPartBackend()
        result = await ReMePlusPipeline(
            backend,
            source_manifest={31: "guideline-async-read"},
            config=ReMePlusPipelineConfig(search_limit=2, context_budget=1024, facet_search=False),
        ).run_async("q")
        return backend, result

    backend, result = asyncio.run(execute())
    assert backend.read_paths == ["digest/anchors/31.md"]
    assert any(item.text == "Complete async passage." for item in result.ordered_fragments)


def test_pipeline_records_failed_reindex_and_keeps_empty_result_degraded() -> None:
    class FailedReindexBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__({"q": []})
            self.reindex_calls = 0

        def reindex(self):
            self.reindex_calls += 1
            return {"success": False, "answer": "index is locked"}

    backend = FailedReindexBackend()
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
    ).run("q")

    assert result.status == "degraded"
    assert backend.reindex_calls == 1
    assert backend.queries == ["q"]
    assert any(item.get("stage") == "reme_reindex_failed" for item in result.trace)
    assert any(item.get("stage") == "native_empty" for item in result.trace)


def test_pipeline_records_retry_failure_separately_from_reindex_failure() -> None:
    class RetryFailureBackend(FakeBackend):
        def __init__(self) -> None:
            super().__init__({"q": []})
            self.reindex_calls = 0
            self.search_calls = 0

        def search(self, *, query: str, limit: int, **kwargs):
            self.search_calls += 1
            if self.search_calls == 2:
                raise TimeoutError("retry timed out")
            return super().search(query=query, limit=limit, **kwargs)

        def reindex(self):
            self.reindex_calls += 1
            return {"success": True}

    backend = RetryFailureBackend()
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
    ).run("q")

    assert result.status == "degraded"
    assert backend.reindex_calls == 1
    assert any(item.get("stage") == "reme_reindex_complete" for item in result.trace)
    assert any(item.get("stage") == "reme_search_retry_failed" for item in result.trace)


def test_pipeline_exposes_missing_named_source_as_uncovered_facet() -> None:
    question = "How do ISUOG and Chinese guidelines differ in their minimum requirements?"
    result = ReMePlusPipeline(
        FakeBackend(
            {
                question: [
                    hit(
                        "digest/anchors/20.md",
                        "# Evidence 20\n\nISUOG minimum requirements include a visible stomach.",
                    )
                ]
            }
        ),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "ISUOG-11-14w-2023"},
    ).run(question)

    assert result.uncovered_facets
    assert any("Chinese" in facet for facet in result.uncovered_facets)
    assert "证据不足" in result.answer_contract
    assert all(
        f"当前证据不足（未覆盖分面）：{facet}" in result.answer_contract
        for facet in result.uncovered_facets
    )
    coverage_trace = next(item for item in result.trace if item.get("stage") == "facet_coverage")
    assert coverage_trace["uncovered_facets"] == list(result.uncovered_facets)


def test_answer_gate_allows_facet_specific_abstention_when_no_candidate_exists() -> None:
    question = "How do ISUOG and Chinese guidelines differ in their minimum requirements?"
    result = ReMePlusPipeline(
        FakeBackend(
            {
                question: [
                    hit(
                        "digest/anchors/20.md",
                        "# Evidence 20\n\nISUOG minimum requirements include a visible stomach.",
                    )
                ]
            }
        ),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "ISUOG-11-14w-2023"},
    ).run(question)

    answer = "\n".join(
        f"证据缺口（未覆盖分面）：{facet}"
        for facet in result.uncovered_facets
    )
    audit = result.audit_answer(answer)
    assert audit["status"] == "uncovered_facets_acknowledged"
    assert audit["unacknowledged_missing_facets"] == []
    finalized = result.finalize_answer(answer, strict=True)
    assert finalized["accepted"] is True


def test_answer_gate_rejects_generic_abstention_without_naming_missing_facet() -> None:
    question = "How do ISUOG and Chinese guidelines differ in their minimum requirements?"
    result = ReMePlusPipeline(
        FakeBackend(
            {
                question: [
                    hit("digest/anchors/20.md", "# Evidence 20\n\nISUOG minimum requirements include a visible stomach.")
                ]
            }
        ),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "ISUOG-11-14w-2023"},
    ).run(question)

    audit = result.audit_answer(
        "Evidence is insufficient for ISUOG and Chinese guidelines' minimum requirements."
    )
    assert audit["status"] == "no_citations"
    assert audit["unacknowledged_missing_facets"]


def test_extractive_fallback_passes_local_citation_audit() -> None:
    question = "What does minimum examination include?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nMinimum examination includes the fetal head.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "guideline-a"},
    ).run(question)

    answer = result.extractive_answer()
    assert "[E1]" in answer
    assert "fetal head" in answer
    finalized = result.finalize_answer(answer, strict=True)
    assert finalized["accepted"] is True
    assert finalized["local_audit_accepted"] is True
    assert finalized["publication_ready"] is False
    assert finalized["pace_verification"] == "not_performed"


def test_extractive_fallback_keeps_a_larger_bounded_sentence_budget() -> None:
    question = "What does minimum examination include?"
    evidence = "# Evidence 20\n\n" + " ".join(
        f"Minimum examination clause {index} is documented." for index in range(1, 25)
    )
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", evidence)]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=1024, facet_search=False),
        source_manifest={20: "guideline-a"},
    ).run(question)

    answer = result.extractive_answer()
    cited_lines = [line for line in answer.splitlines() if line.startswith("- [E")]
    assert 10 < len(cited_lines) <= 24
    assert result.finalize_answer(answer, strict=True)["accepted"] is True


def test_extractive_fallback_names_an_uncovered_facet() -> None:
    question = "How do ISUOG and Chinese guidelines differ in their minimum requirements?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nISUOG minimum requirements include a visible stomach.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "ISUOG-11-14w-2023"},
    ).run(question)

    answer = result.extractive_answer()
    assert "Chinese" in answer
    assert "当前证据不足" in answer
    assert result.finalize_answer(answer, strict=True)["accepted"] is True


def test_finalize_with_fallback_recovers_empty_or_invalid_model_output() -> None:
    question = "What does minimum examination include?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nMinimum examination includes the fetal head.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "guideline-a"},
    ).run(question)

    finalized = result.finalize_with_fallback("model output without a citation")
    assert finalized["accepted"] is True
    assert finalized["fallback_used"] is True
    assert "[E1]" in finalized["answer"]

    direct = result.finalize_with_fallback("A valid answer [E1]")
    assert direct["fallback_used"] is False
    module_result = finalize_with_fallback("model output without a citation", result)
    assert module_result["fallback_used"] is True
    assert result.finalize_with_fallback("uncited", strict=False)["fallback_used"] is True
    truncated = result.finalize_with_fallback("Partial answer [E1]", finish_reason="max_output_tokens")
    assert truncated["fallback_used"] is True
    diagnostic = result.finalize_with_fallback("Partial answer [E1]", finish_reason="incomplete", strict=False, fallback_on_rejection=False)
    assert diagnostic["accepted"] is False


def test_finalize_with_fallback_replaces_numeric_claim_not_present_in_evidence() -> None:
    question = "What threshold is documented?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nThe threshold is 45 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "guideline-a"},
    ).run(question)
    finalized = result.finalize_with_fallback("The threshold is 99.7% [E1].")
    assert finalized["accepted"] is True
    assert finalized["fallback_used"] is True
    assert "99.7%" not in finalized["answer"]
    assert "45 mm" in finalized["answer"]


def test_fallback_returns_citations_from_its_own_context() -> None:
    from dataclasses import replace
    from reme_pace_adapter.facets import rerank_reme_context

    question = "What does minimum examination include?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nMinimum examination includes the fetal head.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "native-guideline"},
    ).run(question)
    other = RemePlusFragment(id="other", source_id="other-source", text="Minimum examination includes the fetal abdomen.")
    changed = replace(result, context=rerank_reme_context(question, [other]))

    finalized = changed.finalize_with_fallback("")

    assert finalized["fallback_context_used"] is True
    assert finalized["cited_evidence"][0]["label"] == "E1"
    assert finalized["cited_evidence"][0]["source_id"] == "native-guideline"
    assert "fetal head" in finalized["cited_evidence"][0]["text"]
    assert changed.ordered_fragments[0].source_id == "other-source"


def test_answer_context_fingerprint_binds_facet_citation_routing() -> None:
    from dataclasses import replace

    question = "What does minimum examination include?"
    result = ReMePlusPipeline(
        FakeBackend({question: [hit("digest/anchors/20.md", "# Evidence 20\n\nMinimum examination includes the fetal head.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256, facet_search=False),
        source_manifest={20: "native-guideline"},
    ).run(question)
    context = result.context
    original = result.finalize_answer("Minimum examination includes the fetal head [E1].")
    changed_context = replace(context, facet_candidates={facet: () for facet in context.facets})
    changed = result.finalize_answer(
        "Minimum examination includes the fetal head [E1].", audit_context=changed_context
    )
    assert original["answer_context_fingerprint"] != changed["answer_context_fingerprint"]
    assert original["accepted"] != changed["accepted"]


def test_finalize_with_fallback_remains_fail_closed_on_degraded_retrieval() -> None:
    class BrokenBackend(FakeBackend):
        def search(self, *, query: str, limit: int, **kwargs):
            raise TimeoutError("search unavailable")

    result = ReMePlusPipeline(
        BrokenBackend({}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256),
    ).run("What does minimum examination include?")
    assert result.status == "degraded"
    with pytest.raises(AnswerGateError):
        result.finalize_with_fallback("")


def test_answer_gate_accepts_cited_supported_facet_and_named_gap_for_uncovered_facet() -> None:
    question = "What does minimum examination include, and what action is required after abnormal findings?"
    result = ReMePlusPipeline(
        FakeBackend(
            {
                question: [
                    hit("digest/wiki/minimum.md", "Minimum examination includes the fetal head.")
                ]
            }
        ),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=512, facet_search=False),
    ).run(question)
    gap_lines = "\n".join(
        f"当前证据不足（未覆盖分面）：{facet}"
        for facet in result.uncovered_facets
    )
    answer = "Minimum examination includes the fetal head [E1].\n" + gap_lines

    audit = result.audit_answer(answer)
    assert audit["status"] == "citation_routing_complete_with_uncovered"
    assert audit["covered_facet_citation_gaps"] == []
    assert audit["unacknowledged_missing_facets"] == []
    assert result.finalize_answer(answer, strict=True)["accepted"] is True


def test_pipeline_deduplicates_same_reme_hit_and_exposes_fingerprint() -> None:
    rows = [hit("digest/anchors/4.md", "# Evidence 4\n\nSame text.")]
    backend = FakeBackend({"same": rows})
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=4, context_budget=256),
        source_manifest={4: "guideline-d"},
    ).run("same")

    assert len(result.context.ordered_fragments) == 1
    assert result.fingerprint
    encoded = json.dumps(result.as_dict(), ensure_ascii=False)
    assert "RAG_API_KEY" not in encoded


def test_pipeline_accepts_normal_reme_markdown_without_pace_evidence_headers() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=256),
        source_manifest={},
    ).run("memory")

    assert len(result.ordered_fragments) == 1
    assert result.ordered_fragments[0].source_id == "digest/wiki/project.md"
    assert result.ordered_fragments[0].source_anchor is True


def test_pipeline_supports_async_reme_sdk_adapters() -> None:
    class AsyncBackend:
        async def search(self, *, query: str, limit: int, **kwargs):
            return ReMeSearchResponse(
                query=query,
                hits=(hit("digest/wiki/async.md", "Async memory."),),
                metadata={},
            )

    async def execute():
        return await ReMePlusPipeline(
            AsyncBackend(),
            config=ReMePlusPipelineConfig(search_limit=2, context_budget=256),
            source_manifest={},
        ).run_async("async")

    result = asyncio.run(execute())
    assert result.status == "complete"
    assert result.ordered_fragments[0].text == "Async memory."


def test_reme_sdk_backend_maps_run_job_response() -> None:
    class App:
        async def run_job(self, name: str, **kwargs):
            assert name == "search"
            assert kwargs == {"query": "q", "limit": 2}
            return ReMeSearchResponse(query="q", hits=(hit("digest/q.md", "memory"),))

    async def execute():
        return await ReMeSdkBackend(App()).search(query="q", limit=2)

    response = asyncio.run(execute())
    assert response.hits[0]["path"] == "digest/q.md"


def test_reme_sdk_backend_normalizes_traverse_response() -> None:
    class App:
        async def run_job(self, name: str, **kwargs):
            assert name == "traverse"
            assert kwargs == {
                "path": "digest/index.md",
                "depth": 1,
                "direction": "both",
            }
            return type(
                "Response",
                (),
                {
                    "success": True,
                    "answer": {
                        "seeds": ["digest/index.md"],
                        "nodes": [{"path": "digest/linked.md", "depth": 1}],
                        "edges": [],
                    },
                    "metadata": {},
                },
            )()

    async def execute():
        return await ReMeSdkBackend(App()).traverse(path=["digest/index.md"], depth=1, direction="both")

    response = asyncio.run(execute())
    assert response.seeds == ("digest/index.md",)
    assert response.nodes[0]["path"] == "digest/linked.md"


def test_evidence_store_backend_returns_reme_compatible_anchored_hits(tmp_path) -> None:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Doc-A",
        "SOURCE_ID: Doc-A\n## Page 1\n\nFetal head examination is required.\n",
        family_id="Doc-A",
    )
    backend = EvidenceStoreBackend(store)

    result = backend.search(query="fetal head examination", limit=2)

    assert result.hits
    assert result.hits[0]["path"].startswith("digest/evidence-store/")
    assert result.hits[0]["text"].startswith("# Evidence ")
    assert result.hits[0]["metadata"]["source_id"] == "Doc-A"
    store.close()


def test_pipeline_routes_facet_queries_to_supplemental_backend() -> None:
    primary = FakeBackend(
        {
            "What is the minimum examination, and how is it applied?": [
                hit("digest/anchors/10.md", "# Evidence 10\n\nMinimum examination includes the head.")
            ]
        }
    )
    supplemental = FakeBackend(
        {
            "how is it applied": [
                hit("digest/anchors/11.md", "# Evidence 11\n\nApply it using the local protocol.")
            ]
        }
    )
    result = ReMePlusPipeline(
        primary,
        supplemental_backend=supplemental,
        config=ReMePlusPipelineConfig(search_limit=2, context_budget=512),
        source_manifest={10: "guideline-a", 11: "guideline-b"},
    ).run("What is the minimum examination, and how is it applied?")

    assert primary.queries == ["What is the minimum examination, and how is it applied?"]
    assert supplemental.queries == [
        "What is the minimum examination",
        "how is it applied",
        "What is the minimum examination, and how is it applied? diagnostic criteria measurements findings views",
    ]
    assert result.added_fragment_ids == ("11:1",)
    assert any(item.get("backend") == "supplemental" for item in result.trace)


def test_pipeline_keeps_native_context_atomic_when_local_accounting_is_too_small() -> None:
    backend = FakeBackend(
        {"q": [hit("digest/anchors/12.md", "# Evidence 12\n\nA long native passage.")]}
    )
    result = ReMePlusPipeline(
        backend,
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=1, native_fragmentation=False),
        source_manifest={12: "guideline-z"},
    ).run("q")

    assert [item.id for item in result.ordered_fragments] == ["12:1"]
    assert result.budget["native_preserved"] is True
    assert result.budget["within_budget"] is False


def test_pipeline_rejects_conflicting_anchor_source_manifests() -> None:
    primary = FakeBackend({})
    primary.source_manifest = {1: "source-a"}
    supplemental = FakeBackend({})
    supplemental.source_manifest = {1: "source-b"}

    try:
        ReMePlusPipeline(primary, supplemental_backend=supplemental)
    except ValueError as exc:
        assert "conflicting source manifest" in str(exc)
    else:
        raise AssertionError("conflicting source manifests must be rejected")


def test_answer_audit_rejects_missing_or_out_of_range_citations() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")

    assert audit_reme_plus_answer("An answer without citations.", result)["status"] == "no_citations"
    assert result.audit_answer("An answer without citations.")["status"] == "no_citations"
    audited = audit_reme_plus_answer("An answer [E99].", result)
    assert audited["status"] == "out_of_range"
    assert audited["invalid_indices"] == [99]


def test_answer_audit_accepts_localized_citation_wrappers_without_changing_indices() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    for citation in ("[证据E1]", "[来源E1]", "【E1】"):
        audited = result.audit_answer(f"The project uses a weekly release. {citation}")
        assert audited["cited_indices"] == [1]
        assert audited["status"] != "no_citations"


def test_answer_audit_does_not_accept_mismatched_citation_brackets() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    for citation in ("[E1】", "【E1]", "[证据E1】"):
        assert result.audit_answer(f"The project uses a weekly release. {citation}")["cited_indices"] == []


def test_answer_audit_parses_grouped_evidence_labels_and_rejects_invalid_members() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The threshold is 15 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    for citation in ("[E1, E1]", "[证据E1，E1]", "【E1、E1】"):
        report = result.audit_answer(f"The threshold is 15 mm {citation}.")
        assert report["cited_indices"] == [1]
        assert report["numeric_support_gaps"] == []
    report = result.audit_answer("The threshold is 15 mm [E1, E99].")
    assert report["status"] == "out_of_range"
    assert report["invalid_indices"] == [99]
    abbreviated = result.audit_answer("The threshold is 15 mm [E1, 99].")
    assert abbreviated["status"] == "out_of_range"
    assert abbreviated["invalid_indices"] == [99]
    assert result.audit_answer("The threshold is 15 mm [E1, 1].")["cited_indices"] == [1]
    for ambiguous in ("[1, 2]", "[E1, E2】", "[E1-E2]"):
        assert result.audit_answer(ambiguous)["cited_indices"] == []


def test_answer_audit_rejects_numeric_literal_absent_from_cited_evidence() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The threshold is 45 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    audited = result.audit_answer("The threshold is 99.7% [E1].")
    assert audited["status"] == "numeric_support_gap"
    assert audited["numeric_support_gaps"] == ["99.7%"]
    supported = result.audit_answer("The threshold is 45 mm [E1].")
    assert supported["numeric_support_gaps"] == []


def test_numeric_guard_rejects_values_embedded_in_a_different_number() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The threshold is 15 mm. Another value is 1.5 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    # Neither integer 5 mm nor 0.5 mm is the value stated in the source.
    for answer in ("The threshold is 5 mm [E1].", "The threshold is 0.5 mm [E1]."):
        assert result.audit_answer(answer)["status"] == "numeric_support_gap"
    assert result.audit_answer("The threshold is 15 mm [E1].")["numeric_support_gaps"] == []
    assert result.audit_answer("The threshold is 1.5 mm [E1].")["numeric_support_gaps"] == []


def test_numeric_guard_does_not_invent_suffixes_from_attached_reference_numbers() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "Evidence indicates a finding in placenta90.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    report = result.audit_answer("Evidence indicates a finding in placenta90 [E1].")
    assert report["numeric_support_gaps"] == []


def test_numeric_support_guard_ignores_list_markers_and_evidence_labels() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The threshold is 45 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")
    audited = result.audit_answer("1. The threshold is 45 mm [E1].")
    assert audited["numeric_support_gaps"] == []


def test_finalize_answer_marks_non_strict_gaps_and_rejects_strict_publish() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")

    finalized = result.finalize_answer("An answer without citations.")
    assert finalized["accepted"] is False
    assert finalized["rejection_reasons"] == ["no_citations"]
    try:
        result.finalize_answer("An answer without citations.", strict=True)
    except AnswerGateError as exc:
        assert "no_citations" in str(exc)
    else:
        raise AssertionError("strict answer finalization must reject missing citations")


def test_generation_messages_are_canonical_and_exclude_gold_fields() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"memory": [hit("digest/wiki/project.md", "The project uses a weekly release.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("memory")

    system, user = result.generation_messages()
    assert "保留原文的模态和边界措辞" in system
    assert "transventricular" not in system
    assert "[E1] (来源:digest/wiki/project.md)" in user
    assert "答案合同" in user
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user
    assert len(result.generation_messages_sha256()) == 64


def test_default_generation_messages_use_v28_narrow_routing_for_plane_question() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"transventricular": [hit("digest/wiki/plane.md", "The transventricular plane shows the lateral ventricles.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("Which structures should be assessed in the transventricular plane?")
    system, user = result.generation_messages()
    assert "transventricular" in system.lower() or "transventricular" in user.lower()
    assert "不要把 transthalamic" in user
    assert "gold_answer" not in system + user


def test_default_generation_messages_bind_numeric_crl_lower_boundary() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"numeric": [hit("digest/wiki/numeric.md", "The validated CRL range is 45–84 mm.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?")
    _, user = result.generation_messages()
    assert "42 mm 低于下限" in user
    assert "不能写成处于适用范围" in user


def test_default_generation_messages_bind_fgr_urgent_referral_boundary() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"How is fetal growth restriction evaluated and reported at the mid-trimester scan?": [hit("digest/wiki/fgr.md", "Abnormal umbilical artery Doppler should prompt urgent referral.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("How is fetal growth restriction evaluated and reported at the mid-trimester scan?")
    _, user = result.generation_messages()
    assert "必须明确 urgent/emergency referral" in user


def test_specialized_retrieval_probes_are_gold_blind_and_do_not_add_answer_facets() -> None:
    from reme_pace_adapter.facets import decompose_question, plan_search_facets

    cases = (
        (
            "What is the role of color Doppler in early fetal cardiac assessment at 11+0–14+0 weeks?",
            "two separate ventricles",
        ),
        (
            "How should isolated mild fetal ventriculomegaly (atrial width 10–12 mm) be managed and counseled?",
            "glomus choroid plexus",
        ),
        (
            "How do ISUOG and Chinese guidelines differ in their minimum requirements for first-trimester structural examination?",
            "local regulatory baseline",
        ),
        (
            "Which views are included in the mid-trimester fetal cardiac screening examination?",
            "four-chamber view",
        ),
        (
            "What indices are used to assess amniotic fluid volume, and what are the deepest vertical pocket (DVP) cutoffs?",
            "deepest vertical pocket",
        ),
        (
            "What crown-rump length (CRL) range is required when measuring nuchal translucency (NT)?",
            "same transabdominal scan",
        ),
        (
            "What are the sonographic findings and mechanisms of the lemon sign and banana sign in open spina bifida?",
            "Chiari II",
        ),
    )
    for question, marker in cases:
        answer_facets = decompose_question(question)
        search_facets = plan_search_facets(question)
        assert search_facets[: len(answer_facets)] == answer_facets
        assert any(marker.casefold() in facet.casefold() for facet in search_facets[len(answer_facets) :])
        rendered = " ".join(search_facets)
        assert "gold_answer" not in rendered
        assert "must_have_statements" not in rendered


def test_generation_messages_can_opt_into_gold_blind_obligation_ledger() -> None:
    result = ReMePlusPipeline(
        FakeBackend({"plane": [hit("digest/wiki/plane.md", "The transventricular plane shows the lateral ventricles.")]}),
        config=ReMePlusPipelineConfig(search_limit=1, context_budget=256),
    ).run("Which structures should be assessed in the transventricular plane?")
    _, user = result.generation_messages(include_obligation_ledger=True)
    assert "证据义务账本" in user
    assert "候选 E 编号只是词面召回提示" in user
    assert "gold_answer" not in user


def test_opt_in_coverage_repair_records_native_replacement() -> None:
    question = "What is the minimum examination, and how is it applied?"
    native_text = "background context " * 80
    candidate_hit = hit(
        "digest/anchors/13.md",
        "# Evidence 13\n\nMinimum examination includes the fetal head and is applied using the local protocol.",
    )
    primary = FakeBackend({question: [hit("digest/anchors/12.md", f"# Evidence 12\n\n{native_text}")]})
    supplemental = FakeBackend(
        {
            "What is the minimum examination": [candidate_hit],
            "how is it applied": [candidate_hit],
        }
    )

    result = ReMePlusPipeline(
        primary,
        supplemental_backend=supplemental,
        source_manifest={12: "guideline-z", 13: "guideline-y"},
        config=ReMePlusPipelineConfig(
            search_limit=1,
            context_budget=8192,
            coverage_repair=True,
            repair_min_score=0.05,
            repair_margin=0.0,
        ),
    ).run(question)

    assert result.replaced_fragment_ids == ("12:1",)
    assert [item.id for item in result.ordered_fragments] == ["13:1"]
    assert result.budget["native_preserved"] is False
    assert any(item.get("stage") == "coverage_repair" for item in result.trace)
