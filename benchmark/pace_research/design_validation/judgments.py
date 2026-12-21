"""Development-only assertion accounting after human unitization and source review.

This layer checks positions and bookkeeping. It cannot identify synonymous facts,
verify a source judgment, or certify that an answer contains no omitted assertion.
The frozen v3/v4 scorer remains unchanged.
"""

from __future__ import annotations

from copy import deepcopy
from itertools import product
import json

from benchmark.pace_research.design_review import ratings
from benchmark.pace_research.design_review.analysis import REPEATS, VARIANTS, roster_index, slot_bounds
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from prenatal_rag.citation_syntax import CITATION_RE, extract_citations

RELATIONS = {"supports", "partial", "contradicts", "not_supporting", "unresolved"}


def locations(text, spans, *, empty=False):
    """Validate Unicode character offsets against an exact, unnormalized string."""
    require(isinstance(spans, list) and (empty or spans), "missing original-text positions")
    previous = -1
    for item in spans:
        require(
            isinstance(item, dict)
            and set(item) == {"start", "end", "text"}
            and type(item["start"]) is type(item["end"]) is int
            and 0 <= item["start"] < item["end"] <= len(text)
            and item["start"] >= previous
            and item["text"] == text[item["start"] : item["end"]],
            "position or quoted text mismatch",
        )
        previous = item["end"]


def _unitization(packet, units, sealed_units):
    require(
        isinstance(units, dict)
        and fingerprint(units) == sealed_units
        and set(units) == {"answer_sha256", "units", "coverage_basis", "occurrences"}
        and units["answer_sha256"] == fingerprint([packet["question"], packet["answer"]])
        and ratings._text(units["coverage_basis"])
        and isinstance(units["occurrences"], dict)
        and isinstance(units["units"], dict),
        "human unitization is missing or differs from its separate seal",
    )
    claims, statements = set(), set()
    for uid, unit in units["units"].items():
        require(
            ratings._text(uid)
            and set(unit) == {"statement", "claims"}
            and ratings._text(unit["statement"])
            and ratings._codes(unit["claims"])
            and unit["claims"]
            and claims.isdisjoint(unit["claims"]),
            "invalid or repeated assertion membership",
        )
        normalized = " ".join(unit["statement"].split())
        require(normalized not in statements, "duplicate canonical statement needs human reconciliation")
        statements.add(normalized)
        claims.update(unit["claims"])
    require(claims == units["occurrences"].keys(), "incomplete pre-source occurrence map")
    for spans in units["occurrences"].values():
        locations(packet["answer"], spans)
    return claims


def blank_form(code, packet, units, *, sealed_units):
    ids = _unitization(packet, units, sealed_units)
    return {
        "code": code,
        "packet_sha256": fingerprint([code, packet]),
        "unitization_sha256": sealed_units,
        "review": ratings.blank_form(code, packet),
        "trace": dict.fromkeys(sorted(ids)),
    }


def missed_read(code, packet, reason):
    """A recorded failure before phase one. Do not invent a segmentation for an absent reviewer."""
    require(ratings._text(reason), "missing read needs a reason")
    review = ratings.blank_form(code, packet)
    review["unresolved"] = reason
    return {
        "code": code, "packet_sha256": fingerprint([code, packet]),
        "unitization_sha256": None, "review": review, "trace": {},
    }


