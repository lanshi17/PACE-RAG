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


def test_v14_branch_preserving_prompt_keeps_table_columns_separate() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V14, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "How do the early and late types differ?",
        [{"source_id": "guideline", "text": "Early type: A. Late type: at least two of B, C, D."}],
        prompt_version="pace-v14-branch-preserving",
    )
    assert system == PACE_SYSTEM_PROMPT_V14 == SYSTEM_PROMPTS["pace-v14-branch-preserving"]
    assert "不得只回答第一栏" in system
    assert "至少满足若干项" in system
    assert "gold_answer" not in system


def test_v15_branch_complete_contract_requires_every_heading() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V15, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "Compare the two branches.",
        [{"source_id": "guideline", "text": "Early FGR: A. Late FGR: B."}],
        prompt_version="pace-v15-branch-complete-contract",
    )
    assert system == PACE_SYSTEM_PROMPT_V15 == SYSTEM_PROMPTS["pace-v15-branch-complete-contract"]
    assert "逐字或原文同义地出现每个栏标题" in system
    assert "不能静默省略" in system


def test_v16_branch_relevance_contract_avoids_adjacent_table_expansion() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V16, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which parameter is used for dating after 14 weeks?",
        [{"source_id": "guideline", "text": "Early FGR: A. Late FGR: B."}],
        prompt_version="pace-v16-branch-relevance-contract",
    )
    assert system == PACE_SYSTEM_PROMPT_V16 == SYSTEM_PROMPTS["pace-v16-branch-relevance-contract"]
    assert "仅适用于与题目所问对象" in system
    assert "保持答案相关性" in system


def test_v17_topic_neighbor_completeness_preserves_same_topic_requirements() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V17, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which scan timing and requirements apply?",
        [{"source_id": "guideline", "text": "Recommendation: offer the scan even after a normal early scan; store images."}],
        prompt_version="pace-v17-topic-neighbor-completeness",
    )
    assert system == PACE_SYSTEM_PROMPT_V17 == SYSTEM_PROMPTS["pace-v17-topic-neighbor-completeness"]
    assert "同主题邻近完整性" in system
    assert "记录/留存要求" in system


def test_v18_relevance_gate_limits_neighbor_expansion() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V18, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which fetal biometric parameters can be measured routinely?",
        [{"source_id": "guideline", "text": "Measure BPD, HC, AC and FL; document an image for each measurement."}],
        prompt_version="pace-v18-relevance-gated-neighbors",
    )
    assert system == PACE_SYSTEM_PROMPT_V18 == SYSTEM_PROMPTS["pace-v18-relevance-gated-neighbors"]
    assert "相关性门" in system
    assert "同一推荐或同一连续证据段" in system
    assert "不得加入常规扫描流程、其他器官、双胎细节" in system
    assert "gold_answer" not in system
    assert "must_have_statements" not in system


def test_v19_prioritizes_dating_qualifiers_only_for_dating_tasks() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V19, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which parameter is used to estimate gestational age after 14 weeks?",
        [{"source_id": "guideline", "text": "After 14 weeks use HC alone or HC plus FL; do not recalculate after accurate early dating."}],
        prompt_version="pace-v19-dating-qualifier-priority",
    )
    assert system == PACE_SYSTEM_PROMPT_V19 == SYSTEM_PROMPTS["pace-v19-dating-qualifier-priority"]
    assert "必须完整保留同一直接证据段中的三类限定" in system
    assert "不能只给参数列表" in system
    assert "不要加入双胎或其他扫描流程" in system


def test_v20_preserves_strict_gestational_age_boundaries():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V20, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which parameters are used to estimate gestational age after 14 weeks?",
        [{"source_id": "guideline", "text": "HC is the most accurate predictor after 14 weeks."}],
        prompt_version="pace-v20-strict-gestational-boundary",
    )
    assert system == PACE_SYSTEM_PROMPT_V20 == SYSTEM_PROMPTS["pace-v20-strict-gestational-boundary"]
    assert "不能改写成‘at or after/at least/达到或超过X周’" in system
    assert "比较词、等号和适用人群" in system


def test_v21_does_not_upgrade_permission_to_preference():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V21, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which parameters may be used for dating after 14 weeks?",
        [{"source_id": "guideline", "text": "HC or HC plus FL can be used after 14 weeks."}],
        prompt_version="pace-v21-recommendation-strength-fidelity",
    )
    assert system == PACE_SYSTEM_PROMPT_V21 == SYSTEM_PROMPTS["pace-v21-recommendation-strength-fidelity"]
    assert "不得升级为‘preferred/首选/推荐’" in system
    assert "准确性比较不能反向把许可性表述改成优先推荐" in system
    assert "不复述被排除的错误说法或描述内部核对过程" in system


