from __future__ import annotations

from benchmark.pace_research.diag02b_offline import _build_context


def test_legacy_prompt_rebuild_preserves_all_fixed_eval04_message_hashes() -> None:
    context = _build_context()
    hash_fields = (
        "system_prompt_sha256",
        "user_prompt_sha256",
        "evidence_block_sha256",
        "messages_sha256",
    )
    mismatches = []
    n_units = 0
    for question_id, question in context["questions"].items():
        for arm, rebuilt in question["arms"].items():
            n_units += 1
            saved = context["units"][(question_id, arm)]["package"]
            if rebuilt["package"].system_prompt_version != "pace-v1":
                mismatches.append((question_id, arm, "system_prompt_version"))
            for field in hash_fields:
                if rebuilt["pkg"].get(field) != saved.get(field):
                    mismatches.append((question_id, arm, field))

    assert n_units == 30
    assert mismatches == []


def test_v7_candidate_preserves_evidence_relations_and_is_gold_blind() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT, PACE_SYSTEM_PROMPT_V2, PACE_SYSTEM_PROMPT_V4, PACE_SYSTEM_PROMPT_V7, SYSTEM_PROMPTS

    question = 'What should the examination show?'
    evidence = [{'source_id': 'guideline', 'text': 'A clearly visible intact skin line.'}]
    system, user = render_generation_messages(question, evidence, prompt_version='pace-v7-evidence-detail-fidelity')
    assert system == PACE_SYSTEM_PROMPT_V7 == SYSTEM_PROMPTS['pace-v7-evidence-detail-fidelity']
    assert system.startswith(PACE_SYSTEM_PROMPT_V4)
    assert '不代表它们适用于同一平面、对象或条件' in system
    assert '证据只支持部分内容时' in system
    assert 'A clearly visible intact skin line.' in user
    assert question in user
    assert 'must_have_statements' not in system + user
    assert 'gold_answer' not in system + user
    assert PACE_SYSTEM_PROMPT == PACE_SYSTEM_PROMPT_V2


def test_v8_candidate_preserves_anatomical_terms_and_plane_assignments_without_gold():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V8, SYSTEM_PROMPTS

    system,user=render_generation_messages(
        'Which structures belong to the transventricular plane?',
        [{'source_id':'ISUOG','text':'The thalamus is assessed in the transthalamic plane.'}],
        prompt_version='pace-v8-anatomical-term-plane-fidelity')
    assert system==PACE_SYSTEM_PROMPT_V8==SYSTEM_PROMPTS['pace-v8-anatomical-term-plane-fidelity']
    assert '只有原文明确把两个名称定义为同一结构时才可互换' in system
    assert '才把它列为该项的标准内容' in system
    assert '不因相关片段而增加额外结构' in system
    assert 'thalamus is assessed in the transthalamic plane' in user
    assert 'must_have_statements' not in system+user and 'gold_answer' not in system+user


def test_v9_candidate_withholds_cross_source_comparison_when_one_side_is_absent():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import (
        PACE_SYSTEM_PROMPT,
        PACE_SYSTEM_PROMPT_V2,
        PACE_SYSTEM_PROMPT_V4,
        PACE_SYSTEM_PROMPT_V9,
        SYSTEM_PROMPTS,
    )

    system, user = render_generation_messages(
        "How do ISUOG and Chinese guidelines differ in their minimum requirements?",
        [{"source_id": "ISUOG-11-14w-2023", "text": "The minimum examination includes the following views."}],
        prompt_version="pace-v9-source-comparison-completeness",
    )
    assert system == PACE_SYSTEM_PROMPT_V9 == SYSTEM_PROMPTS["pace-v9-source-comparison-completeness"]
    assert system.startswith(PACE_SYSTEM_PROMPT_V4)
    assert "只有双方都有直接相关证据时，才描述差异、强弱或排序" in system
    assert "不得给出差异、严格程度或优先级结论" in system
    assert "ISUOG-11-14w-2023" in user
    assert "Chinese guidelines" in user
    assert "must_have_statements" not in system + user
    assert "gold_answer" not in system + user
    assert PACE_SYSTEM_PROMPT == PACE_SYSTEM_PROMPT_V2


def test_v10_candidate_does_not_turn_question_premises_into_evidence():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V10, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "The Chinese guideline is missing; state the exact difference.",
        [{"source_id": "ISUOG-11-14w-2023", "text": "ISUOG lists minimum requirements."}],
        prompt_version="pace-v10-source-premise-fidelity",
    )
    assert system == PACE_SYSTEM_PROMPT_V10 == SYSTEM_PROMPTS["pace-v10-source-premise-fidelity"]
    assert "问题中的前提、来源名称或用户要求不是证据" in system
    assert "不要把题干中的要求改写成该来源已经存在、已核实或必须执行的事实" in system
    assert "只回答证据直接支持的部分" in system
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_reme_plus_facet_contract_prompt_is_registered_without_gold() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_REME_PLUS, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "What is measured, and how is it applied?",
        [{"source_id": "guideline", "text": "The measurement is made in the long-axis plane."}],
        prompt_version="pace-reme-plus-facet-contract",
    )
    assert system == PACE_SYSTEM_PROMPT_REME_PLUS == SYSTEM_PROMPTS["pace-reme-plus-facet-contract"]
    assert "每个独立分面" in system
    assert "问题中的前提、来源名称或用户要求不是证据" in system
    assert "不得写‘需要核验’" in system
    assert "原子要求" in system
    assert "词面命中当作事实支持" in system
    assert "gold_answer" not in system + user


def test_compact_facet_contract_keeps_checklist_internal_and_is_gold_free() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V11, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "What should be documented about the fetal bladder?",
        [{"source_id": "guideline", "text": "The bladder is normally visible and measures less than 7 mm."}],
        prompt_version="pace-v11-compact-facet-contract",
    )
    assert system == PACE_SYSTEM_PROMPT_V11 == SYSTEM_PROMPTS["pace-v11-compact-facet-contract"]
    assert "只在内部使用" in system
    assert "最终答案不得输出清单" in system
    assert "保留原文中的对象、动作、时间窗、数值、单位" in system
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v12_atomic_coverage_prompt_preserves_qualifiers_without_repeated_framing() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V12, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "Which view and measurement threshold should be documented?",
        [{"source_id": "guideline", "text": "Measure in the mid-sagittal plane; the threshold is 10 mm."}],
        prompt_version="pace-v12-atomic-coverage-concise",
    )
    assert system == PACE_SYSTEM_PROMPT_V12 == SYSTEM_PROMPTS["pace-v12-atomic-coverage-concise"]
    assert "在内部列出问题明确要求的各项信息" in system
    assert "简洁只用于删除重复和无关背景，不能合并或省略" in system
    assert "时间窗、切面/体位、适用条件、否定项、例外" in system
    assert "若问题比较多个来源，分别核对每一方的原文" in system
    assert "不要输出内部清单、证据映射、重复题干或重复总结" in system
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user