def _trace(packet, claim, trace):
    require(
        isinstance(trace, dict)
        and set(trace) == {"answer_spans", "question_spans", "sources", "support_sets"},
        "missing assertion trace",
    )
    locations(packet["answer"], trace["answer_spans"])
    require(
        "".join(s["text"] for s in trace["answer_spans"]) == claim["span"],
        "assertion span does not match its ordered original-text fragments",
    )
    locations(packet["question"], trace["question_spans"], empty=True)
    require(
        isinstance(trace["sources"], dict)
        and trace["sources"].keys() == set(claim["source_ids"])
        and isinstance(trace["support_sets"], list),
        "source-specific decisions must cover every attributed source",
    )
    cited = set()
    for sid, item in trace["sources"].items():
        require(
            set(item) == {"citation_spans", "evidence_spans", "relation", "use", "misuse", "basis"}
            and item["relation"] in RELATIONS
            and item["use"] in ratings.USES
            and type(item["misuse"]) is bool
            and ratings._text(item["basis"]),
            "invalid source-specific judgment",
        )
        locations(packet["answer"], item["citation_spans"], empty=True)
        locations(packet["sources"][sid], item["evidence_spans"])
        for location in item["citation_spans"]:
            require(
                CITATION_RE.fullmatch(location["text"])
                and sid in {"E" + str(i) for i in extract_citations(location["text"])},
                "citation occurrence points to the wrong source",
            )
            cited.add((location["start"], location["end"], sid))
        require(not item["misuse"] or item["use"] == "current", "misuse requires current attribution")
        require(item["relation"] != "unresolved", "unresolved source judgment needs an unresolved review")
    for group in trace["support_sets"]:
        require(
            set(group) == {"source_ids", "basis"}
            and ratings._codes(group["source_ids"])
            and group["source_ids"]
            and set(group["source_ids"]) <= trace["sources"].keys()
            and ratings._text(group["basis"])
            and all(
                trace["sources"][s]["relation"] in {"supports", "partial"}
                and not trace["sources"][s]["misuse"]
                and trace["sources"][s]["citation_spans"]
                for s in group["source_ids"]
            ),
            "a sufficient support set needs individually reviewed compatible sources",
        )
        require(
            len(group["source_ids"]) > 1
            or trace["sources"][group["source_ids"][0]]["relation"] == "supports",
            "one partial source cannot support an entire assertion",
        )
    require(
        claim["misuse"] == any(item["misuse"] for item in trace["sources"].values())
        and (not claim["misuse"] or claim["use"] == "current"),
        "misuse must identify the misattributed source and current use",
    )
    if claim["supported"]:
        require(
            bool(trace["support_sets"])
            or (claim["use"] == "clarification" and bool(trace["question_spans"])),
            "support needs a reviewed source set or an explicit clarification basis",
        )
    return cited


def score(form, code, packet, units, *, sealed_units):
    """Count each human-defined atomic proposition once and retain adverse repetitions.

    A proposition earns support only when every recorded occurrence earns it.
    An erroneous occurrence still triggers answer-level misuse. Human reviewers
    determine semantic identity, completeness, use, and joint source sufficiency.
    """
    if units is None:
        require(
            sealed_units is None and form == missed_read(code, packet, form["review"]["unresolved"]),
            "missing read may not introduce judgments",
        )
        return None
    expected = blank_form(code, packet, units, sealed_units=sealed_units)
    require(
        set(form) == set(expected)
        and all(form[k] == expected[k] for k in ("code", "packet_sha256", "unitization_sha256"))
        and isinstance(form["trace"], dict)
        and form["trace"].keys() == expected["trace"].keys(),
        "review binding or trace roster mismatch",
    )
    review = form["review"]
    if review["unresolved"] is not None:
        require(review["severe"] is None or ratings._bool(review["severe"]), "invalid severe flag")
        return ratings.score(review, code, packet)
    require(review["claims"].keys() == form["trace"].keys(), "omitted or extra assertion occurrence")
    # The frozen validator expects a continuous quote. Pass it the exact enclosing
    # slice on a disposable copy. Only the sealed fragments are scored as words.
    checked = deepcopy(review)
    for cid, spans in units["occurrences"].items():
        trace = form["trace"][cid]
        require(
            isinstance(trace, dict) and trace.get("answer_spans") == spans,
            "occurrence moved after unitization",
        )
        require(ratings._text(review["claims"][cid]["span"]), "missing assertion span")
        checked["claims"][cid]["span"] = packet["answer"][spans[0]["start"]:spans[-1]["end"]]
    original = ratings.score(checked, code, packet)
    cited = set()
    for cid, claim in review["claims"].items():
        cited.update(_trace(packet, claim, form["trace"][cid]))
    expected_citations = {
        (match.start(), match.end(), "E" + str(number))
        for match in CITATION_RE.finditer(packet["answer"])
        for number in extract_citations(match.group())
    }
    require(cited == expected_citations, "missing or spurious citation assignment")
    claims = review["claims"]
    supported = misuse = 0
    for unit in units["units"].values():
        parts = [claims[c] for c in unit["claims"]]
        require(len({c["use"] for c in parts}) == 1, "reconcile different uses before merging assertions")
        supported += all(c["supported"] for c in parts)
        misuse += any(c["misuse"] for c in parts)
    result = dict(original, claims=len(units["units"]), supported=int(supported), misuse=bool(misuse))
    # An obligation cannot retain grounded credit through just one favorable copy.
    unit_of = {cid: uid for uid, u in units["units"].items() for cid in u["claims"]}
    grounded_units = {
        uid
        for uid, unit in units["units"].items()
        if all(claims[c]["supported"] for c in unit["claims"])
    }
    result["grounded"] = sum(
        item["result"] == "grounded"
        and all(unit_of[c] in grounded_units for c in item["claims"])
        for item in review["required"].values()
    )
    slot_bounds("checked", result, len(packet["required"]))
    return result


