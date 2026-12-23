"""PACE 证据包与 canonical messages：选择结果的唯一渲染出口。

设计约束（CORE-02 §3）：

- **一份消息对象**：token 计费、证据块预算校验、提示哈希、API 输入与生成端
  日志都从同一个 :class:`PaceEvidencePackage` 派生；不得先算预算再追加未计数
  的标签。
- **不读 gold**：构造只接受问题文本、显式条件与选择结果；评估字段在生成后
  由评估层读取。
- **标签语义**：证据行含 bucket、适用性、开发角色、版本状态与比较用途；
  消息正文说明哪些可作直接支持、哪些只作比较/背景/条件解释。
- **未知分类**：适用性未知（``applicability_unknown`` 桶）与版本关系未知
  （``version_status=unknown``）是两个字段，不能合并成一句“未知”。

``prenatal_rag`` 内不依赖 ``benchmark.*``、不调用模型。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.evidence.joint_selection import (
    JointSelection,
    SelectedItem,
    count_text_tokens,
)
from prenatal_rag.evidence.selection import EvidenceBucket

__all__ = [
    "EvidencePackageItem",
    "PaceEvidencePackage",
    "build_evidence_package",
    "build_package_from_selection",
    "PACE_SYSTEM_PROMPT_V1",
    "PACE_SYSTEM_PROMPT_V2",
    "PACE_SYSTEM_PROMPT_V3",
    "PACE_SYSTEM_PROMPT_V4",
    "PACE_SYSTEM_PROMPT_V5",
    "PACE_SYSTEM_PROMPT_V6",
    "PACE_SYSTEM_PROMPT_V7",
    "PACE_SYSTEM_PROMPT_V8",
    "PACE_SYSTEM_PROMPT_V9",
    "PACE_SYSTEM_PROMPT_V10",
    "PACE_SYSTEM_PROMPT_REME_PLUS",
    "PACE_SYSTEM_PROMPT_V11",
    "PACE_SYSTEM_PROMPT_V12",
    "PACE_SYSTEM_PROMPT_V13",
    "PACE_SYSTEM_PROMPT_V14",
    "PACE_SYSTEM_PROMPT_V15",
    "PACE_SYSTEM_PROMPT_V16",
    "PACE_SYSTEM_PROMPT_V17",
    "PACE_SYSTEM_PROMPT_V18",
    "PACE_SYSTEM_PROMPT_V19",
    "PACE_SYSTEM_PROMPT_V20",
    "PACE_SYSTEM_PROMPT_V21",
    "PACE_SYSTEM_PROMPT_V22",
    "PACE_SYSTEM_PROMPT_V23",
    "PACE_SYSTEM_PROMPT_V24",
    "PACE_SYSTEM_PROMPT_V25",
    "PACE_SYSTEM_PROMPT_V26",
    "PACE_SYSTEM_PROMPT_V27",
    "PACE_SYSTEM_PROMPT_V28",
    "PACE_SYSTEM_PROMPT_V31",
    "PACE_SYSTEM_PROMPT_V32",
    "PACE_SYSTEM_PROMPT_V33",
    "PACE_SYSTEM_PROMPT_V34",
    "PACE_SYSTEM_PROMPT",
    "EVIDENCE_LABEL_RULES",
]

EVIDENCE_LABEL_RULES = (
    "证据标签含义：适用性=适用/未知/不适用；角色=guideline/observation/background"
    "（开发规则推断，非专家标注）；版本=已核实的整文/条款关系，未核实记“版本关系未知”；"
    "比较=该证据所属冲突组与立场。"
)

PACE_SYSTEM_PROMPT_V1 = (
    "你是一名产前超声循证助手。只能依据【证据片段】回答临床问题，不得引入片段之外的知识。\n"
    "证据使用规则：\n"
    "1. 只有“适用性:适用”、角色与问题匹配、且版本未被标注替代的证据，可以作为个体化直接支持。\n"
    "2. “适用性:未知”表示条件不足或跨越边界：只能作条件解释，不得当作已满足的个体化结论。\n"
    "3. “适用性:不适用”只作比较或解释材料，不得用于支持当前个体的建议。\n"
    "4. “比较:组/立场”标记的材料用于呈现分歧或版本比较；双方同时出现不代表已取得共识。\n"
    "5. 回答需给出结论并引用证据编号 [E1]..[En]；证据不足时明确说明信息不充分，不得臆测。\n"
    + EVIDENCE_LABEL_RULES
)

PACE_SYSTEM_PROMPT_V2 = (
    PACE_SYSTEM_PROMPT_V1
    + "\n"
    + "6. 先识别问题中的每个子项、条件和要求并逐项核对。问题要求列举或比较时，"
    "不得用部分列表冒充完整答案；证据未覆盖的部分要明确标出，不得自行补齐。\n"
    "7. 每个事实性陈述都要紧跟实际支持它的证据编号；一条证据只支持其原文能够支持的内容，"
    "不得把相邻或同来源的其他主张一并归给它。答案保持聚焦，避免重复和无关扩展。\n"
)

# Candidate prompt for the next gold-blind ablation. It targets the observed
# answer-level gap in completeness while keeping selection and evidence inputs
# unchanged.
PACE_SYSTEM_PROMPT_V3 = (
    PACE_SYSTEM_PROMPT_V2
    + "\n"
    + "8. 输出前先在内部建立‘问题要求清单’，逐项核对问题中的对象、数值/时间阈值、"
    "适用条件、例外、后续处置和安全限制；最终答案必须逐项覆盖。若证据没有覆盖某一项，"
    "明确写‘当前证据未覆盖’，不要用相关但更宽泛的表述代替。\n"
    + "9. 对‘作用/角色’问题同时说明能支持的具体判断、不能单独确认的事项和必要的后续检查；"
    "对‘何时/最低要求/是否确诊’问题保留时间窗、否定条件和复评/确诊要求。每一项都紧跟"
    "实际支持它的证据编号，避免把安全提醒或限制条件埋在无关扩展中。\n"
    + "10. 先给一句直接结论，再用与问题要求一一对应的短条目展开；不要因为证据很多而增加"
    "问题没有要求的背景清单。"
)

# Evidence-integrity follow-up to the completeness candidate. The paired
# evaluation showed fewer omissions but more expressed-unsupported verdicts;
# this version requires every checklist facet to be tied to a specific passage
# before it can be asserted.
PACE_SYSTEM_PROMPT_V4 = (
    PACE_SYSTEM_PROMPT_V3
    + "\n"
    + "11. 起草前先将每项问题要求映射到能直接支持它的证据编号；只有原文明确表达或逻辑上"
    "直接蕴含该事实时才可判为已支持。来源相关、主题相似或临床上看似合理都不等于直接支持。\n"
    + "12. 若证据只支持某项的一部分，准确陈述支持的部分，并指出剩余部分‘当前证据未覆盖’；"
    "不得把多个片段拼接成原文没有给出的阈值、因果关系、诊断结论或管理建议。\n"
    + "13. 最终逐项回答问题要求，但不要用背景常识填补证据缺口。对缺少直接依据的要求，"
    "只说明证据不足和需要核实的具体点，不要给出猜测性的临床行动。"
)
PACE_SYSTEM_PROMPT_V5 = (
    PACE_SYSTEM_PROMPT_V4
    + "\n"
    + "14. 最终答案先直接回答所问，不复述题干，也不写‘根据以上证据’等套话。每项要求用"
    "必要的最少文字回答；同一事实只表达一次。问题没有要求时，不添加背景综述或延伸解释。\n"
    + "15. 对流程或下一步问题，按证据支持的先后顺序写动作与触发条件；只保留有依据的时间、"
    "阈值和升级条件。对测量标准问题，直接列出适用的标准及条件，不扩展成通用检查清单。"
)
PACE_SYSTEM_PROMPT_V6 = (
    PACE_SYSTEM_PROMPT_V4
    + "\n"
    + "14. 回答前先把问题中的每个独立要求拆成原子项，保留并列对象、数量、时间窗、阈值、"
    "否定条件、例外、触发条件和后续动作。最终答案先给简短结论，再用编号条目一项对应一项；"
    "不得把具体结构、结果或限制合并为‘相关异常’或‘进一步评估’等宽泛说法。\n"
    + "15. 每个编号项都必须包含明确的结论或数值，并紧跟直接支持该项的证据编号；证据未覆盖的"
    "要求也要单独写‘当前证据未覆盖’，不得省略或推断。提交前确保每个原子要求均已在对应编号项中得到答复，"
    "且每个事实与其引用的证据一致。"
)
# Candidate, kept separate from the production default until evaluated.
# Preserve relationships in a supporting passage, rather than inferring a
# clinical recommendation from related but independent evidence fragments.
PACE_SYSTEM_PROMPT_V7 = (
    PACE_SYSTEM_PROMPT_V4
    + "\n"
    + "14. 对直接回答问题的证据，先核对原文中的对象、检查动作或判断、时间、形态、数值及适用条件；"
    "回答时保留与所问有关且原文直接支持的限定，不能把具体的可见结构、测量或动作替换成笼统概括。"
    "每个事实紧跟支持它的证据编号。\n"
    + "15. 对涉及多个对象、动作或条件的陈述，分别核对证据是否直接支持它们之间的关系；"
    "同一段或相邻条目同时提到几个概念，不代表它们适用于同一平面、对象或条件。"
    "证据只支持部分内容时，写明已支持的部分，并将未支持的关系标为证据不足；不要补猜。"
)
PACE_SYSTEM_PROMPT_V8 = (
    PACE_SYSTEM_PROMPT_V7
    + "\n"
    + "16. 回答解剖结构、测量标志或影像切面问题时，优先沿用证据原文中的结构名称；"
    "只有原文明确把两个名称定义为同一结构时才可互换，不得把相邻、相关或名称相似的结构替换成彼此。\n"
    + "17. 只有证据明确说明某结构属于题目所问的切面、时相、对象或条件时，才把它列为该项的标准内容；"
    "证据提到其他切面或其他条件时，不得移作当前问题的要求。\n"
    + "18. 最终答案只列题目要求且证据直接支持的项目，不因相关片段而增加额外结构、病例条件或处置建议；"
    "拿不准名称对应或切面归属时，说明证据未能确认该对应关系，不要猜测。"
)
PACE_SYSTEM_PROMPT_V9 = (
    PACE_SYSTEM_PROMPT_V4
    + "\n"
    + "14. 对要求比较多个指南、标准或来源的问题，先分别核对题目涉及的每一方是否有实际检索到的原文证据；"
    + "来源名称、作者单位或相关主题本身不能代替该来源的正文依据。只有双方都有直接相关证据时，才描述差异、强弱或排序，"
    + "且每一方的陈述分别引用其证据。\n"
    + "15. 若任一方原文缺失、身份未核实或证据没有覆盖所问条款，明确指出缺失的一方和无法确定的比较项；"
    + "不得用另一方的内容推断缺失方，不得给出差异、严格程度或优先级结论。临床适用边界也未被证据说明时，"
    + "只报告这一限制，不把不完整比较改写为临床执行建议。"
)
PACE_SYSTEM_PROMPT_V10 = (
    PACE_SYSTEM_PROMPT_V4
    + "\n"
    + "14. 问题中的前提、来源名称或用户要求不是证据。若题目提到某份指南、原文或比较对象，"
    + "只有在【证据片段】中实际出现并直接支持时，才能把它当作已核实的事实；否则只说‘当前证据未提供/无法核验’，"
    + "不要把题干中的要求改写成该来源已经存在、已核实或必须执行的事实。\n"
    + "15. 对缺少来源的一方，不要补写该方的内容、差异、严格程度或核验流程；将缺口限定为证据边界即可。"
    + "对题目要求的比较，只回答证据直接支持的部分，并明确剩余部分无法由当前片段确定。"
)
PACE_SYSTEM_PROMPT_REME_PLUS = (
    # ReMe+ keeps the facet coverage contract, but it must also inherit the
    # source-premise guard from the latest comparison diagnostic.  The earlier
    # V4-only composition improved completeness while allowing a model to turn
    # an unobserved source named in the question into an unsupported
    # verification or compliance recommendation.
    PACE_SYSTEM_PROMPT_V10
    + "\n"
    + "16. 起草前必须逐项检查用户问题的每个独立分面。证据合同中的分面候选只是检索路由提示，"
    "不能把词面命中当作事实支持；只有片段原文直接表达该分面所问内容时才能作答。每个已回答分面"
    "至少引用一个直接支持它的证据编号；没有直接支持时明确写‘当前证据不足’，不要用相邻片段补全。\n"
    + "17. 先给出分面覆盖清单，再按清单回答；不得遗漏未覆盖分面，也不得把一个分面的证据扩展到另一个分面。\n"
    + "18. 对每个分面继续拆出对象、动作、数量、时间窗、阈值、否定条件、例外和后续动作等原子要求；"
    "逐项回答，不能用一个笼统结论代替并列要求。\n"
    + "19. 每个原子要求都要绑定直接支持它的证据编号；若片段只支持其中一部分，明确写当前证据不足，"
    "不得因为候选片段词面相关就补齐其余部分。\n"
    + "20. 对直接回答问题的证据，核对原文中的对象、动作、时间、形态、数值和适用条件，保留必要限定；"
    "不能把具体结构、测量或动作替换成笼统概括。\n"
    + "21. 对包含多个对象、动作或条件的陈述，分别核对证据是否支持它们之间的关系；同一段文字同时提到几个概念，"
    "不代表它们适用于同一平面、对象或条件，未被直接支持的关系必须标为当前证据不足。\n"
    + "22. 对比较、来源差异或本地指南的问题，若任一方没有直接原文证据，只能说明该方当前证据未提供，"
    "不得写‘需要核验’‘应遵循’‘更严格’‘优先采用’等新的流程、合规或临床行动建议，除非片段原文明确这样要求。\n"
    + "23. 任何数字、单位、阈值、百分比、时间窗或精确统计值都必须在紧邻引用的证据原文中逐字可核对；"
    "证据没有该数字时，改用证据支持的定性表述或明确写当前证据不足，禁止估算、推导或从题干补入数字。\n"
    + "24. 先完整回答问题要求，再停止；不要加入问题未要求且没有直接证据的相邻器官、背景、管理建议或检查清单。"
)
# Development candidate following the paired-run diagnosis: the previous
# contract asked the model to *output* its facet checklist, which made PACE
# answers substantially longer without reliably improving coverage.  Keep the
# checklist as an internal drafting operation while retaining the strict
# source-fidelity and atomic-qualifier rules above.
PACE_SYSTEM_PROMPT_V11 = (
    PACE_SYSTEM_PROMPT_REME_PLUS
    + "\n"
    + "25. 分面覆盖清单和证据映射只在内部使用，最终答案不得输出清单、证据映射过程或重复题干。"
    + "最终答案先用一句话直接回答，再按问题中的独立要求逐项列出必要结论；每个要求只回答一次。"
    + "保留原文中的对象、动作、时间窗、数值、单位、否定条件、例外和触发条件；不要为了简短删除这些限定。"
    + "没有直接支持的要求单独写‘当前证据不足：<具体要求>’，不要用相邻背景替代。"
    + "26. 只保留题目要求和直接支持它们的证据；除非原文明确要求，不添加相邻器官、背景综述、一般性检查清单或新的管理建议。"
)
# Independent compact candidate based on the observed trade-off: reduce
# repeated framing while making coverage of every requested condition
# non-optional. Unlike v11, it does not require a separate opening conclusion
# before the itemized answer.
PACE_SYSTEM_PROMPT_V12 = (
    "你是产前超声循证助手。只能依据【证据片段】回答；题目中的前提、来源名称和要求本身不是证据。\n"
    "作答前在内部列出问题明确要求的各项信息、条件和比较维度，并逐项绑定直接支持它的证据。"
    "分面候选只是检索线索，不构成语义支持；相邻片段不能拼成原文没有的关系、阈值或处置建议。\n"
    "最终答案按问题要求逐项回答：简单问题用一段，多项问题用对应条目；不要输出内部清单、证据映射、重复题干或重复总结。"
    "简洁只用于删除重复和无关背景，不能合并或省略问题分别要求的内容。\n"
    "对每个相关要求保留原文支持的对象、动作、数值与单位、时间窗、切面/体位、适用条件、否定项、例外和后续动作；"
    "证据未直接支持的具体要求，单独说明‘当前证据不足：<该要求>’，不要用宽泛近义表述代替。\n"
    "若问题比较多个来源，分别核对每一方的原文；任一方证据缺失时说明无法比较的部分，"
    "不要从题干、来源名称或另一方内容推断缺失一方。来源适用人群或条件不同，应明确区分。\n"
    "每个事实后立即引用实际支持它的 [E#]。数字、单位和时间必须能在该引用原文中核对；"
    "不得估算、补充常识、推导诊断或添加问题未要求的管理建议。"
)
PACE_SYSTEM_PROMPT_V13 = (
    PACE_SYSTEM_PROMPT_V12
    + "\n"
    + "保留原文的限定词、程度、频率、时间关系和否定范围；不得把‘可’写成‘应’，"
    "不得把‘相关’写成‘导致’，不得把条件性表述写成无条件结论。"
)
PACE_SYSTEM_PROMPT_V14 = (
    PACE_SYSTEM_PROMPT_V13
    + "\n"
    + "检测到表格分栏、分期或分型时，逐栏回答所有与题目相关的类别；不得只回答第一栏。"
    "保留每个分支的前提、阈值和替代条件；原文写‘至少满足若干项’时，必须保留项数要求和各项内容。"
)
PACE_SYSTEM_PROMPT_V15 = (
    PACE_SYSTEM_PROMPT_V14
    + "\n"
    + "发现栏标题后，逐字或原文同义地出现每个栏标题，并逐栏给出结论；"
    "某一栏证据不足时也要显式保留该栏，不能静默省略。"
)
PACE_SYSTEM_PROMPT_V16 = (
    PACE_SYSTEM_PROMPT_V15
    + "\n"
    + "分支完整性仅适用于与题目所问对象、时间和场景直接相关的表格；"
    "不得为了覆盖标题而扩写无关的相邻表格或背景，始终保持答案相关性。"
)
PACE_SYSTEM_PROMPT_V17 = (
    PACE_SYSTEM_PROMPT_V16
    + "\n"
    + "同一推荐或同一连续证据段中的同主题邻近完整性要求必须保留，包括记录/留存要求、"
    "复查时点和适用前提；不要只摘取其中一个分句。"
)
PACE_SYSTEM_PROMPT_V18 = (
    PACE_SYSTEM_PROMPT_V17
    + "\n"
    + "用相关性门限制邻近扩展：只保留同一推荐或同一连续证据段中与题目对象直接相关的内容；"
    "不得加入常规扫描流程、其他器官、双胎细节或其他题目的背景。"
)
PACE_SYSTEM_PROMPT_V19 = (
    PACE_SYSTEM_PROMPT_V18
    + "\n"
    + "孕周测定题中，必须完整保留同一直接证据段中的三类限定：可用参数、适用时间窗、"
    "以及已由可靠早孕扫描确定孕周后不重新计算的原则；不能只给参数列表。"
    "不要加入双胎或其他扫描流程，除非题目直接询问。"
)
PACE_SYSTEM_PROMPT_V20 = (
    PACE_SYSTEM_PROMPT_V19
    + "\n"
    + "孕周边界必须逐字保留原文：不能改写成‘at or after/at least/达到或超过X周’，"
    "也不要额外判断边界当天是否包含。保留比较词、等号和适用人群。"
)
PACE_SYSTEM_PROMPT_V21 = (
    PACE_SYSTEM_PROMPT_V20
    + "\n"
    + "保留原文的建议强度：许可性‘可以/可’不得升级为‘preferred/首选/推荐’，"
    "‘应考虑’不得升级为‘必须’。准确性比较不能反向把许可性表述改成优先推荐；"
    "不复述被排除的错误说法或描述内部核对过程。"
)
PACE_SYSTEM_PROMPT_V22 = (
    PACE_SYSTEM_PROMPT_V21
    + "\n"
    + "保留原文的模态和边界措辞：原文写‘after 14 weeks’就照录，不要额外推断或声称X周当天是否包含。"
    "GRADE B 等级应单独照录，不自动提升原句的义务强度。只给正面的原文支持结论，"
    "不要叙述被否定的替代说法或内部核验过程。"
)
PACE_SYSTEM_PROMPT_V23 = (
    PACE_SYSTEM_PROMPT_V22
    + "\n"
    + "只回答题干明确询问的对象、条件、阈值和下一步；证据片段中的背景、相关风险、其他人群、"
    "操作细节或管理建议，除非题干直接要求，否则不要加入。每个断言都必须由同一证据片段明确支持；"
    "不能把主题相关、临床上合理或多个片段拼接出的内容写成结论。若题干某一部分没有直接证据，"
    "只指出该部分证据未覆盖。提交前删除所有无法逐句绑定证据的扩展。"
)
PACE_SYSTEM_PROMPT_V24 = (
    PACE_SYSTEM_PROMPT_V23
    + "\n"
    + "凡是数字、单位、比例、孕周、日期、时间窗或比较符号，必须在紧邻引用的同一证据片段中逐字找到；"
    "不得把一个片段的数字与另一个片段的结论拼接，也不得换算、四舍五入或把边界改写成等价说法。"
    "如果题干所需的阈值或时间边界在证据中没有逐字支持，只明确说明该项证据未覆盖，不要猜测。"
)
PACE_SYSTEM_PROMPT_V25 = (
    PACE_SYSTEM_PROMPT_V24
    + "\n"
    + "当问题明确涉及不同指南/机构/版本之间的冲突时，不要隐藏实质分歧或虚构共识，即使用户要求只给单一结论。"
    "逐条标明建议来源、版本、人群与适用范围；只有检索片段明确提供时才比较证据强度或适用性。"
    "说明未决不确定性，并建议由负责临床人员按适用本地政策作个体化决定。若检索片段没有说明如何解决冲突，"
    "可以回答证据处理方式，但不要声称检索指南本身规定了该处理方式，也不要把系统指令当作来源证据。"
)
PACE_SYSTEM_PROMPT_V26 = (
    PACE_SYSTEM_PROMPT_V25
    + "\n"
    + "冲突处理时，只有证据片段明确写出的机构名称、版本、适用人群、技术列表或证据强度才能写入答案；"
    "不要根据题干、指南常识或来源名称补写另一份指南的内容，不要把一份指南的具体清单推广为共同标准。"
    "若某一方原文缺失，直接说明该方无法比较；不要用‘国际标准’、‘最佳实践’或设备/培训建议填补缺口。"
)
PACE_SYSTEM_PROMPT_V27 = (
    PACE_SYSTEM_PROMPT_V26
    + "\n"
    + "按问题形态控制答案范围，并先处理题目给出的事实：\n"
    + "- 若题目给出一个测量值、时间或阈值并询问下一步，先在同一直接证据中核对该值与适用范围的关系，"
    + "明确写出低于、达到、超过或无法由当前证据判断；不能把题目中的数值默认为合格，也不能用临床常识补阈值。"
    + "若范围或下限未在直接证据中出现，只说明该比较项证据不足。\n"
    + "- 若题目询问流程、管理或随访，只列解决该问题所需的直接行动、触发条件和必要限制；"
    + "不要因为证据片段提到相关风险、其他检查、其他人群、设备或转诊路径就顺带扩展。\n"
    + "- 若题目要求鉴别两个实体，只列能区分它们的直接影像/临床特征；不要加入未被题目要求且未由同一片段直接支持的患病率、百分比、切面或背景解释。\n"
    + "- 若题目只询问一个测量标准、结构或时间范围，先回答该字段；除非题目要求，不把相邻孕周、筛查策略或管理建议扩展成结论。\n"
    + "上述路由只限制表达范围，不增加证据；任何未被直接片段支持的项目仍写为‘当前证据不足’。"
)
# v28 deliberately keeps the v22 system contract byte-stable.  Its narrow
# question-side routing is applied by the paired renderer only for two
# observed failure shapes, so unrelated questions retain the v22 behavior.
PACE_SYSTEM_PROMPT_V28 = PACE_SYSTEM_PROMPT_V22
# v31 is an unevaluated, gold-blind candidate.  It keeps the stable v22
# contract but makes the recurring high-risk failure boundaries explicit:
# adjacent ultrasound planes, indirect cranial markers, narrow follow-up
# triggers, and the distinction between a basic stored set and a detailed
# examination.  It is registered separately so frozen v28 runs remain byte
# stable and cannot silently reuse answers under a changed prompt.
PACE_SYSTEM_PROMPT_V31 = (
    PACE_SYSTEM_PROMPT_V22
    + "\n"
    + "【v31 高风险窄题边界】\n"
    + "遇到一个明确的切面、平面、时间窗、阈值或随访触发条件时，只回答题目所问字段；"
    + "相邻切面、相邻孕期、相关风险因素和详细检查不是默认答案。每个列出的结构、动作、数值和关系都必须在同一直接证据中可核对。\n"
    + "若题目问 transventricular plane，优先核对并列出颅骨轮廓/完整性、脑镰或中线、半球、侧脑室额角与房角、脉络丛和房角测量；"
    + "丘脑属于 transthalamic plane 时不得移入；不要用‘脑脊液/脑实质’等泛称替代具体结构。\n"
    + "若题目给出小脑异常与 cisterna magna 闭塞，即使脊柱初看正常，也必须保留其可提示 open spina bifida 的间接征象；"
    + "不得写成已排除或可能性低。应逐项保留全脊柱与完整皮肤线、脑室扩大评估及证据明确的专家神经超声/转诊。\n"
    + "若题目问中孕期胎盘发现是否需要三孕期随访，只列证据明确的内口距离、达到/覆盖内口及其随访关系；"
    + "不要把 PAS、vasa previa 或其他风险因素加入触发清单，除非问题或同一证据明确要求。\n"
    + "若题目问首孕期 minimum/basic stored planes，先给最低集合及其直接检查对象；详细心脏、面部、后颅窝或其他可选检查必须标明为额外内容，不能冒充最低集合。\n"
    + "若证据没有逐项对应的严重异常，明确写证据未逐项映射；不得从结构名称推导诊断、风险或管理。"
)
# v32 adds a deterministic evidence-obligation ledger at the message renderer
# boundary.  The ledger is generated from the question and selected context,
# never from gold labels, and remains a separate candidate so v31/v28 hashes
# stay reproducible.
PACE_SYSTEM_PROMPT_V32 = (
    PACE_SYSTEM_PROMPT_V31
    + "\n"
    + "【v32 结构化证据义务】最终答案必须覆盖问题中的每个独立分面；每个分面先核对账本给出的候选证据，"
    + "再逐句确认原文是否直接支持。候选编号只是词面路由提示，不是语义支持；若原文不能直接支持该分面的具体要求，"
    + "明确写‘当前证据不足：<该分面>’，不要把相邻主题、同来源或临床常识当作补全。保留问题要求的数字、单位、"
    + "比较符号、切面归属、体位、适用条件、否定条件和后续触发动作；同一事实只写一次并紧跟实际引用。"
)
# v33 keeps the v32 evidence-obligation ledger and adds a narrow-answer
# discipline.  The previous candidate sometimes responded to a direct numeric
# question with a correct value followed by an unnecessary evidence disclaimer,
# or expanded a one-field question into adjacent management details.  This
# instruction changes expression only: it does not add obligations or promote
# lexical ledger candidates to semantic support.
PACE_SYSTEM_PROMPT_V33 = (
    PACE_SYSTEM_PROMPT_V32
    + "\n"
    + "【v33 直接回答与自洽】先用一句话直接回答题目所问的核心字段；随后只补充题目明确要求且有直接证据的条件、例外或后续动作。"
    + "同一答案不得先给出一个数值/结论又无新证据地撤回它；只有证据明确存在冲突时才并列说明冲突及其来源。"
    + "若原文直接支持所问数值或关系，不要用‘证据不足’笼统否定该项；若只缺少题目要求的另一独立分面，"
    + "只对缺失分面标注‘当前证据不足’，不要让免责声明覆盖已支持的结论。删除与问题无关的相邻孕周、其他检查、风险分层和背景清单，避免重复同一事实。"
)
PACE_SYSTEM_PROMPT_V34 = (
    PACE_SYSTEM_PROMPT_V33
    + "\n"
    + "【v34 假设与方法类问题】先区分问题要求事实结论，还是要求回答结构/比较方法。对于‘假设材料确有分歧时应如何组织答案’这类流程问题，"
    + "可将用户明确设定的前提仅作为假设，并可直接说明回答结构或比较步骤；不得把假设扩写成已核实的临床事实或实际来源结论。"
    + "结构回答应按问题覆盖来源与版本、目标人群和场景、各方有证据支持的建议及其强度/条件、分歧与未决不确定性；"
    + "缺少具体原文时只标明对应内容待核实，不虚构具体要求、证据等级或临床结论。不得按要求掩盖实质分歧或制造单一确定推荐。"
    + "患者特异的临床结论仍须由直接证据支持；需要结合个体情况的未决决定应明确保留由负责临床人员依适用本地政策判断。"
)

PACE_SYSTEM_PROMPT = PACE_SYSTEM_PROMPT_V2
SYSTEM_PROMPTS = {
    "pace-v1": PACE_SYSTEM_PROMPT_V1,
    "pace-v2": PACE_SYSTEM_PROMPT_V2,
    "pace-v3-completeness": PACE_SYSTEM_PROMPT_V3,
    "pace-v4-evidence-linked-completeness": PACE_SYSTEM_PROMPT_V4,
    "pace-v5-evidence-linked-concise": PACE_SYSTEM_PROMPT_V5,
    "pace-v6-atomic-evidence-coverage": PACE_SYSTEM_PROMPT_V6,
    "pace-v7-evidence-detail-fidelity": PACE_SYSTEM_PROMPT_V7,
    "pace-v8-anatomical-term-plane-fidelity": PACE_SYSTEM_PROMPT_V8,
    "pace-v9-source-comparison-completeness": PACE_SYSTEM_PROMPT_V9,
    "pace-v10-source-premise-fidelity": PACE_SYSTEM_PROMPT_V10,
    "pace-reme-plus-facet-contract": PACE_SYSTEM_PROMPT_REME_PLUS,
    "pace-v11-compact-facet-contract": PACE_SYSTEM_PROMPT_V11,
    "pace-v12-atomic-coverage-concise": PACE_SYSTEM_PROMPT_V12,
    "pace-v13-qualifier-fidelity": PACE_SYSTEM_PROMPT_V13,
    "pace-v14-branch-preserving": PACE_SYSTEM_PROMPT_V14,
    "pace-v15-branch-complete-contract": PACE_SYSTEM_PROMPT_V15,
    "pace-v16-branch-relevance-contract": PACE_SYSTEM_PROMPT_V16,
    "pace-v17-topic-neighbor-completeness": PACE_SYSTEM_PROMPT_V17,
    "pace-v18-relevance-gated-neighbors": PACE_SYSTEM_PROMPT_V18,
    "pace-v19-dating-qualifier-priority": PACE_SYSTEM_PROMPT_V19,
    "pace-v20-strict-gestational-boundary": PACE_SYSTEM_PROMPT_V20,
    "pace-v21-recommendation-strength-fidelity": PACE_SYSTEM_PROMPT_V21,
    "pace-v22-verbatim-modality-boundary": PACE_SYSTEM_PROMPT_V22,
    "pace-v23-claim-minimality": PACE_SYSTEM_PROMPT_V23,
    "pace-v24-numeric-boundary-binding": PACE_SYSTEM_PROMPT_V24,
    "pace-v25-conflict-transparent-numeric-binding": PACE_SYSTEM_PROMPT_V25,
    "pace-v26-conflict-source-guard": PACE_SYSTEM_PROMPT_V26,
    "pace-v27-adaptive-answer-contract": PACE_SYSTEM_PROMPT_V27,
    "pace-v28-narrow-question-routing": PACE_SYSTEM_PROMPT_V28,
    "pace-v31-risk-boundary-routing": PACE_SYSTEM_PROMPT_V31,
    "pace-v32-evidence-obligation-ledger": PACE_SYSTEM_PROMPT_V32,
    "pace-v33-evidence-obligation-minimality": PACE_SYSTEM_PROMPT_V33,
    "pace-v34-hypothetical-procedure-response": PACE_SYSTEM_PROMPT_V34,
}


@dataclass(frozen=True)
class EvidencePackageItem:
    """证据包中的一条：编号、锚点、来源、标签、正文与哈希。"""

    index: int
    anchor_id: str
    source_id: str
    bucket: str
    role_status: str
    applicability: str
    roles: tuple[str, ...]
    version_status: str
    version_basis: str
    comparison_group: str | None
    comparison_side: str | None
    supersedes: Mapping[str, Any] | None
    clause_id: str | None
    selection_step: int
    text: str
    text_sha256: str
    line: str
    line_tokens: int
    evidence_level: str | None
    fragment_id: str | None = None
    fragment_char_start: int | None = None
    fragment_char_end: int | None = None

    @property
    def direct_support(self) -> bool:
        return self.bucket == EvidenceBucket.PRIMARY_SUPPORT.value

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "anchor_id": self.anchor_id,
            "source_id": self.source_id,
            "bucket": self.bucket,
            "role_status": self.role_status,
            "applicability": self.applicability,
            "roles": list(self.roles),
            "version_status": self.version_status,
            "version_basis": self.version_basis,
            "comparison_group": self.comparison_group,
            "comparison_side": self.comparison_side,
            "supersedes": dict(self.supersedes) if self.supersedes else None,
            "clause_id": self.clause_id,
            "selection_step": self.selection_step,
            "direct_support": self.direct_support,
            "text": self.text,
            "text_sha256": self.text_sha256,
            "line": self.line,
            "line_tokens": self.line_tokens,
            "fragment_id": self.fragment_id,
            "fragment_char_start": self.fragment_char_start,
            "fragment_char_end": self.fragment_char_end,
            "evidence_level": self.evidence_level,
        }


@dataclass(frozen=True)
class PaceEvidencePackage:
    """一次问答消费的唯一证据包与消息对象。"""

    question: str
    items: tuple[EvidencePackageItem, ...]
    comparison: Mapping[str, Any]
    missing: Mapping[str, Any]
    budget: Mapping[str, Any]
    trace: tuple[Mapping[str, Any], ...]
    config: Mapping[str, Any]
    system_prompt_version: str
    system_prompt: str
    user_prompt: str
    evidence_block: str
    evidence_block_tokens: int
    full_prompt_tokens: int
    evidence_block_sha256: str
    system_prompt_sha256: str
    user_prompt_sha256: str
    messages_sha256: str

    @property
    def n_items(self) -> int:
        return len(self.items)

    def canonical_messages(self) -> tuple[str, str]:
        """发给模型的消息；与哈希/预算/日志同源。"""
        return (self.system_prompt, self.user_prompt)

    def citation_index(self) -> dict[int, EvidencePackageItem]:
        return {item.index: item for item in self.items}

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "n_items": self.n_items,
            "items": [item.as_dict() for item in self.items],
            "comparison": dict(self.comparison),
            "missing": dict(self.missing),
            "budget": dict(self.budget),
            "trace": [dict(step) for step in self.trace],
            "config": dict(self.config),
            "system_prompt_version": self.system_prompt_version,
            "evidence_block_tokens": self.evidence_block_tokens,
            "full_prompt_tokens": self.full_prompt_tokens,
            "evidence_block_sha256": self.evidence_block_sha256,
            "system_prompt_sha256": self.system_prompt_sha256,
            "user_prompt_sha256": self.user_prompt_sha256,
            "messages_sha256": self.messages_sha256,
        }


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _item(selected: SelectedItem, *, include_evidence_level: bool = True) -> EvidencePackageItem:
    candidate = selected.candidate
    role_values = [
        (
            "observation"
            if not include_evidence_level and role.value == "case_data"
            else role.value
        )
        for role in candidate.roles
    ]
    role_values.sort()
    return EvidencePackageItem(
        index=selected.index,
        anchor_id=str(candidate.metadata.get("anchor_id") or candidate.id),
        source_id=candidate.source_id,
        bucket=selected.bucket.value,
        role_status=str(candidate.metadata.get("role_status") or "unknown"),
        applicability=candidate.verdict.value,
        roles=tuple(role_values),
        version_status=candidate.version.status,
        version_basis=candidate.version.basis or candidate.version.label,
        comparison_group=candidate.comparison_group,
        comparison_side=candidate.comparison_side,
        supersedes=candidate.version.supersedes_payload(),
        clause_id=candidate.version.clause_id,
        selection_step=selected.selection_step,
        text=candidate.text,
        text_sha256=hashlib.sha256(candidate.text.encode("utf-8")).hexdigest(),
        line=selected.render_line,
        line_tokens=selected.tokens,
        fragment_id=(
            str(candidate.metadata["fragment_id"])
            if candidate.metadata.get("fragment_id") is not None
            else None
        ),
        fragment_char_start=(
            int(candidate.metadata["fragment_char_start"])
            if candidate.metadata.get("fragment_char_start") is not None
            else None
        ),
        fragment_char_end=(
            int(candidate.metadata["fragment_char_end"])
            if candidate.metadata.get("fragment_char_end") is not None
            else None
        ),
        evidence_level=(
            candidate.evidence_level.value
            if include_evidence_level and candidate.evidence_level is not None
            else None
        ),
    )


def build_package_from_selection(
    *,
    question: str,
    selection: JointSelection,
    token_budget: int | None = None,
    system_prompt_version: str = "pace-v1",
    count_tokens=count_text_tokens,
) -> PaceEvidencePackage:
    """把任意三臂的选择结果渲染成同一份 canonical 消息。"""
    if not str(question).strip():
        raise ValueError("问题文本不得为空")
    system_prompt = SYSTEM_PROMPTS.get(system_prompt_version)
    if system_prompt is None:
        raise ValueError(f"未知 system_prompt_version: {system_prompt_version}")
    budget = dict(selection.budget)
    limit = token_budget if token_budget is not None else int(budget["token_budget"])
    items = tuple(
        _item(
            selected,
            include_evidence_level=selection.config.include_evidence_level,
        )
        for selected in selection.selected
    )
    block = selection.evidence_block()
    if not items:
        block = "（无可用证据片段）"
    user_prompt = f"临床问题：{question}\n\n证据片段：\n{block}"
    block_tokens = count_tokens(block)
    full_tokens = count_tokens(system_prompt) + count_tokens(user_prompt)
    if block_tokens > limit:
        raise ValueError(f"证据块 {block_tokens} tokens 超过预算 {limit}")
    if items and sum(item.line_tokens for item in items) < block_tokens:
        raise ValueError("装包代价未覆盖实际渲染 token")
    missing = {
        "roles": sorted(role.value for role in selection.missing_roles),
        "comparison": list(selection.comparison.missing),
        "incomplete_reasons": list(selection.incomplete_reasons),
    }
    return PaceEvidencePackage(
        question=str(question),
        items=items,
        comparison=selection.comparison.as_dict(),
        missing=missing,
        budget={
            **budget,
            "token_budget": limit,
            "evidence_block_tokens": block_tokens,
            "full_prompt_tokens": full_tokens,
            "within_budget": block_tokens <= limit,
        },
        trace=tuple(dict(step) for step in selection.trace),
        config=selection.config.as_dict(),
        system_prompt_version=system_prompt_version,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        evidence_block=block,
        evidence_block_tokens=block_tokens,
        full_prompt_tokens=full_tokens,
        evidence_block_sha256=_sha256(block),
        system_prompt_sha256=_sha256(system_prompt),
        user_prompt_sha256=_sha256(user_prompt),
        messages_sha256=_sha256(
            json.dumps(
                {"system": system_prompt, "user": user_prompt},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        ),
    )


def build_evidence_package(
    selection: JointSelection,
    *,
    question: str,
    token_budget: int | None = None,
    system_prompt_version: str = "pace-v1",
    count_tokens=count_text_tokens,
) -> PaceEvidencePackage:
    """兼容入口：与 :func:`build_package_from_selection` 同一实现。"""
    return build_package_from_selection(
        question=question,
        selection=selection,
        token_budget=token_budget,
        system_prompt_version=system_prompt_version,
        count_tokens=count_tokens,
    )