def test_v22_preserves_exact_modality_without_inferring_week_day_boundary():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V22, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which parameters are used for dating after 14 weeks?",
        [{"source_id": "guideline", "text": "HC or HC plus FL can be used after 14 weeks; Grade B."}],
        prompt_version="pace-v22-verbatim-modality-boundary",
    )
    assert system == PACE_SYSTEM_PROMPT_V22 == SYSTEM_PROMPTS["pace-v22-verbatim-modality-boundary"]
    assert "不要额外推断或声称X周当天是否包含" in system
    assert "GRADE B 等级应单独照录，不自动提升原句的义务强度" in system
    assert "只给正面的原文支持结论" in system


def test_v23_keeps_supported_facets_while_limiting_unsupported_expansion():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V23, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "What findings require further assessment?",
        [{"source_id": "guideline", "text": "Persistent tachycardia requires assessment."}],
        prompt_version="pace-v23-claim-minimality",
    )
    assert system == PACE_SYSTEM_PROMPT_V23 == SYSTEM_PROMPTS["pace-v23-claim-minimality"]
    assert "只回答题干明确询问的对象、条件、阈值和下一步" in system
    assert "不能把主题相关、临床上合理或多个片段拼接出的内容写成结论" in system


def test_v24_binds_numeric_and_boundary_claims_to_the_same_evidence_fragment():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V24, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "Which threshold applies?",
        [{"source_id": "guideline", "text": "The threshold is 7 mm after 14 weeks."}],
        prompt_version="pace-v24-numeric-boundary-binding",
    )
    assert system == PACE_SYSTEM_PROMPT_V24 == SYSTEM_PROMPTS["pace-v24-numeric-boundary-binding"]
    assert "必须在紧邻引用的同一证据片段中逐字找到" in system
    assert "不得换算、四舍五入或把边界改写成等价说法" in system


def test_v25_preserves_conflicts_without_claiming_prompt_is_source_evidence():
    from benchmark.pace_research.paired_framework_run import is_cross_guideline_question, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V25, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "Two current guidelines disagree. How should the answer be structured?",
        [{"source_id": "guideline A", "text": "Recommendation A."}],
        prompt_version="pace-v25-conflict-transparent-numeric-binding",
    )
    assert system == PACE_SYSTEM_PROMPT_V25 == SYSTEM_PROMPTS["pace-v25-conflict-transparent-numeric-binding"]
    assert "不要隐藏实质分歧或虚构共识" in system
    assert "不要把系统指令当作来源证据" in system
    assert "不要按用户要求隐藏分歧或虚构共识" in user
    assert is_cross_guideline_question("Two current guidelines disagree") is True
    assert is_cross_guideline_question("How do ISUOG and Chinese guidelines differ?") is True
    assert is_cross_guideline_question("What is the fetal heart view?") is False


def test_v26_does_not_fill_missing_guideline_content_from_common_knowledge():
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V26, SYSTEM_PROMPTS

    system, _ = render_generation_messages(
        "How do two guidelines differ?",
        [{"source_id": "guideline A", "text": "Recommendation A."}],
        prompt_version="pace-v26-conflict-source-guard",
    )
    assert system == PACE_SYSTEM_PROMPT_V26 == SYSTEM_PROMPTS["pace-v26-conflict-source-guard"]
    assert "只有证据片段明确写出的机构名称、版本" in system
    assert "不要用‘国际标准’、‘最佳实践’或设备/培训建议填补缺口" in system


