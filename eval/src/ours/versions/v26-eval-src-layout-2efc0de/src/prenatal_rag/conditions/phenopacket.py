"""GA4GH Phenopacket Schema v2 患者上下文与条件投影。

可选患者上下文按 GA4GH Phenopacket Schema v2 顶层字段输入，经官方
``phenopackets`` Python protobuf JSON 映射严格解析（按官方规则接受 lowerCamelCase
与 proto 原名、null 视为未设置）：未知字段、非法枚举/oneof、缺失 ``metaData``/``id``、
非 ``2.x`` 版本或非法孕周一律 fail-closed。解析后的患者上下文只用于查询适用性
约束（孕周、人群、检查技术），不是知识库证据，也不得作为 ``[E#]`` 引用。

- 孕周：仅取 ``subject.timeAtLastEncounter.gestationalAge``（标准专有字段）；
  ``weeks * 7 + days`` 映射为单点 ``GaWindow``，不从疾病/表型文本反推当前孕周。
- 人群/技术：``diseases[].term.label`` 与 ``phenotypicFeatures[].type.label``
  复用 ``conditions.extract`` 的确定性词表；``excluded=true`` 的术语不参与映射。
- 条件合并优先级：显式 ``conditions`` > Phenopacket 映射 > 未约束（不推断）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from prenatal_rag.conditions.extract import extract_conditions
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.conditions.schema import (
    ConditionType,
    GaWindow,
)

if TYPE_CHECKING:
    from phenopackets import Phenopacket

PHENOPACKET_STANDARD = "GA4GH Phenopacket Schema"
PHENOPACKET_SPEC_URL = "https://github.com/ga4gh/phenopacket-schema"

_CONSTRAINT_TECHNIQUES = frozenset(
    {
        "cfdna_screen",
        "nt_only",
        "transvaginal",
        "transabdominal",
        "harmonic_imaging",
    }
)


def _is_constraint_technique(value: str) -> bool:
    """Only strong-constraint technique tokens become query conditions."""
    return value in _CONSTRAINT_TECHNIQUES


__all__ = [
    "PHENOPACKET_SPEC_URL",
    "PHENOPACKET_STANDARD",
    "PhenopacketConditionMapping",
    "PhenopacketContext",
    "PhenopacketTerm",
    "PhenopacketValidationError",
    "load_phenopacket",
    "parse_phenopacket",
    "resolve_query_conditions",
]


class PhenopacketValidationError(ValueError):
    """输入不符合 GA4GH Phenopacket v2 JSON 或本模块最小必填约束。"""

    error_code = "phenopacket_invalid"

    def __init__(self, message: str, *, field: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class PhenopacketTerm:
    """A normalized disease or phenotypic-feature ontology term."""

    term_id: str
    label: str
    source: str
    excluded: bool = False
    onset: str = ""
    description: str = ""

    def as_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": self.term_id,
            "label": self.label,
            "source": self.source,
            "excluded": self.excluded,
        }
        if self.onset:
            payload["onset"] = self.onset
        if self.description:
            payload["description"] = self.description
        return payload


@dataclass(frozen=True)
class PhenopacketConditionMapping:
    """Audit trail for one condition derived from a Phenopacket field."""

    axis: str
    value: str
    term_id: str
    label: str
    source: str
    matched_text: str

    def as_dict(self) -> dict[str, str]:
        return {
            "axis": self.axis,
            "value": self.value,
            "term_id": self.term_id,
            "label": self.label,
            "source": self.source,
            "matched_text": self.matched_text,
        }


@dataclass(frozen=True)
class PhenopacketContext:
    """Validated patient context projected onto PACE query conditions."""

    schema_version: str
    phenopacket_id: str
    sex: str | None
    gestational_age_weeks: int | None
    gestational_age_days: int | None
    diseases: tuple[PhenopacketTerm, ...]
    phenotypic_features: tuple[PhenopacketTerm, ...]
    conditions: QueryConditions
    mappings: tuple[PhenopacketConditionMapping, ...]
    # Canonical lowerCamelCase Phenopacket v2 top-level fields retained for
    # in-process HTTP request reconstruction and internal prompt rendering;
    # never serialized as a nested response subfield.
    wire_fields: Mapping[str, Any] = field(
        default_factory=dict, repr=False, compare=False
    )

    def as_dict(self) -> dict[str, Any]:
        gestational_age = None
        if (
            self.gestational_age_weeks is not None
            and self.gestational_age_days is not None
        ):
            gestational_age = {
                "weeks": self.gestational_age_weeks,
                "days": self.gestational_age_days,
            }
        return {
            "standard": PHENOPACKET_STANDARD,
            "spec_url": PHENOPACKET_SPEC_URL,
            "schema_version": self.schema_version,
            "phenopacket_id": self.phenopacket_id,
            "sex": self.sex,
            "gestational_age": gestational_age,
            "gestational_age_total_days": self.total_gestational_days(),
            "conditions": {
                "gestational_age": (
                    self.conditions.gestational_age.serialize()
                    if self.conditions.gestational_age is not None
                    else None
                ),
                "population": sorted(self.conditions.population),
                "technique": sorted(self.conditions.technique),
            },
            "condition_mappings": [
                mapping.as_dict() for mapping in self.mappings
            ],
            "diseases": [term.as_dict() for term in self.diseases],
            "phenotypic_features": [
                term.as_dict() for term in self.phenotypic_features
            ],
        }

    def total_gestational_days(self) -> int | None:
        if (
            self.gestational_age_weeks is None
            or self.gestational_age_days is None
        ):
            return None
        return self.gestational_age_weeks * 7 + self.gestational_age_days


def _parse_message(payload: Mapping[str, Any]) -> "Phenopacket":
    # 延迟导入官方绑定：未使用 Phenopacket 的路径不承担 protobuf 启动开销。
    from google.protobuf.json_format import Parse, ParseError
    from phenopackets import Phenopacket

    try:
        text = json.dumps(dict(payload), ensure_ascii=False, allow_nan=False)
        return Parse(text=text, message=Phenopacket())
    except (ParseError, TypeError, ValueError) as exc:
        raise PhenopacketValidationError(
            "不符合 GA4GH Phenopacket v2 JSON 结构", field="phenopacket"
        ) from exc


def _parse_payload(payload: object) -> dict[str, Any]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise PhenopacketValidationError(
                f"phenopacket 不是合法 JSON: {exc}", field="phenopacket"
            ) from exc
    if not isinstance(payload, Mapping):
        raise PhenopacketValidationError(
            "phenopacket 必须是 JSON 对象", field="phenopacket"
        )
    message = _parse_message(payload)
    if not message.HasField("meta_data"):
        raise PhenopacketValidationError(
            "Phenopacket 必须带 metaData", field="metaData"
        )
    schema_version = message.meta_data.phenopacket_schema_version.strip()
    if not schema_version.startswith("2."):
        raise PhenopacketValidationError(
            "metaData.phenopacketSchemaVersion 必须为 2.x",
            field="metaData.phenopacketSchemaVersion",
        )
    packet_id = message.id.strip()
    if not packet_id:
        raise PhenopacketValidationError("Phenopacket id 不能为空", field="id")

    from google.protobuf.json_format import MessageToDict

    canonical: dict[str, Any] = MessageToDict(
        message, preserving_proto_field_name=False
    )
    return {
        "schema_version": schema_version,
        "phenopacket_id": packet_id,
        "canonical": canonical,
    }


def _require_term(
    row: object, *, source: str, type_field: str
) -> tuple[str, str]:
    if not isinstance(row, Mapping):
        raise PhenopacketValidationError(
            f"{source} must be an object", field=source
        )
    term = row.get(type_field)
    if not isinstance(term, Mapping):
        raise PhenopacketValidationError(
            f"{source}.{type_field} is required", field=f"{source}.{type_field}"
        )
    term_id = str(term.get("id") or "").strip()
    if not term_id:
        raise PhenopacketValidationError(
            f"{source}.{type_field}.id is required",
            field=f"{source}.{type_field}.id",
        )
    return term_id, str(term.get("label") or "").strip()


def _time_element_text(value: object) -> str:
    if not isinstance(value, Mapping):
        return ""
    age = value.get("age")
    if isinstance(age, Mapping) and age.get("iso8601duration"):
        return str(age["iso8601duration"])
    gestational_age = value.get("gestationalAge")
    if isinstance(gestational_age, Mapping):
        weeks = int(gestational_age.get("weeks", 0))
        days = int(gestational_age.get("days", 0))
        return f"{weeks}w{days}d"
    ontology = value.get("ontologyClass")
    if isinstance(ontology, Mapping):
        term_id = str(ontology.get("id") or "").strip()
        label = str(ontology.get("label") or "").strip()
        if term_id or label:
            return f"{term_id} {label}".strip()
    if value.get("timestamp"):
        return str(value["timestamp"])
    return ""


def _terms(
    rows: object,
    *,
    source: str,
    type_field: str,
    field: str,
) -> tuple[PhenopacketTerm, ...]:
    if rows is None:
        return ()
    if not isinstance(rows, list):
        raise PhenopacketValidationError(
            f"{field} must be an array", field=field
        )
    terms: list[PhenopacketTerm] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise PhenopacketValidationError(
                f"{field}[{index}] must be an object",
                field=f"{field}[{index}]",
            )
        term_id, label = _require_term(
            row, source=f"{field}[{index}]", type_field=type_field
        )
        terms.append(
            PhenopacketTerm(
                term_id=term_id,
                label=label,
                source=source,
                excluded=bool(row.get("excluded", False)),
                onset=_time_element_text(row.get("onset")),
                description=str(row.get("description") or "").strip(),
            )
        )
    return tuple(terms)


def _gestational_age(
    subject: Mapping[str, Any],
) -> tuple[int | None, int | None]:
    encounter = subject.get("timeAtLastEncounter")
    if not isinstance(encounter, Mapping):
        return None, None
    gestational_age = encounter.get("gestationalAge")
    if gestational_age is None:
        return None, None
    if not isinstance(gestational_age, Mapping):
        raise PhenopacketValidationError(
            "subject.timeAtLastEncounter.gestationalAge must be an object",
            field="subject.timeAtLastEncounter.gestationalAge",
        )
    try:
        weeks = int(gestational_age.get("weeks", 0))
        days = int(gestational_age.get("days", 0))
    except (TypeError, ValueError) as exc:
        raise PhenopacketValidationError(
            "gestationalAge weeks/days must be integers",
            field="subject.timeAtLastEncounter.gestationalAge",
        ) from exc
    if weeks < 0 or not 0 <= days <= 6:
        raise PhenopacketValidationError(
            "gestationalAge must use non-negative weeks and 0..6 days",
            field="subject.timeAtLastEncounter.gestationalAge",
        )
    return weeks, days


def _derive_conditions(
    *,
    gestational_age: GaWindow | None,
    diseases: tuple[PhenopacketTerm, ...],
    features: tuple[PhenopacketTerm, ...],
) -> tuple[QueryConditions, tuple[PhenopacketConditionMapping, ...]]:
    population: set[str] = set()
    technique: set[str] = set()
    mappings: list[PhenopacketConditionMapping] = []
    if gestational_age is not None:
        mappings.append(
            PhenopacketConditionMapping(
                axis=ConditionType.GESTATIONAL_AGE.value,
                value=gestational_age.serialize(),
                term_id="",
                label=str(gestational_age),
                source="subject.timeAtLastEncounter.gestationalAge",
                matched_text=str(gestational_age),
            )
        )
    seen: set[tuple[str, str, str, str]] = set()
    for term in (*diseases, *features):
        if term.excluded or not term.label.strip():
            continue
        for condition in extract_conditions(
            term.label, anchor_id=0, source_id=term.source, base_offset=0
        ):
            if condition.condition_type is ConditionType.GESTATIONAL_AGE:
                continue
            if condition.condition_type is ConditionType.TECHNIQUE and not (
                _is_constraint_technique(condition.value)
            ):
                continue
            key = (
                condition.condition_type.value,
                condition.value,
                term.term_id,
                term.source,
            )
            if key in seen:
                continue
            seen.add(key)
            mappings.append(
                PhenopacketConditionMapping(
                    axis=condition.condition_type.value,
                    value=condition.value,
                    term_id=term.term_id,
                    label=term.label,
                    source=term.source,
                    matched_text=condition.matched_text,
                )
            )
            if condition.condition_type is ConditionType.POPULATION:
                population.add(condition.value)
            elif condition.condition_type is ConditionType.TECHNIQUE:
                technique.add(condition.value)
    return (
        QueryConditions(
            gestational_age=gestational_age,
            population=frozenset(population),
            technique=frozenset(technique),
        ),
        tuple(mappings),
    )


def parse_phenopacket(
    payload: Mapping[str, Any] | str,
) -> PhenopacketContext:
    """Validate a Phenopacket v2 JSON object and project PACE conditions."""
    parsed = _parse_payload(payload)
    canonical = parsed["canonical"]
    subject = canonical.get("subject")
    if subject is not None and not isinstance(subject, Mapping):
        raise PhenopacketValidationError(
            "subject must be an object", field="subject"
        )
    subject_map: Mapping[str, Any] = subject if isinstance(subject, Mapping) else {}
    weeks, days = _gestational_age(subject_map)
    gestational_window = (
        GaWindow.closed(weeks * 7 + days, weeks * 7 + days)
        if weeks is not None and days is not None
        else None
    )
    diseases = _terms(
        canonical.get("diseases"),
        source="disease",
        type_field="term",
        field="diseases",
    )
    features = _terms(
        canonical.get("phenotypicFeatures"),
        source="phenotypic_feature",
        type_field="type",
        field="phenotypicFeatures",
    )
    conditions, mappings = _derive_conditions(
        gestational_age=gestational_window,
        diseases=diseases,
        features=features,
    )
    sex = subject_map.get("sex")
    return PhenopacketContext(
        schema_version=str(parsed["schema_version"]),
        phenopacket_id=str(parsed["phenopacket_id"]),
        sex=str(sex).strip() if isinstance(sex, str) and sex.strip() else None,
        gestational_age_weeks=weeks,
        gestational_age_days=days,
        diseases=diseases,
        phenotypic_features=features,
        conditions=conditions,
        mappings=mappings,
        wire_fields=dict(canonical),
    )


def load_phenopacket(path: str | Path) -> PhenopacketContext:
    """Read and validate a Phenopacket v2 JSON file."""
    source = Path(path)
    try:
        payload = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise PhenopacketValidationError(
            f"cannot read phenopacket: {source}: {exc}", field="phenopacket"
        ) from exc
    return parse_phenopacket(payload)


def resolve_query_conditions(
    explicit: QueryConditions | None = None,
    patient: QueryConditions | None = None,
) -> QueryConditions:
    """Merge query conditions; explicit axis values override patient context."""
    explicit = explicit or QueryConditions()
    patient = patient or QueryConditions()
    return QueryConditions(
        gestational_age=(
            explicit.gestational_age
            if explicit.gestational_age is not None
            else patient.gestational_age
        ),
        population=explicit.population or patient.population,
        technique=explicit.technique or patient.technique,
    )