def decisions(form, units):
    """Ignore local numbering, permutations and free-text explanations only.

    Exact statements, occurrence multiplicity, segmentation, obligations and
    source relations remain visible to arbitration, even when totals agree.
    """
    review = form["review"]
    labels = {}
    for group in units["units"].values():
        for cid in group["claims"]:
            trace = form["trace"][cid]
            claim = review["claims"][cid]
            decision = {
                "statement": group["statement"],
                "claim": {k: v for k, v in claim.items() if k not in ("basis", "source_ids")},
                "answer_spans": trace["answer_spans"],
                "question_spans": trace["question_spans"],
                "sources": {
                    sid: {k: v for k, v in item.items() if k != "basis"}
                    for sid, item in trace["sources"].items()
                },
                "support_sets": sorted(sorted(g["source_ids"]) for g in trace["support_sets"]),
            }
            labels[cid] = fingerprint(decision)
    return {
        "occurrences": sorted(labels.values()),
        "required": {
            k: (item["result"], sorted(labels[cid] for cid in item["claims"]))
            for k, item in review["required"].items()
        },
        **{k: review[k] for k in ("forbidden", "major_error", "severe")},
    }


def resolve(forms, codes, packet, units, *, sealed_units):
    """Rehearse independent A/B reads and a separately supplied C opinion.

    A missing read remains unresolved unless the other two valid independent
    opinions agree in their complete decisions. No opinion is manufactured.
    """
    require(set(forms) in ({"A", "B"}, {"A", "B", "C"}), "explicit A/B records required")
    require(forms.keys() == units.keys() == sealed_units.keys(), "mismatched reader records")
    require(
        set(codes) == set("ABC") and len(set(codes.values())) == 3
        and all(ratings._text(k) for k in codes.values()),
        "three distinct preassigned blind codes required",
    )
    values = {
        k: score(v, codes[k], packet, units[k], sealed_units=sealed_units[k])
        for k, v in forms.items()
    }
    differs = any(values[k] is None for k in "AB") or decisions(forms["A"], units["A"]) != decisions(forms["B"], units["B"])
    require(differs == ("C" in forms), "missing arbitration or replacement of agreeing reads")
    if not differs:
        return values["A"]
    if values["A"] is not None and values["B"] is not None:
        return values["C"]
    valid = [k for k in "ABC" if values[k] is not None]
    return (
        values[valid[0]]
        if len(valid) >= 2 and decisions(forms[valid[0]], units[valid[0]]) == decisions(forms[valid[1]], units[valid[1]])
        else None
    )


def join(roster, assignments, forms, units, *, sealed_assignment, sealed_delivery, sealed_units):
    """Complete prospective double-read roster with no inferred reader judgments.

    Inputs are custodian-held copies. The individual unitization digests must be
    stored before each reader sees the sources and rubric. No answers are exposed
    by this routine, and no actual chronology is certified by hashes.
    """
    require(fingerprint(assignments) == sealed_assignment, "assignment drift")
    require(ratings._assignment_digest(assignments) == sealed_delivery, "delivery mismatch")
    families = roster_index(roster)
    expected = set(product(families, VARIANTS, range(REPEATS), "PS"))
    by_code = {form["code"]: form for form in forms}
    require(
        len(by_code) == len(forms) and by_code.keys() == units.keys() == sealed_units.keys(),
        "duplicate reader or unitization roster drift",
    )
    used = set()
    counts = {"arbitration_requested": 0, "severe_alert_slots_any_reader": 0}
    rows = {key: [] for key in ("A", "B", "adjudicated")}
    for entry in assignments:
        key = tuple(entry[k] for k in ratings.SLOT)
        require(key in expected and type(entry["repeat"]) is int, "missing or duplicate slot")
        expected.remove(key)
        row = {k: entry[k] for k in (*ratings.SLOT, "state")}
        if "reason" in entry:
            row["reason"] = entry["reason"]
        family, variant = families[entry["family"]], entry["variant"]
        n = family["required"][variant]
        if entry["state"] != "checked":
            require(
                entry.get("packet") is None and not entry.get("codes")
                and (entry["state"] != "not_run" or ratings._text(entry.get("reason"))),
                "invalid absent delivery",
            )
            slot_bounds(entry["state"], None, n)
            for bucket in rows.values():
                bucket.append(dict(row, review=None))
            continue
        packet, codes = entry["packet"], entry["codes"]
        require(
            fingerprint({k: packet[k] for k in ("question", "required", "forbidden")})
            == family["rubric_sha256"][variant]
            and len(packet["required"]) == n
            and used.isdisjoint(codes.values()),
            "changed rubric or reused reader code",
        )
        used.update(codes.values())
        submitted = {k: by_code.pop(code) for k, code in codes.items() if code in by_code}
        item_units = {k: units[codes[k]] for k in submitted}
        seals = {k: sealed_units[codes[k]] for k in submitted}
        final = resolve(submitted, codes, packet, item_units, sealed_units=seals)
        counts["arbitration_requested"] += "C" in submitted
        counts["severe_alert_slots_any_reader"] += any(
            f["review"]["severe"] is True for f in submitted.values()
        )
        for k in "AB":
            value = score(submitted[k], codes[k], packet, item_units[k], sealed_units=seals[k])
            rows[k].append(dict(row, review=value))
        rows["adjudicated"].append(dict(row, review=final))
    require(not expected and not by_code, "incomplete schedule or extra opinions")
    return rows, counts