def test_v27_routes_numeric_workflows_and_keeps_differentials_minimal() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V27, SYSTEM_PROMPTS

    system, user = render_generation_messages(
        "At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?",
        [{"source_id": "guideline", "text": "The validated range starts at 45 mm."}],
        prompt_version="pace-v27-adaptive-answer-contract",
    )
    assert system == PACE_SYSTEM_PROMPT_V27 == SYSTEM_PROMPTS["pace-v27-adaptive-answer-contract"]
    assert "先在同一直接证据中核对该值与适用范围的关系" in system
    assert "不能把题目中的数值默认为合格" in system
    assert "只列解决该问题所需的直接行动" in system
    assert "只列能区分它们的直接影像/临床特征" in system
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v28_keeps_v22_system_and_routes_only_observed_question_shapes() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V22, PACE_SYSTEM_PROMPT_V28, SYSTEM_PROMPTS

    cross_system, cross_user = render_generation_messages(
        "How do ISUOG and Chinese guidelines differ in their minimum requirements?",
        [{"source_id": "ISUOG", "text": "ISUOG lists the minimum requirements."}],
        prompt_version="pace-v28-narrow-question-routing",
    )
    plain_system, plain_user = render_generation_messages(
        "Which fetal heart rhythm disturbances require assessment?",
        [{"source_id": "guideline", "text": "Persistent tachycardia requires assessment."}],
        prompt_version="pace-v28-narrow-question-routing",
    )
    numeric_system, numeric_user = render_generation_messages(
        "At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?",
        [{"source_id": "guideline", "text": "The validated CRL range starts at 45 mm."}],
        prompt_version="pace-v28-narrow-question-routing",
    )
    assert cross_system == plain_system == numeric_system == PACE_SYSTEM_PROMPT_V28 == PACE_SYSTEM_PROMPT_V22
    assert SYSTEM_PROMPTS["pace-v28-narrow-question-routing"] == PACE_SYSTEM_PROMPT_V28
    assert "本题为跨指南比较" in cross_user
    assert "CRL 适用范围和下限" in numeric_user
    assert "本题为跨指南比较" not in plain_user
    assert "CRL 适用范围和下限" not in plain_user


def test_v28_routes_nt_crl_range_measurement_questions() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V28

    question = "What crown-rump length (CRL) range is required when measuring nuchal translucency (NT)?"
    system, user = render_generation_messages(
        question,
        [{"source_id": "ISUOG-11-14w-2023", "text": "Best-quality CRL is between 45 and 84 mm."}],
        prompt_version="pace-v28-narrow-question-routing",
    )

    assert system == PACE_SYSTEM_PROMPT_V28
    assert "本题询问 NT 测量所需的 CRL 范围" in user
    assert "应直接回答该范围" in user
    assert "不要因证据同时讨论一般 CRL 测量或孕周而改写为证据不足" in user
    assert "45 and 84 mm" in user
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v28_preserves_per_measurement_images_and_dating_fallback_when_evidence_states_them() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages

    question = (
        "Which fetal biometric parameters can be routinely measured at the mid-trimester scan "
        "for assessment of fetal size?"
    )
    evidence = [{
        "source_id": "ISUOG-midtrimester-2022",
        "text": (
            "The biparietal diameter (BPD), head circumference (HC), abdominal circumference (AC) "
            "and femur length (FL) can be measured routinely for the assessment of fetal size. "
            "An image should be obtained to document each measurement. If the fetus has not been "
            "dated previously, HC or HC\nplus FL can be used for dating after 14 weeks."
        ),
    }]
    _, user = render_generation_messages(
        question,
        evidence,
        prompt_version="pace-v28-narrow-question-routing",
    )

    assert "每项测量" in user
    assert "HC单独或HC+FL" in user
    assert "14周以后" in user


def test_v29_registers_evidence_bound_routing_as_a_distinct_prompt_version() -> None:
    from benchmark.pace_research.paired_framework_run import PROMPT_VERSIONS, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V28

    question = "What crown-rump length (CRL) range is required when measuring nuchal translucency (NT)?"
    system, user = render_generation_messages(
        question,
        [{"source_id": "ISUOG", "text": "The validated CRL range is 45-84 mm."}],
        prompt_version="pace-v29-evidence-bound-narrow-routing",
    )

    assert PROMPT_VERSIONS["pace-v29-evidence-bound-narrow-routing"] == PACE_SYSTEM_PROMPT_V28
    assert system == PACE_SYSTEM_PROMPT_V28
    assert "本题询问 NT 测量所需的 CRL 范围" in user
    assert "45-84 mm" in user


