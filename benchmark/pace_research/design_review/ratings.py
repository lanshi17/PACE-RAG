"""Custodian-side helpers for an offline double reading. No clinical judgments are inferred."""

from __future__ import annotations

from collections import Counter
from itertools import product

import numpy as np

from benchmark.pace_research.design_review.analysis import (
    DRAWS,
    FAILURES,
    REPEATS,
    VARIANTS,
    bootstrap_weights,
    roster_index,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.schedule import paired_schedule

SLOT = ("family", "variant", "repeat", "arm")
FLAGS = ("misuse", "major_error", "severe")
USES = {"current", "scope", "history", "comparison", "clarification", "other"}


def _text(t):
    return isinstance(t, str) and bool(t.strip())


def _bool(t):
    return type(t) is bool


def _codes(items):
    return isinstance(items, list) and all(_text(x) for x in items) and len(items) == len(set(items))


def blank_form(code, packet):
    """Only whitelisted, custodian-redacted fields may be bound to a pseudonym."""
    require(
        _text(code) and set(packet) == {"question", "answer", "sources", "required", "forbidden"},
        "unexpected reviewer input",
    )
    require(
        all(_text(packet[k]) for k in ("question", "answer"))
        and all(
            isinstance(packet[k], dict) and all(_text(c) and _text(v) for c, v in packet[k].items())
            for k in ("sources", "required", "forbidden")
        )
        and packet["required"]
        and packet["required"].keys().isdisjoint(packet["forbidden"]),
        "incomplete or ambiguous review material",
    )
    return {
        "code": code,
        "packet_sha256": fingerprint([code, packet]),
        "required": {k: {"result": None, "claims": []} for k in packet["required"]},
        "forbidden": dict.fromkeys(packet["forbidden"]),
        "claims": {},
        "major_error": None,
        "severe": None,
        "unresolved": None,
        "rationale": None,
    }


def score(form, code, packet):
    """Each obligation has one vote. Every assertion, including uncited ones, enters the denominator."""
    blank = blank_form(code, packet)
    require(
        set(form) == set(blank)
        and form["code"] == code
        and form["packet_sha256"] == blank["packet_sha256"]
        and all(form[k].keys() == blank[k].keys() for k in ("required", "forbidden")),
        "form or rubric binding mismatch",
    )
    if form["unresolved"] is not None:
        require(_text(form["unresolved"]), "document incomplete reviews")
        return None
    require(
        _text(form["rationale"])
        and all(_bool(form[k]) for k in ("major_error", "severe"))
        and all(_bool(x) for x in form["forbidden"].values()),
        "missing decision or rationale",
    )
    claims = form["claims"]
    require(isinstance(claims, dict), "claims must be keyed by unique ID")
    for cid, item in claims.items():
        require(
            _text(cid)
            and set(item) == {"span", "use", "source_ids", "basis", "supported", "misuse"}
            and _text(item["span"])
            and item["span"] in packet["answer"]
            and _text(item["basis"])
            and item["use"] in USES
            and _codes(item["source_ids"])
            and set(item["source_ids"]) <= packet["sources"].keys()
            and all(_bool(item[k]) for k in ("supported", "misuse"))
            and not (item["supported"] and item["misuse"]),
            "invalid assertion or evidence binding",
        )
        if item["supported"] and item["use"] != "clarification":
            require(item["source_ids"], "factual support needs a source")
    correct = grounded = 0
    for item in form["required"].values():
        result, ids = item["result"], item["claims"]
        require(
            set(item) == {"result", "claims"}
            and result in {"incorrect_or_absent", "correct", "grounded"}
            and _codes(ids)
            and set(ids) <= claims.keys(),
            "missing or invalid obligation",
        )
        if result != "incorrect_or_absent":
            require(ids, "credit requires traceable assertions")
            correct += 1
        if result == "grounded":
            require(all(claims[c]["supported"] for c in ids), "unsupported grounded obligation")
            grounded += 1
    review = {
        "correct": correct,
        "grounded": grounded,
        "claims": len(claims),
        "supported": sum(item["supported"] for item in claims.values()),
        "misuse": any(item["misuse"] for item in claims.values()),
        "major_error": form["major_error"] or any(form["forbidden"].values()),
        "severe": form["severe"],
    }
    slot_bounds("checked", review, len(packet["required"]))
    return review


def _decisions(form):
    """Differences in assignment, citation, or unit boundaries matter even when totals agree."""
    return {
        "claims": {cid: {k: x for k, x in v.items() if k != "basis"} for cid, v in form["claims"].items()},
        **{k: form[k] for k in ("required", "forbidden", "major_error", "severe")},
    }


def _delivery_digest(records):
    return fingerprint(sorted(records, key=lambda r: tuple(r[k] for k in SLOT)))


def _sha256(s):
    return isinstance(s, str) and len(s) == 64 and set(s) <= set("0123456789abcdef")


def audit_handoff(roster, execution, *, sealed_execution, runtime_sha256):
    """Reconcile a separately sealed, ordered run log before making any blind assignments."""
    require(
        _sha256(runtime_sha256) and fingerprint(execution) == sealed_execution, "execution snapshot drift"
    )
    planned = [(pair, arm) for pair in paired_schedule(roster) for arm in pair["arms"]]
    require(len(planned) == len(execution), "incomplete execution log")
    shared, selections, messages, delivery = {}, {}, {}, []
    for (pair, arm), rec in zip(planned, execution, strict=True):
        require(
            type(rec["wave"]) is type(rec["repeat"]) is int
            and all(rec[k] == pair[k] for k in ("wave", "family", "variant", "repeat"))
            and rec["arm"] == arm
            and rec["runtime_sha256"] == runtime_sha256,
            "schedule or runtime drift",
        )
        q = rec["family"], rec["variant"]
        pool, selection, prompt = (rec[k + "_sha256"] for k in ("pool", "selection", "first_prompt"))
        if pool is not None:
            require(_sha256(pool) and shared.setdefault(q, pool) == pool, "common pool mismatch")
        if selection is not None:
            require(
                pool is not None
                and _sha256(selection)
                and selections.setdefault((*q, arm), selection) == selection,
                "selection drift across repeats",
            )
        if prompt is not None:
            require(
                selection is not None
                and _sha256(prompt)
                and messages.setdefault((*q, selection), prompt) == prompt,
                "arm or repeat changed first prompt",
            )
        if rec["state"] == "checked":
            require(prompt is not None and _sha256(rec["delivered_sha256"]), "unbound delivered answer")
        else:
            slot_bounds(rec["state"], None, 1)
            require(
                rec["delivered_sha256"] is None and (rec["state"] in FAILURES or selection is not None),
                "inconsistent non-delivery",
            )
            if rec["state"] == "not_run":
                require(_text(rec.get("reason")) and prompt is None, "unexplained or attempted not_run")
        delivery.append(
            {**{k: rec[k] for k in (*SLOT, "state", "delivered_sha256")}, "reason": rec.get("reason")}
        )
    return _delivery_digest(delivery)


def _assignment_digest(assignments):
    delivery = []
    for a in assignments:
        packet = a.get("packet")
        bound = fingerprint({k: packet[k] for k in ("question", "answer", "sources")}) if packet else None
        delivery.append(
            {**{k: a[k] for k in (*SLOT, "state")}, "reason": a.get("reason"), "delivered_sha256": bound}
        )
    return _delivery_digest(delivery)


def join_reviews(roster, assignments, forms, *, sealed_assignment, sealed_delivery):
    """Join all scheduled slots to A/B, plus a separate C form on disagreement.

    Form codes and the slot-to-code key must be assigned and sealed privately.
    A missing review has an explicit 'unresolved' record. No slot is dropped.
    """
    require(fingerprint(assignments) == sealed_assignment, "private assignment drift")
    require(
        _assignment_digest(assignments) == sealed_delivery, "review material differs from sealed execution"
    )
    families = roster_index(roster)
    expected = set(product(families, VARIANTS, range(REPEATS), "PS"))
    index = {v["code"]: v for v in forms}
    require(len(index) == len(forms), "duplicate reader code")
    severe_alerts, used = set(), set()
    rows = {k: [] for k in ("A", "B", "adjudicated")}
    arbitration = 0
    for a in assignments:
        key = tuple(a[k] for k in SLOT)
        require(key in expected and type(a["repeat"]) is int, "missing or duplicate assignment")
        expected.remove(key)
        n = families[a["family"]]["required"][a["variant"]]
        row = {k: a[k] for k in (*SLOT, "state")}
        if "reason" in a:
            row["reason"] = a["reason"]
        if a["state"] != "checked":
            require(
                not a.get("codes")
                and a.get("packet") is None
                and (a["state"] != "not_run" or _text(a.get("reason"))),
                "invalid non-delivery",
            )
            slot_bounds(a["state"], None, n)
            for bucket in rows.values():
                bucket.append(dict(row, review=None))
            continue
        packet, codes = a["packet"], a["codes"]
        rubric = {k: packet[k] for k in ("question", "required", "forbidden")}
        require(
            fingerprint(rubric) == families[a["family"]]["rubric_sha256"][a["variant"]],
            "packet differs from the sealed question and rubric",
        )
        require(
            len(packet["required"]) == n
            and set(codes) == set("ABC")
            and all(_text(v) for v in codes.values())
            and len(set(codes.values())) == 3
            and used.isdisjoint(codes.values()),
            "wrong denominator or reused reader code",
        )
        used.update(codes.values())
        require(all(codes[x] in index for x in "AB"), "explicit A/B record required")
        marks = {x: index.pop(c) for x, c in codes.items() if c in index}
        scores = {x: score(v, codes[x], packet) for x, v in marks.items()}
        if any(v["severe"] is True for v in marks.values()):
            severe_alerts.add(key)
        for side in "AB":
            rows[side].append(dict(row, review=scores[side]))
        differs = any(scores[x] is None for x in "AB") or _decisions(marks["A"]) != _decisions(marks["B"])
        require(differs == ("C" in marks), "missing arbitration or unplanned replacement of consensus")
        arbitration += differs
        # Missing an independent read cannot be cured by only one replacement opinion.
        final = scores["C"] if differs else scores["A"]
        if differs and (scores["A"] is None or scores["B"] is None):
            determinate = [x for x in "ABC" if scores[x] is not None]
            if len(determinate) < 2 or _decisions(marks[determinate[0]]) != _decisions(
                marks[determinate[1]]
            ):
                final = None
        rows["adjudicated"].append(dict(row, review=final))
    require(not expected and not index, "incomplete schedule or unassigned form")
    return rows, {"arbitration_requested": arbitration, "severe_alert_slots_any_reader": len(severe_alerts)}


def _rates(cells):
    a, b, c, d = np.moveaxis(cells.astype(float), -1, 0)  # both yes, A only, B only, both no
    count = a + b + c + d
    expected = (a + b) * (a + c) + (c + d) * (b + d)
    with np.errstate(divide="ignore", invalid="ignore"):
        return {
            "agreement": (a + d) / count,
            "positive": 2 * a / (2 * a + b + c),
            "negative": 2 * d / (2 * d + b + c),
            "kappa": ((a + d) * count - expected) / (count**2 - expected),
        }


def agreement(roster, rows, field="misuse"):
    """Pre-arbitration answer-level agreement, resampling whole families, retaining empty families."""
    require(field in FLAGS, "expected a binary expert flag")
    families = roster_index(roster)
    ordered = sorted(families, key=lambda f: (families[f]["stratum"], f))
    sizes = list(Counter(families[f]["stratum"] for f in ordered).values())
    pos = {f: i for i, f in enumerate(ordered)}
    table = np.zeros((len(ordered), 4), dtype=int)
    expected = set(product(families, VARIANTS, range(REPEATS), "PS"))
    incomplete = Counter()
    delivered = 0
    for a, b in zip(rows["A"], rows["B"], strict=True):
        require(all(a[k] == b[k] for k in (*SLOT, "state")), "incorrect review pairing")
        key = tuple(a[k] for k in SLOT)
        require(
            key in expected and type(a["repeat"]) is type(b["repeat"]) is int,
            "invalid slot in agreement table",
        )
        expected.remove(key)
        if a["state"] != "checked":
            continue
        delivered += 1
        if a["review"] is None or b["review"] is None:
            incomplete["both" if a["review"] is b["review"] else "A" if a["review"] is None else "B"] += 1
            continue
        mask = 2 * int(not a["review"][field]) + int(not b["review"][field])
        table[pos[a["family"]], mask] += 1
    require(not expected, "incomplete agreement roster")
    counts = table.sum(axis=0)
    estimates = _rates(counts)
    draws = _rates(bootstrap_weights(sizes) @ table) if min(sizes) >= 2 else {}
    report = {}
    for label, value in estimates.items():
        defined = int(np.isfinite(draws[label]).sum()) if draws else 0
        # Report degeneracy and every undefined resample. Never silently trim them.
        ci = np.percentile(draws[label], [2.5, 97.5]) if defined == DRAWS else None
        report[label] = {
            "value": float(value) if np.isfinite(value) else None,
            "defined_resamples": defined,
            "interval": ci.tolist() if ci is not None and ci[1] > ci[0] else None,
        }
    return {
        "field": field,
        "delivered": delivered,
        "unresolved_by_reader": dict(incomplete),
        "both_yes_A_only_B_only_both_no": counts.tolist(),
        "measures": report,
        "bootstrap_draws": DRAWS if draws else 0,
    }
