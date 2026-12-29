"""验收版本绑定(零 API):发送前核对批次规格、代码指纹与本地验收记录。

记录结构::

    {
      "batch_id": "...",              # 验收只对该批次有效,换 ID 不自动沿用
      "spec": {...},                  # 批次规格(题数/参数/限额/费率/输出上限)
      "code_sha256": {path: sha256},  # 计量链路代码指纹
      "local_acceptance": {...}       # 本地验收记录(测试清单、通过数、时间)
    }

任何缺失或不一致都抛 ``AcceptanceError``;运行时不得在未通过校验时发送请求。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]

CODE_FILES = (
    "eval/src/benchmark/pace_research/run_three_arm_smoke.py",
    "eval/src/benchmark/pace_research/three_arm_runtime.py",
    "eval/src/benchmark/pace_research/arm_contexts.py",
    "eval/src/benchmark/pace_research/arm_selection.py",
    "eval/src/benchmark/pace_research/pool_inputs.py",
    "eval/src/benchmark/pace_research/vector_policy.py",
    "eval/src/benchmark/pace_research/s_variants.py",
    "eval/src/benchmark/pace_research/evidence_budget.py",
    "eval/src/benchmark/pace_research/official_pricing.py",
    "eval/src/benchmark/pace_research/budget_ledger.py",
    "eval/src/benchmark/pace_research/llm_client.py",
    "eval/src/benchmark/baseline/prenatal_rag_client/generator.py",
    "eval/src/benchmark/baseline/prenatal_rag_client/prompting.py",
    "eval/src/benchmark/baseline/prenatal_rag_client/evaluate.py",
    "eval/src/benchmark/qa/judge.py",
    "eval/src/benchmark/qa/scoring.py",
    "eval/src/benchmark/common/endpoints.py",
    "eval/src/benchmark/pace_research/acceptance.py",
)


class AcceptanceError(RuntimeError):
    """验收记录缺失或与当前运行不一致。"""


def code_fingerprint() -> dict[str, str]:
    return {rel: hashlib.sha256((REPO / rel).read_bytes()).hexdigest() for rel in CODE_FILES}


def build_record(*, batch_id: str, spec: dict[str, Any], local_acceptance: dict[str, Any]) -> dict[str, Any]:
    return {
        "batch_id": batch_id,
        "spec": spec,
        "code_sha256": code_fingerprint(),
        "local_acceptance": local_acceptance,
    }


def write_record(path: Path, record: dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def verify(path: Path, *, batch_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    """核对验收记录;不一致时抛出带原因的 ``AcceptanceError``。"""
    path = Path(path)
    if not path.exists():
        raise AcceptanceError(f"缺少验收记录: {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("batch_id") != batch_id:
        raise AcceptanceError(
            f"验收记录绑定批次 {record.get('batch_id')!r},与本次批次 {batch_id!r} 不一致(换批次不自动沿用)"
        )
    if record.get("spec") != spec:
        raise AcceptanceError(
            "批次规格与验收记录不一致:\n"
            f"  recorded={json.dumps(record.get('spec'), sort_keys=True, ensure_ascii=False)}\n"
            f"  current ={json.dumps(spec, sort_keys=True, ensure_ascii=False)}"
        )
    current = code_fingerprint()
    recorded = record.get("code_sha256") or {}
    if recorded != current:
        changed = sorted(k for k in set(recorded) | set(current) if recorded.get(k) != current.get(k))
        raise AcceptanceError(f"代码指纹与验收记录不一致(验收后代码已改变): {changed}")

    _verify_local_acceptance(record.get("local_acceptance"), recorded)
    return record


def _verify_local_acceptance(local: Any, recorded_code: dict[str, str]) -> None:
    """本地验收证据必须可核对:报告文件+哈希、退出码、完成时间、被测试代码指纹。"""
    if not isinstance(local, dict) or not local:
        raise AcceptanceError("缺少本地验收记录(local_acceptance 为空)")
    required = ("report_path", "report_sha256", "exit_code", "completed_at", "code_sha256")
    missing = [k for k in required if not local.get(k) and local.get(k) != 0]
    if missing:
        raise AcceptanceError(f"本地验收记录缺项: {missing}")
    if local["exit_code"] != 0:
        raise AcceptanceError(f"本地验收未通过: exit_code={local['exit_code']}")
    try:
        datetime.fromisoformat(str(local["completed_at"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise AcceptanceError(f"本地验收完成时间不可解析: {local['completed_at']!r}") from exc
    if local["code_sha256"] != recorded_code:
        raise AcceptanceError("本地验收的被测试代码指纹与本次代码指纹不一致")
    report = Path(local["report_path"])
    if not report.is_file():
        raise AcceptanceError(f"验收报告文件不存在: {report}")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    if digest != local["report_sha256"]:
        raise AcceptanceError(f"验收报告哈希不一致: {report}")