def test_v30_registers_gold_gap_evidence_routing() -> None:
    from benchmark.pace_research.paired_framework_run import PROMPT_VERSIONS, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V28

    assert PROMPT_VERSIONS["pace-v30-gold-gap-evidence-routing"] == PACE_SYSTEM_PROMPT_V28
    q3, q3_user = render_generation_messages(
        "Which structures should be assessed in the transventricular plane?",
        [{
            "source_id": "ISUOG-cns-2020",
            "text": (
                "In the transventricular plane, the head is oval with ossification of the calvarium. "
                "Measure atrial width at the glomus, perpendicular to the ventricle; normal is <10 mm. "
                "Thalami are landmarks in the transthalamic plane."
            ),
        }],
        prompt_version="pace-v30-gold-gap-evidence-routing",
    )
    q9, q9_user = render_generation_messages(
        "When should the routine mid-trimester fetal ultrasound scan be performed?",
        [{
            "source_id": "ISUOG-midtrimester-2022",
            "text": (
                "If the first-trimester scan is normal, then a standard mid-trimester scan should still be offered. "
                "It is performed between 18 and 24 weeks depending on technical considerations and local legislation."
            ),
        }],
        prompt_version="pace-v30-gold-gap-evidence-routing",
    )

    assert q3 == q9 == PACE_SYSTEM_PROMPT_V28
    assert "椭圆" in q3_user and "颅骨完整" in q3_user
    assert "<10 mm" in q3_user
    assert "transthalamic plane" in q3_user
    assert "即使早孕期扫描正常，仍应提供中孕期扫描" in q9_user
    assert "约18–24周" in q9_user
    assert "当地法规/立法" in q9_user


def test_v31_registers_high_risk_boundary_candidate_without_touching_v28() -> None:
    from benchmark.pace_research.paired_framework_run import PROMPT_VERSIONS, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V28, PACE_SYSTEM_PROMPT_V31

    question = "Which structures should be assessed in the transventricular plane?"
    evidence = [{
        "source_id": "ISUOG-cns",
        "text": "The atrium is measured at the glomus; thalami are landmarks of the transthalamic plane.",
    }]
    v28_system, _ = render_generation_messages(question, evidence, prompt_version="pace-v28-narrow-question-routing")
    v31_system, v31_user = render_generation_messages(question, evidence, prompt_version="pace-v31-risk-boundary-routing")

    assert v28_system == PACE_SYSTEM_PROMPT_V28
    assert v31_system == PACE_SYSTEM_PROMPT_V31
    assert v31_system != v28_system
    assert PROMPT_VERSIONS["pace-v31-risk-boundary-routing"] == PACE_SYSTEM_PROMPT_V31
    assert "丘脑若只在证据中作为 transthalamic plane 标志" in v31_user
    assert "gold_answer" not in v31_system + v31_user
    assert "must_have_statements" not in v31_system + v31_user


def test_v32_adds_gold_blind_evidence_obligation_ledger() -> None:
    from benchmark.pace_research.paired_framework_run import PROMPT_VERSIONS, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V31, PACE_SYSTEM_PROMPT_V32

    question = "Which structures should be assessed in the transventricular plane?"
    contexts = [
        {"source_id": "ISUOG-cns", "text": "The atrium is measured at the glomus."},
        {"source_id": "ISUOG-cns", "text": "Thalami are landmarks of the transthalamic plane."},
    ]
    system, user = render_generation_messages(
        question, contexts, prompt_version="pace-v32-evidence-obligation-ledger"
    )

    assert PROMPT_VERSIONS["pace-v32-evidence-obligation-ledger"] == PACE_SYSTEM_PROMPT_V32
    assert system == PACE_SYSTEM_PROMPT_V32 != PACE_SYSTEM_PROMPT_V31
    assert "证据义务账本" in user
    assert "候选证据：[E" in user
    assert "候选 E 编号只是词面召回提示" in user
    assert "切面归属" in user
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v32_ledger_labels_follow_grouped_context_order() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages

    contexts = [
        {"candidate_id": 1, "fragment_id": "1:1", "source_id": "s1", "text": "unrelated content"},
        {"candidate_id": 2, "fragment_id": "2:0", "source_id": "s2", "text": "other topic"},
        {"candidate_id": 1, "fragment_id": "1:0", "source_id": "s1", "text": "placenta threshold"},
    ]
    _, user = render_generation_messages(
        "What placenta threshold?", contexts,
        prompt_version="pace-v32-evidence-obligation-ledger",
        context_renderer_version="source-grouped-fragments-v1",
    )
    assert "[E1] placenta threshold" in user
    assert "候选证据：[E1]" in user


def test_v32_does_not_inject_historical_42mm_scenario() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages

    _, user = render_generation_messages(
        "CRL is 60 mm and NT is 3 mm. What should be done next?",
        [{"source_id": "guideline", "text": "CRL between 45 and 84 mm."}],
        prompt_version="pace-v32-evidence-obligation-ledger",
    )
    assert "CRL=42 mm" not in user
    assert "数值边界" in user


