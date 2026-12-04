from benchmark.pace_research.clinical_qualifier_audit import audit_answer


def test_flags_known_high_risk_qualifier_drift():
    result = audit_answer(
        "AEDF 是缺血性流速异常；UA-PI 是阻力指数；下降≥2个四分位，需紧急转诊。",
        "Absent end-diastolic flow (AEDF). Umbilical artery pulsatility index (UA-PI) > 95th centile.\n"
        "A drop of more than 2 quartiles is observed.",
    )
    rules = {item["rule"] for item in result["findings"]}
    assert {"aefd_mistranslation", "pi_ri_confusion", "strict_inequality_drift",
            "unsupported_urgent_action"} <= rules


def test_clean_answer_has_no_known_drift_pattern():
    result = audit_answer(
        "脐动脉舒张末期血流缺失；UA-PI 为搏动指数；下降超过2个四分位。",
        "Absent end-diastolic flow (AEDF). Umbilical artery pulsatility index (UA-PI).\n"
        "A drop of more than 2 quartiles.",
    )
    assert result["status"] == "no_known_drift_pattern"


def test_number_absence_is_a_review_signal_only():
    result = audit_answer("DVP 为 99 cm。", "DVP should be assessed.")
    assert result["status"] == "review_required"
    assert any(x["rule"] == "number_absent_from_context" for x in result["findings"])


def test_flags_one_sided_early_late_table_answer():
    result = audit_answer(
        "早发型 FGR 的条件是 AC/EFW < 第3百分位。",
        "Early FGR: AC/EFW < 3rd centile. Late FGR: at least two out of three criteria.",
    )
    assert any(x["rule"] == "table_branch_omission" for x in result["findings"])


def test_inclusive_week_boundary_against_cited_strict_source():
    context = ('[E6] (source: guideline) HC may be used after 14 weeks.\n\n'
               '[E9] (source: twins) At or beyond 14 weeks use the larger twin.')
    answer = 'At or after **14 weeks**, use HC. [E6]'
    result = audit_answer(answer, context)
    assert any(row['rule'] == 'gestational_boundary_drift' for row in result['findings'])
    twin = audit_answer('At or beyond 14 weeks use the larger twin. [E9]', context)
    assert not any(row['rule'] == 'gestational_boundary_drift' for row in twin['findings'])
    rejected_wording = audit_answer('The source says after 14 weeks, not “at or after 14 weeks.” [E6]', context)
    assert not any(row['rule'] == 'gestational_boundary_drift' for row in rejected_wording['findings'])
    uncited = audit_answer('At or after 14 weeks, use HC.', context)
    assert not any(row['rule'] == 'gestational_boundary_drift' for row in uncited['findings'])


def test_ordered_list_indices_are_not_reported_as_missing_clinical_numbers():
    result = audit_answer('8. Cardiac axis should be assessed.', '[E1] Assess the fetal cardiac axis.')
    assert not any(row['rule'] == 'number_absent_from_context' for row in result['findings'])


def test_flags_normal_spine_exclusion_of_open_spina_bifida():
    result = audit_answer(
        '脊柱正常，因此可排除开放性脊柱裂。',
        '[E4] Cerebellar abnormality and an obliterated cisterna magna are associated with open spina bifida and Chiari-II malformation.',
    )
    assert any(row['rule'] == 'normal_spine_exclusion_conflict' for row in result['findings'])
