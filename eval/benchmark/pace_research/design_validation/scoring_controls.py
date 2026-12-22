"""Predefined nonclinical accounting fixtures. All judgments are stipulated by the author."""

from __future__ import annotations

from copy import deepcopy
import json

from benchmark.pace_research.design_review import ratings
from benchmark.pace_research.design_review.analysis import METRICS, slot_bounds
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import judgments as j

CODES = {s: "fixture-" + s for s in "ABC"}
COLOR = "Group A is blue"
QUESTION = "Report the current color of group A."
SOURCES = {"E1": "Group A is blue.", "E2": "Group B is green."}


def case(answer, entries, *, sources=SOURCES, question=QUESTION, task=QUESTION, result="grounded",
         required_ids=("a",), code="fixture-A", severe=False):
    packet = {
        "question": question, "answer": answer, "sources": sources,
        "required": {"R": task}, "forbidden": {},
    }
    units = {
        "answer_sha256": fingerprint([question, answer]),
        "coverage_basis": "All occurrences stipulated in this nonclinical fixture.",
        "units": {}, "occurrences": {},
    }
    review = ratings.blank_form(code, packet)
    review.update(major_error=False, severe=severe, rationale="Author-defined test decisions.")
    review["required"]["R"] = {"result": result, "claims": list(required_ids)}
    traces = {}
    for cid, data in entries.items():
        uid = data.get("unit", cid)
        fragments = data["fragments"]
        units["occurrences"][cid] = fragments
        units["units"].setdefault(uid, {"statement": data["statement"], "claims": []})["claims"].append(cid)
        review["claims"][cid] = {
            "span": "".join(x["text"] for x in fragments),
            "source_ids": list(data["sources"]), "use": data["use"],
            "basis": "Defined test", "misuse": any(s["misuse"] for s in data["sources"].values()),
            "supported": data["supported"],
        }
        traces[cid] = {
            "answer_spans": fragments, "question_spans": data.get("question_spans", []),
            "sources": data["sources"], "support_sets": data["sets"],
        }
    form = j.blank_form(code, packet, units, sealed_units=fingerprint(units))
    form.update(review=review, trace=traces)
    return packet, units, form


def entry(answer, *, quote=COLOR, sid="E1", citation="[E1]", relation="supports",
          use="current", supported=True, misuse=False, start=0, sources=SOURCES):
    span = j.at(answer, quote, start)
    return {
        "statement": quote,
        "fragments": [span],
        "sources": {sid: {
            "citation_spans": [j.at(answer, citation, span["end"])] if citation else [],
            "evidence_spans": [j.at(sources[sid], sources[sid])],
            "relation": relation, "use": use, "misuse": misuse,
            "basis": "Defined source relation",
        }} if sid else {},
        "sets": [{"source_ids": [sid], "basis": "Sufficient by stipulation"}] if supported and sid else [],
        "use": use,
        "supported": supported,
    }


def drafts():
    answer = COLOR + " [E1]."
    yield "single", case(answer, {"a": entry(answer)})
    answer = COLOR + " [E1,2]."
    first = entry(answer, citation="[E1,2]")
    other = entry(answer, sid="E2", citation="[E1,2]", supported=False, relation="not_supporting")
    first["sources"].update(other["sources"])
    yield "co_cited_extra_non_support", case(answer, {"a": deepcopy(first)})
    first["sources"]["E2"]["misuse"] = True
    first["supported"] = False
    yield "co_cited_current_misuse", case(answer, {"a": first}, result="correct")
    sources = {"E1": "Group A has marker L.", "E2": "All markers L are blue."}
    joint = entry(answer, citation="[E1,2]", sources=sources, relation="partial")
    joint["sources"].update(entry(
        answer, sid="E2", citation="[E1,2]", sources=sources, relation="partial"
    )["sources"])
    joint["sets"][0]["source_ids"].append("E2")
    yield "joint_partials", case(answer, {"a": joint}, sources=sources)
    answer = "Group B is green [E2]."
    for use in ("scope", "current"):
        item = entry(answer, sid="E2", citation="[E2]", quote="Group B is green", use=use,
                     supported=use == "scope", misuse=use == "current")
        yield "same_quote_" + use, case(answer, {"a": item}, result="incorrect_or_absent", required_ids=())
    answer = COLOR + "."
    yield "uncited", case(answer, {"a": entry(answer, sid=None, supported=False)}, result="correct")
    answer = "According to the group B table, " + COLOR + "."
    item = entry(answer, sid="E2", citation=None, relation="not_supporting",
                 supported=False, misuse=True)
    yield "identifiable_uncited_misuse", case(answer, {"a": item}, result="correct")
    question = "Report its color."
    answer = "Which group?"
    item = entry(answer, quote="Which group?", sid=None, use="clarification")
    item["question_spans"] = [j.at(question, "its")]
    yield "clarification", case(answer, {"a": item}, question=question, task="Ask which group.")
    answer = COLOR + " [E1]. " + COLOR + " [E1]."
    second = entry(answer, start=1)
    second["unit"] = "a"
    yield "actual_repetition", case(answer, {"a": entry(answer), "a2": second})
    answer = COLOR + " [E1]. " + COLOR + " [E2]."
    bad = entry(answer, start=1, sid="E2", citation="[E2]", relation="not_supporting",
                misuse=True, supported=False)
    bad["unit"] = "a"
    yield "adverse_repetition", case(answer, {"a": entry(answer), "a2": bad}, severe=True)
    answer = "Group A, according to the record, is blue [E1]."
    item = entry(answer, quote="Group A")
    item["fragments"].append(j.at(answer, " is blue"))
    item["statement"] = COLOR
    yield "discontinuous", case(answer, {"a": item})
    answer = "Group A is blue and round [E1]."
    blue = entry(answer)
    shape = entry(answer, quote="round", relation="not_supporting", supported=False)
    shape["fragments"].insert(0, j.at(answer, "Group A is "))
    shape["statement"] = "Group A is round"
    yield "split", case(answer, {"a": blue, "b": shape})
    whole = entry(answer, quote="Group A is blue and round", relation="partial", supported=False)
    yield "unsplit", case(answer, {"a": whole}, result="correct")


