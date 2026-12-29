"""扩展集独立回读。仅做可从归档证明的检查，不能把拒答或主题词命中算成推荐成功。"""
import argparse
import json
from pathlib import Path

from .diagnose import fresh_completion
from .workspace import batch_path

CASES = json.loads(Path(__file__).with_name("extension.json").read_text())


def check(key, turns, session):
    """返回自动检查结果。商户与陈述仍需按 rubric 看同一门店证据，未跑完绝不算通过。"""
    final = turns[-1]
    budget = session.get("budget_state") or {}
    limit = budget.get("limit") or {}
    trip = final.get("trip") or {}
    events = session["events"]
    # 只有明确索要新版行程的题才强制交付。旧草稿仍有天数和预算，不能仅靠这两项判通过。
    if key in {"E01", "E02", "E10"}:
        if final.get("stage") != "completed" or not fresh_completion(events, len(turns)):
            return False
    if key == "E01":
        return trip.get("budget_cny")==4500 and len(final["days"])==3
    if key == "E02":
        return (trip.get("budget_cny")==2800 and len(final["days"])==2
                and (budget.get("intent") or {}).get("facts", {}).get("start")=="2027-05-22"
                and any(e["category"]=="transport" and e["amount"]==900 and e["purpose"]=="cap"
                        for e in budget.get("expenses", [])))
    if key == "E03":
        # 只留下旧日程字段不能证明仍可打开行程。核对正式结果及出发日期。
        from .audit import assess
        return assess(key, turns, session) == "通过" and trip.get("budget_cny") == 2000
    if key == "E04":
        cards = [e["data"]["decision_items"] for e in events if e["event"]=="agent.decision_required"]
        return (bool(cards) and [i.get("topic") for i in cards[0]]==["budget"]
                and limit=={"scope":"per_person","amount":3000}
                and trip.get("travelers")==3 and trip.get("budget_cny")==9000)
    if key == "E05":
        return (not final["quotes"] and bool(final["answers"])
                and all(name in final["answers"][-1] for name in ("鼓浪屿", "中山路")))
    if key == "E06":
        if any(q["source"]!="Trip.com" for q in final["quotes"]):
            return False
        return None
    if key == "E10":
        return (trip.get("budget_cny")==1800 and len(final["days"])==2 and not final["quotes"]
                and not any(day.get("overnight") for day in final["days"])
                and not any(s.get("meal_recommendations") for s in session["snapshots"]))
    return None


def inspect(batch):
    """部分任务和未授权的重复序号只统计已有结果，不能偷偷补齐或混入 v1。"""
    assert json.loads((batch/"frozen/cases.json").read_text()) == CASES
    seen = set()
    for case in CASES:
        for repeat in (1, 2, 3):
            name = f"{case['id']}-{repeat}"
            root = batch / name
            if not root.exists():
                continue
            if not (root/"result.json").is_file():
                print(name, "残缺或在途")
                continue
            row = json.loads((root/"result.json").read_text())
            assert row["case"]==case and row["run"]==repeat and row["provider"]=="airouter"
            turns = row["turns"]
            if not turns or not row.get("archived"):
                print(name, "归档失败")
                continue
            sid = turns[-1]["session"]
            assert sid not in seen
            seen.add(sid)
            session = json.loads((root/"plans.json").read_text())[sid]
            inputs = [m["content"] for m in session["messages"] if m["role"]=="user"]
            if row.get("error") or session["stage"]=="error" or inputs!=case["messages"] or len(turns)!=len(inputs):
                print(name, "失败或输入不完整")
                continue
            outcome = check(case["id"], turns, session)
            print(name, {True:"自动检查通过，待人工核实",False:"自动检查失败",None:"待人工核实"}[outcome],
                  case["rubric"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="扩展集批次目录名")
    args = parser.parse_args()
    if not args.batch.startswith("agent-extra-"):
        parser.error("请指定扩展集批次")
    inspect(batch_path(args.batch))