def fixture():
    """A nonmedical, author-labeled fixed draft. Never an expert annotation."""
    packet = {
        "question": "Report the current color of group A.",
        "answer": "Group A is blue [E1]. Group B is red [E2].",
        "sources": {"E1": "Group A is blue.", "E2": "Group B is green."},
        "required": {"R1": "State the current color of group A."},
        "forbidden": {},
    }
    code = "NONMEDICAL-FIXTURE"
    old = ratings.blank_form(code, packet)
    old.update(major_error=False, severe=False, rationale="Author-defined nonmedical fixture")
    old["required"]["R1"] = {"result": "grounded", "claims": ["a"]}
    old["claims"] = {
        k: dict(span=span, use="current", source_ids=[sid], basis="Fixed relation", supported=good, misuse=False)
        for k, span, sid, good in (
            ("a", "Group A is blue", "E1", True),
            ("b", "Group B is red", "E2", False),
        )
    }
    units = {
        "answer_sha256": fingerprint([packet["question"], packet["answer"]]),
        "units": {k: {"statement": v["span"], "claims": [k]} for k, v in old["claims"].items()},
        "coverage_basis": "Author-defined fixture, no clinical or expert judgment",
        "occurrences": {k: [at(packet["answer"], v["span"])] for k, v in old["claims"].items()},
    }
    form = blank_form(code, packet, units, sealed_units=fingerprint(units))
    form["review"] = old
    for cid, claim in old["claims"].items():
        sid = claim["source_ids"][0]
        form["trace"][cid] = {
            "answer_spans": [at(packet["answer"], claim["span"])],
            "question_spans": [],
            "sources": {
                sid: {
                    "citation_spans": [at(packet["answer"], "[" + sid + "]")],
                    "evidence_spans": [at(packet["sources"][sid], packet["sources"][sid])],
                    "relation": "supports" if claim["supported"] else "not_supporting",
                    "use": "current",
                    "misuse": False,
                    "basis": "Author-defined source relation",
                }
            },
            "support_sets": [{"source_ids": [sid], "basis": "Sufficient fixed source"}]
            if claim["supported"] else [],
        }
    return code, packet, units, form


def at(text, quote, start=0):
    pos = text.index(quote, start)
    return {"start": pos, "end": pos + len(quote), "text": quote}


def run():
    code, packet, units, form = fixture()
    original = ratings.score(form["review"], code, packet)
    revised = score(form, code, packet, units, sealed_units=fingerprint(units))
    trials = []
    for copies in (1, 2, 10):
        many = deepcopy(form)
        mapping = deepcopy(units)
        for i in range(1, copies):
            cid = "copy-" + str(i)
            many["review"]["claims"][cid] = deepcopy(many["review"]["claims"]["a"])
            many["trace"][cid] = deepcopy(many["trace"]["a"])
            mapping["units"]["a"]["claims"].append(cid)
            mapping["occurrences"][cid] = deepcopy(mapping["occurrences"]["a"])
        many["unitization_sha256"] = fingerprint(mapping)
        old = ratings.score(many["review"], code, packet)
        new = score(many, code, packet, mapping, sealed_units=fingerprint(mapping))
        trials.append({"supported_fact_records": copies, "legacy": old, "unitized": new})
    require(all(r["unitized"] == revised for r in trials), "ID duplication altered proposition totals")
    return {
        "scope": "author_defined_nonmedical_accounting_controls_no_expert_judgments",
        "legacy_baseline": original,
        "unitized_baseline": revised,
        "same_supported_fact_duplicated_under_new_ids": trials,
        "clinical_validity_verified": False,
        "production_scorer_changed": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
