"""从仓库根目录运行：.venv/bin/python docs/掘金连载/01-路线校验对照实验.py

只读 12 月 29 日的合成评测归档，不调用模型或外部工具。仅检验路线复核谓词。
"""
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from travel_agent.agent_models import ModelDecision
from travel_agent.revision import route_gaps, stale_route


def load(case):
    file = ROOT / ".tmp" / "agent-daily-20261229" / case / "plans.json"
    sessions = json.loads(file.read_text())
    assert len(sessions) == 1, "每个实验输入应只有一份合成会话"
    return next(iter(sessions.values()))


def main():
    a, b = load("M10-1"), load("M10-2")
    baseline = a["snapshots"][-1]  # 失败后留下的第一轮已交付日程。
    original = baseline["itinerary"]
    good = b["snapshots"][-1]["itinerary"]
    paraphrase = deepcopy(original)
    paraphrase[0]["afternoon"] = "午后游览龙门石窟。"  # 保留被取消的实际活动。
    labeled = deepcopy(good)
    labeled[0]["afternoon"] += "本时段参观室内博物馆。"
    for title, days in [("原样旧路线", original), ("旧活动换措辞", paraphrase),
                        ("成功归档的新版", good), ("新版补类别原词", labeled)]:
        decision = ModelDecision(stage="final_confirmation", message="对照", summary="对照", itinerary=days)
        for name, session in [("A", a), ("B", b)]:
            intent = session["budget_state"]["intent"]
            payload = dict(requires_revision=True, latest_snapshot=baseline, turn_intent=intent)
            print(title, name, "拦截" if stale_route(decision, payload) else "通过",
                  route_gaps(decision, intent).instructions(), sep=" | ")


if __name__ == "__main__":
    main()
