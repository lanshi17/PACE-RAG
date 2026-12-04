from __future__ import annotations

import hashlib
import json

import pytest

from benchmark.pace_research.facet_embedding_cache import _encode, _load_base_vectors, run


def test_load_base_vectors_requires_matching_cases_model_and_complete_vectors(tmp_path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    cache = tmp_path / "base.json"
    cases_sha = hashlib.sha256(cases.read_bytes()).hexdigest()
    facet_id = hashlib.sha256(b"What is measured?").hexdigest()
    cache.write_text(json.dumps({
        "cases_sha256": cases_sha,
        "model": "text-embedding-3-large",
        "dimensions": 3,
        "facets": [{"facet_id": facet_id, "text": "What is measured?"}],
        "vectors": {facet_id: _encode([1.0, 2.0, 3.0])},
    }))

    assert _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3) == {facet_id: _encode([1.0, 2.0, 3.0])}

    bad = json.loads(cache.read_text())
    bad["vectors"] = {}
    cache.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="without vectors"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)
    bad["vectors"] = {facet_id: _encode([1.0, 2.0])}
    cache.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="dimensions or values"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)
    bad["facets"][0]["text"] = "Changed"
    cache.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="facet ID"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)


def test_load_base_vectors_rejects_different_frozen_cases(tmp_path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"Changed"}\n')
    cache = tmp_path / "base.json"
    cache.write_text(json.dumps({
        "cases_sha256": "wrong",
        "model": "text-embedding-3-large",
        "dimensions": 3,
        "facets": [],
        "vectors": {},
    }))
    with pytest.raises(ValueError, match="different frozen cases"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)


def test_load_base_vectors_can_explicitly_reuse_compatible_vectors_across_case_sets(tmp_path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"holdout","question":"q"}\n')
    cache = tmp_path / "cache.json"
    import hashlib
    import json
    facet_id = hashlib.sha256(b"facet").hexdigest()
    cache.write_text(json.dumps({
        "cases_sha256": "different",
        "model": "text-embedding-3-large",
        "dimensions": 3,
        "facets": [{"facet_id": facet_id, "text": "facet"}],
        "vectors": {facet_id: _encode([1.0, 2.0, 3.0])},
    }))
    assert _load_base_vectors(
        cache, cases_path=cases, model="text-embedding-3-large", dimensions=3,
        allow_case_set_mismatch=True,
    ) == {facet_id: _encode([1.0, 2.0, 3.0])}


def test_resume_rejects_unbound_state_before_request(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import benchmark.pace_research.facet_embedding_cache as cache_module

    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"completed": {}, "requests": 0}))
    monkeypatch.setattr(cache_module, "load_environment", lambda: SimpleNamespace(
        api_key="test", api_base="https://example.invalid/v1", embedding_model="test", embedding_dimension=3,
    ))
    with pytest.raises(ValueError, match="state does not match"):
        run(cases_path=cases, out_path=tmp_path / "out.json", state_path=state, interval_seconds=60)


def test_failed_request_leaves_in_flight_marker_and_never_automatically_retries(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import openai
    import benchmark.pace_research.facet_embedding_cache as cache_module

    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    state = tmp_path / "state.json"
    calls = []
    class Embeddings:
        def create(self, **kwargs):
            calls.append(kwargs)
            raise OSError("connection lost after possible send")
    monkeypatch.setattr(cache_module, "load_environment", lambda: SimpleNamespace(
        api_key="test", api_base="https://example.invalid/v1", embedding_model="test", embedding_dimension=3,
    ))
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: SimpleNamespace(embeddings=Embeddings()))
    args = dict(cases_path=cases, out_path=tmp_path / "out.json", state_path=state, interval_seconds=60)
    with pytest.raises(OSError):
        run(**args)
    assert json.loads(state.read_text())["in_flight"]
    with pytest.raises(RuntimeError, match="unknown send or completion state"):
        run(**args)
    assert len(calls) == 1


@pytest.mark.parametrize("data", [
    [dict(index=1, embedding=[1.0, 2.0, 3.0])],
    [dict(index=0, embedding=[1.0, float('nan'), 3.0])],
])
def test_invalid_embedding_response_stays_in_flight(tmp_path, monkeypatch, data) -> None:
    from types import SimpleNamespace
    import openai
    import benchmark.pace_research.facet_embedding_cache as cache_module

    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    state = tmp_path / "state.json"
    monkeypatch.setattr(cache_module, "load_environment", lambda: SimpleNamespace(
        api_key="test", api_base="https://example.invalid/v1", embedding_model="test", embedding_dimension=3,
    ))
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: SimpleNamespace(
        embeddings=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(data=[SimpleNamespace(**x) for x in data])),
    ))
    with pytest.raises((RuntimeError, ValueError)):
        run(cases_path=cases, out_path=tmp_path / "out.json", state_path=state, interval_seconds=60)
    assert json.loads(state.read_text())["in_flight"]


def test_incremental_cache_reuses_base_and_embeds_only_new_facets(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import openai
    import benchmark.pace_research.facet_embedding_cache as cache_module

    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    planned = cache_module.planned_facets(cases)
    assert len(planned) >= 2
    base = tmp_path / "base.json"
    first = planned[0]
    base.write_text(json.dumps({
        "cases_sha256": hashlib.sha256(cases.read_bytes()).hexdigest(),
        "model": "test", "dimensions": 3, "facets": [first],
        "vectors": {first["facet_id"]: _encode([1.0, 2.0, 3.0])},
    }))
    sent = []
    def create(**kwargs):
        sent.extend(kwargs["input"])
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[4.0, 5.0, 6.0]) for i in range(len(kwargs["input"]))])
    monkeypatch.setattr(cache_module, "load_environment", lambda: SimpleNamespace(
        api_key="test", api_base="https://example.invalid/v1", embedding_model="test", embedding_dimension=3,
    ))
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: SimpleNamespace(embeddings=SimpleNamespace(create=create)))
    out, state = tmp_path / "out.json", tmp_path / "state.json"
    result = run(cases_path=cases, out_path=out, state_path=state, interval_seconds=60, base_cache_path=base)
    payload = json.loads(out.read_text())
    assert sent == [row["text"] for row in planned[1:]]
    assert result["external_requests"] == 1
    assert payload["reused_vector_count"] == 1
    assert set(payload["vectors"]) == {row["facet_id"] for row in planned}
    assert not state.exists()
