"""Run the reproducible Stage-B offline fixture; no network/model/embedding calls."""
from __future__ import annotations
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from benchmark.pace_research.stage_b_selection import build_result

CONFIG = ROOT / "eval/src/benchmark/config/stage_b/pace-sota-stage-b-v1.json"
OUT = ROOT / "eval/src/benchmark/results/pace_research/stage_b/pace-sota-b-01-offline-20261110-v1.json"

def fixture():
    def r(i, text, props, **kw):
        return {"anchor_id": i, "text": text, "propositions": props, "token_cost": 35 + i % 3 * 10, **kw}
    return [
      {"case_id":"B01-guideline","required_propositions":["screening","followup","risk"],"candidates":[
        r(1,"screening recommendation first trimester",["screening"],reliability=.95,freshness=.9), r(2,"screening recommendation followup risk",["screening","followup","risk"],reliability=.7,freshness=.6,conflict_risk=.2), r(3,"followup surveillance risk guideline",["followup","risk"],reliability=.9,freshness=.8), r(4,"screening risk observational cohort",["screening","risk"],reliability=.65,freshness=.95), r(5,"unrelated screening terms",["other"],reliability=.4,freshness=.5)]},
      {"case_id":"B02-measurement","required_propositions":["threshold","technique"],"candidates":[
        r(11,"measurement threshold technique guideline",["threshold","technique"],reliability=.9,freshness=.9), r(12,"measurement threshold study",["threshold"],reliability=.6,freshness=1), r(13,"technique protocol",["technique"],reliability=.95,freshness=.7), r(14,"measurement technique conflicting report",["technique"],reliability=.45,freshness=.4,conflict_risk=.7)]},
      {"case_id":"B03-conflict","required_propositions":["benefit","harm"],"candidates":[
        r(21,"benefit harm current consensus",["benefit","harm"],reliability=.9,freshness=.95), r(22,"benefit older study",["benefit"],reliability=.8,freshness=.2), r(23,"harm contradictory study",["harm"],reliability=.5,freshness=.8,conflict_risk=.8), r(24,"benefit harm independent review",["benefit","harm"],reliability=.85,freshness=.7)]},
      {"case_id":"B04-hard-negative","required_propositions":["diagnosis","differential"],"candidates":[
        r(31,"diagnosis imaging criteria",["diagnosis"],reliability=.9,freshness=.8), r(32,"diagnosis imaging differential criteria",["wrong"],reliability=.9,freshness=.8), r(33,"differential diagnosis clinical",["differential"],reliability=.85,freshness=.9), r(34,"diagnosis differential old review",["diagnosis","differential"],reliability=.5,freshness=.2)]}
    ]

def main():
    config=json.loads(CONFIG.read_text())
    result=build_result(fixture(), config=config)
    OUT.parent.mkdir(parents=True, exist_ok=True); OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(OUT)
if __name__ == "__main__": main()