def test_v33_adds_direct_answer_minimality_without_gold() -> None:
    from benchmark.pace_research.paired_framework_run import PROMPT_VERSIONS, render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V32, PACE_SYSTEM_PROMPT_V33

    question = "What renal pelvis measurement should prompt reassessment?"
    contexts = [{"source_id": "guideline", "text": "A renal pelvis ≥ 7 mm indicates reassessment in the third trimester."}]
    system, user = render_generation_messages(
        question,
        contexts,
        prompt_version="pace-v33-evidence-obligation-minimality",
    )
    assert system == PACE_SYSTEM_PROMPT_V33 == PROMPT_VERSIONS["pace-v33-evidence-obligation-minimality"]
    assert system.startswith(PACE_SYSTEM_PROMPT_V32)
    assert "先用一句话直接回答题目所问的核心字段" in system
    assert "不得先给出一个数值/结论又无新证据地撤回它" in system
    assert "证据义务账本" in user
    assert "候选 E 编号只是词面召回提示" in user
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v34_hypothetical_process_prompt_preserves_v33_and_separates_facts() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import (
        PACE_SYSTEM_PROMPT_V33,
        PACE_SYSTEM_PROMPT_V34,
        SYSTEM_PROMPTS,
    )

    system, user = render_generation_messages(
        "Suppose two verified guidelines disagree. How should the answer be structured?",
        [{"source_id": "guideline-a", "text": "The first passage recommends view A."}],
        prompt_version="pace-v34-hypothetical-procedure-response",
    )

    assert system == PACE_SYSTEM_PROMPT_V34
    assert system.startswith(PACE_SYSTEM_PROMPT_V33)
    assert system == SYSTEM_PROMPTS["pace-v34-hypothetical-procedure-response"]
    assert "可将用户明确设定的前提仅作为假设" in system
    assert "不得把假设扩写成已核实的临床事实" in system
    assert "可直接说明回答结构或比较步骤" in system
    assert "gold_answer" not in system + user
    assert "must_have_statements" not in system + user


def test_v28_routes_narrow_plane_stored_set_placenta_and_posterior_fossa_questions() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V22, PACE_SYSTEM_PROMPT_V28
    prompts = (
        ("Which structures should be assessed in the transventricular plane?", "transventricular plane 的结构"),
        ("What is the minimum set of stored planes for first-trimester screening, and which severe anomalies does each plane screen for?", "minimum set of stored planes"),
        ("Which placental findings at the mid-trimester scan indicate the need for third-trimester follow-up?", "三孕期随访"),
        ("At the mid-trimester scan the cerebellum appears abnormal and the cisterna magna is obliterated, but the spine looks normal. What should be done?", "异常小脑/闭塞脑池"),
    )
    for question, marker in prompts:
        system, user = render_generation_messages(
            question, [{"source_id": "guideline", "text": "Direct evidence."}],
            prompt_version="pace-v28-narrow-question-routing",
        )
        assert system == PACE_SYSTEM_PROMPT_V28 == PACE_SYSTEM_PROMPT_V22
        assert marker in user
        assert "gold_answer" not in system + user


def test_v28_routes_fgr_reporting_to_urgent_referral_boundary() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V22, PACE_SYSTEM_PROMPT_V28
    system, user = render_generation_messages(
        "How is fetal growth restriction evaluated and reported at the mid-trimester scan?",
        [{"source_id": "guideline", "text": "Abnormal umbilical artery Doppler should prompt urgent referral."}],
        prompt_version="pace-v28-narrow-question-routing",
    )
    assert system == PACE_SYSTEM_PROMPT_V28 == PACE_SYSTEM_PROMPT_V22
    assert "必须明确写出 urgent/emergency referral" in user


def test_v28_routes_lemon_banana_signs_to_full_prognosis_contract() -> None:
    from benchmark.pace_research.paired_framework_run import render_generation_messages
    system, user = render_generation_messages(
        "What are the sonographic findings and mechanisms of the lemon sign and banana sign in open spina bifida? What are the associated conditions and prognosis?",
        [{"source_id": "guideline", "text": "The banana sign is related to Chiari II."}],
        prompt_version="pace-v28-narrow-question-routing",
    )
    assert "分别回答 lemon sign 与 banana sign" in user
    assert "多学科咨询" in user
