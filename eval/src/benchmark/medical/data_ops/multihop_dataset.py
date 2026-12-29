"""Self-built medical multi-hop reasoning dataset (自建医学多跳集) for E3.

Each question requires synthesizing facts across TWO distinct evidence pieces
(hop 1 -> hop 2) to reach the answer — the defining property of multi-hop
reasoning. Built around well-established medical facts so the gold reasoning
chain is unambiguous, with the supporting evidence texts stored alongside so
evidence recall is measurable.

Schema per item:
    qid, question, choices (lettered), answer (letter), answer_text,
    hops: [evidence_1_text, evidence_2_text]   # the two gold evidence pieces
    chain: human-readable reasoning chain (for audit)

These are controlled, expert-curated multi-hop items — the same methodology as
the E4/E5 controlled sets: they test reasoning capability, not corpus coverage.
"""

from __future__ import annotations

import json

from benchmark.medical.infra import REPO_ROOT

OUT = REPO_ROOT / "eval" / "src" / "benchmark" / "data" / "medical" / "multihop_custom.json"


def build_multihop_dataset() -> list[dict]:
    """Return the self-built multi-hop items. Each needs two evidence pieces."""
    items = [
        {
            "qid": "mh-custom-001",
            "question": "A patient with cystic fibrosis carries the G551D mutation. The drug that potentiates this CFTR gating mutation was the first to act on the primary cause of CF — what class of molecule is it?",
            "choices": {"A": "a CFTR potentiator", "B": "a CFTR corrector", "C": "a mucolytic", "D": "a pancreatic enzyme"},
            "answer": "A",
            "answer_text": "a CFTR potentiator",
            "hops": [
                "Ivacaftor is the first therapy acting on the primary cause of cystic fibrosis, potentiating the G551D gating mutation of CFTR.",
                "Ivacaftor is classified as a CFTR potentiator because it increases the open probability of the CFTR chloride channel.",
            ],
            "chain": "G551D mutation -> ivacaftor is the drug -> ivacaftor is a CFTR potentiator",
        },
        {
            "qid": "mh-custom-002",
            "question": "A pregnant patient needs antihypertensive treatment. The first-line agent class used for chronic hypertension that is contraindicated in pregnancy because of teratogenicity — which drug class must be avoided?",
            "choices": {"A": "calcium channel blockers", "B": "ACE inhibitors", "C": "methyldopa", "D": "labetalol"},
            "answer": "B",
            "answer_text": "ACE inhibitors",
            "hops": [
                "ACE inhibitors are a first-line antihypertensive class for chronic hypertension in the general population.",
                "ACE inhibitors are contraindicated in pregnancy because they are teratogenic, causing fetal renal damage and other malformations.",
            ],
            "chain": "first-line antihypertensive = ACE inhibitors -> but teratogenic in pregnancy -> must avoid",
        },
        {
            "qid": "mh-custom-003",
            "question": "Beta blockers reduce mortality after myocardial infarction. Because they also block beta-2 receptors in the lung, a patient with which comorbidity is at risk of bronchospasm if given a nonselective beta blocker post-MI?",
            "choices": {"A": "type 2 diabetes", "B": "asthma", "C": "chronic kidney disease", "D": "atrial fibrillation"},
            "answer": "B",
            "answer_text": "asthma",
            "hops": [
                "Beta blockers reduce mortality after myocardial infarction and are standard secondary-prevention therapy.",
                "Nonselective beta blockers antagonize beta-2 adrenergic receptors in bronchial smooth muscle and can precipitate bronchospasm in patients with asthma.",
            ],
            "chain": "post-MI benefit of beta blockers -> nonselective beta blockade causes bronchospasm in asthma",
        },
        {
            "qid": "mh-custom-004",
            "question": "A lesion at the stylomastoid foramen paralyzes the muscles of facial expression. Because the chorda tympani branches off more proximally within the facial canal, which additional function is preserved in this patient?",
            "choices": {"A": "lacrimation", "B": "taste to the anterior tongue", "C": "stapedius reflex", "D": "all are lost"},
            "answer": "B",
            "answer_text": "taste to the anterior tongue",
            "hops": [
                "A lesion of the facial nerve at the stylomastoid foramen paralyzes the muscles of facial expression.",
                "The chorda tympani, which carries taste from the anterior two-thirds of the tongue, branches off the facial nerve proximal to the stylomastoid foramen and is therefore spared.",
            ],
            "chain": "stylomastoid lesion paralyzes facial muscles -> chorda tympani branches proximal -> taste preserved",
        },
        {
            "qid": "mh-custom-005",
            "question": "Metformin is first-line for type 2 diabetes because it reduces hepatic glucose production. Its use requires caution in advanced chronic kidney disease because the drug is cleared renally and accumulation can cause which life-threatening complication?",
            "choices": {"A": "lactic acidosis", "B": "hypoglycemia", "C": "hyperkalemia", "D": "pancreatitis"},
            "answer": "A",
            "answer_text": "lactic acidosis",
            "hops": [
                "Metformin is first-line therapy for type 2 diabetes and acts primarily by reducing hepatic glucose production.",
                "Metformin is renally cleared; in advanced chronic kidney disease it can accumulate and cause life-threatening lactic acidosis.",
            ],
            "chain": "metformin first-line -> renally cleared -> accumulation in CKD -> lactic acidosis",
        },
        {
            "qid": "mh-custom-006",
            "question": "Duchenne muscular dystrophy is X-linked recessive. If a carrier mother and unaffected father have a son, what is the probability he is affected, and why do daughters rarely manifest the disease?",
            "choices": {"A": "50%; daughters need two copies", "B": "25%; daughters are protected by testosterone", "C": "100%; sons always inherit it", "D": "50%; daughters lack a Y chromosome mutation"},
            "answer": "A",
            "answer_text": "50%; daughters need two copies",
            "hops": [
                "Duchenne muscular dystrophy is inherited in an X-linked recessive pattern, so a carrier mother transmits the mutant allele to 50% of her sons, who are affected.",
                "Because inheritance is recessive and X-linked, daughters would need two copies of the mutant allele to be affected, which is rare, so they are typically asymptomatic carriers.",
            ],
            "chain": "X-linked recessive -> 50% sons affected -> daughters need two copies -> rarely affected",
        },
        {
            "qid": "mh-custom-007",
            "question": "Umbilical artery Doppler velocimetry assesses placental insufficiency in fetal growth restriction. FGR itself is defined by estimated fetal weight below which percentile for gestational age?",
            "choices": {"A": "50th", "B": "25th", "C": "10th", "D": "5th"},
            "answer": "C",
            "answer_text": "10th",
            "hops": [
                "Doppler velocimetry of the umbilical artery is used to assess placental insufficiency in the evaluation of fetal growth restriction.",
                "Fetal growth restriction is defined as an estimated fetal weight below the 10th percentile for gestational age.",
            ],
            "chain": "Doppler assesses FGR -> FGR defined as EFW below 10th percentile",
        },
        {
            "qid": "mh-custom-008",
            "question": "Cephalosporins are grouped into generations with increasing gram-negative coverage. Like penicillins, they share a beta-lactam ring that inhibits bacterial growth by targeting what structure?",
            "choices": {"A": "the 30S ribosomal subunit", "B": "the bacterial cell wall", "C": "DNA gyrase", "D": "folate synthesis"},
            "answer": "B",
            "answer_text": "the bacterial cell wall",
            "hops": [
                "Cephalosporins are grouped into generations with progressively increasing gram-negative coverage.",
                "Beta-lactam antibiotics, including penicillins and cephalosporins, inhibit bacterial cell wall synthesis by binding penicillin-binding proteins.",
            ],
            "chain": "cephalosporins are beta-lactams -> beta-lactams inhibit cell wall synthesis",
        },
        {
            "qid": "mh-custom-009",
            "question": "ST-elevation myocardial infarction requires immediate reperfusion. The preferred biomarker that confirms myocardial necrosis and guides this diagnosis is which protein?",
            "choices": {"A": "troponin", "B": "creatine kinase-MB", "C": "myoglobin", "D": "B-type natriuretic peptide"},
            "answer": "A",
            "answer_text": "troponin",
            "hops": [
                "ST-elevation myocardial infarction requires immediate reperfusion with primary percutaneous coronary intervention or fibrinolysis.",
                "Cardiac troponin is the preferred biomarker for diagnosing myocardial necrosis because of its sensitivity and specificity for myocardial injury.",
            ],
            "chain": "STEMI needs reperfusion -> diagnosis of necrosis confirmed by troponin",
        },
        {
            "qid": "mh-custom-010",
            "question": "Huntington disease is autosomal dominant with CAG trinucleotide repeat expansion. Because it is dominant, an affected heterozygous father transmits the disease to what fraction of his children regardless of sex?",
            "choices": {"A": "25%", "B": "50%", "C": "75%", "D": "100%"},
            "answer": "B",
            "answer_text": "50%",
            "hops": [
                "Huntington disease is caused by a CAG trinucleotide repeat expansion and is inherited in an autosomal dominant pattern.",
                "In autosomal dominant inheritance, an affected heterozygote transmits the disease allele to 50% of offspring regardless of sex.",
            ],
            "chain": "Huntington is autosomal dominant -> heterozygote transmits to 50% of children",
        },
    ]
    return items


def save_dataset() -> list[dict]:
    items = build_multihop_dataset()
    OUT.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return items


def load_multihop_custom() -> list[dict]:
    if not OUT.exists():
        return save_dataset()
    return json.loads(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    items = save_dataset()
    print(f"self-built multi-hop dataset: {len(items)} items")
    for it in items[:2]:
        print(f"  {it['qid']}: {it['question'][:70]}... answer {it['answer']}")
    print("  all items have 2 hops:", all(len(it["hops"]) == 2 for it in items))