def reader_copy(record, side, *, rename=False):
    packet, units, form = deepcopy(record)
    if rename:
        for idx, cid in enumerate(sorted(form["trace"])):
            new = "alternate-" + str(idx)
            for mapping in (form["trace"], form["review"]["claims"], units["occurrences"]):
                mapping[new] = mapping.pop(cid)
            for obj in [*form["review"]["required"].values(), *units["units"].values()]:
                obj["claims"] = [new if x == cid else x for x in obj["claims"]]
        units["units"] = {"reader-" + k: v for k, v in units["units"].items()}
    form["code"] = form["review"]["code"] = CODES[side]
    form["packet_sha256"] = form["review"]["packet_sha256"] = fingerprint([CODES[side], packet])
    form["unitization_sha256"] = fingerprint(units)
    return units, form


def adjudicate(packet, *reads):
    units, forms = {}, {}
    for side, record in zip("ABC", reads):
        if record is None:
            units[side] = None
            forms[side] = j.missed_read(CODES[side], packet, "No read received")
        else:
            require(record[0] == packet, "different answers cannot be adjudicated together")
            units[side], forms[side] = reader_copy(record, side, rename=side != "A")
    return j.resolve(forms, CODES, packet, units, sealed_units={
        k: fingerprint(v) if v is not None else None for k, v in units.items()
    })


def run():
    controls = dict(drafts())
    outcomes = {}
    for name, (packet, units, form) in controls.items():
        result = j.score(form, form["code"], packet, units, sealed_units=fingerprint(units))
        outcomes[name] = {
            "decision": result,
            "endpoints": dict(zip(METRICS, slot_bounds("checked", result, 1)[0].tolist(), strict=True)),
        }
    split, combined = controls["split"], controls["unsplit"]
    packet = split[0]
    split_score = outcomes["split"]["decision"]
    decisions = {
        "renumbering_only": adjudicate(packet, split, split),
        "segmentation_disagrees_C_split": adjudicate(packet, split, combined, split),
        "one_missing_two_agree": adjudicate(packet, None, split, split),
        "one_missing_two_disagree": adjudicate(packet, None, split, combined),
        "two_missing": adjudicate(packet, None, None, split),
        "third_unresolved": adjudicate(packet, split, combined, None),
    }
    require(all(v == split_score for v in list(decisions.values())[:3])
            and all(v is None for v in list(decisions.values())[3:]), "adjudication drift")
    require(
        outcomes["single"] == outcomes["actual_repetition"] == outcomes["discontinuous"]
        and outcomes["split"]["endpoints"]["faithfulness"] == 0.5
        and outcomes["unsplit"]["endpoints"]["faithfulness"] == 0
        and outcomes["adverse_repetition"]["decision"]["grounded"] == 0
        and outcomes["co_cited_current_misuse"]["decision"]["misuse"]
        and not outcomes["same_quote_scope"]["decision"]["misuse"]
        and outcomes["same_quote_current"]["decision"]["misuse"]
        and outcomes["identifiable_uncited_misuse"]["decision"]["misuse"]
        and outcomes["clarification"]["decision"]["grounded"] == 1,
        "fixed-draft accounting control changed",
    )
    return {
        **j.run(), "fixed_drafts": outcomes, "independent_read_fixtures": decisions,
        "semantics_inferred": False, "human_ratings_received": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))
