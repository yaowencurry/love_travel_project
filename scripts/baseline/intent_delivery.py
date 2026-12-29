"""只读并列统计改排按意图交付的结构条件。保留 v1 全部原始分，内容正确性仍需人工核对。"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from .audit import assess, schedule_text
from .route_assertions import route_issues
from travel_agent.models import DayPlan
from .diagnose import fresh_completion
from .report import CASES, score
from .workspace import batch_path


def transport_only(state: dict, trip: dict, amount: int, purpose: str) -> bool:
    """交通单项必须有且仅有一条正确记录，不能同时充当整趟上限或保留歧义。"""
    items = [e for e in state.get("expenses", []) if e["category"] == "transport"]
    return (not state.get("limit") and not state.get("pending_amount") and trip.get("budget_cny") is None
            and len(items) == 1 and items[0]["amount"] == amount and items[0]["purpose"] == purpose
            and items[0]["scope"] == "total")


def structural_outcome(key: str, row: dict, turns: list, session: dict) -> str:
    """本项只替换两类不适用的旧要求。缺输入、草案、复用旧稿和其他缺失仍保留为失败。"""
    if row["status"] != "ok" or len(turns) != 2:
        return "技术失败或未进入第二轮"
    final = turns[-1]
    trip = final.get("trip") or {}
    failures = set(filter(None, row["failed"].split(",")))
    if key == "M11":
        # 咨询不能靠只保留某个景点通过。专项还检查新答复、原日期、人数、未重查及未重复交付。
        if not failures and trip.get("budget_cny") == 2000 and assess(key, turns, session) == "通过":
            return "咨询保留"
        return "咨询未通过"
    if (final["stage"] != "completed" or not final.get("result") or not session.get("result")
            or not fresh_completion(session["events"], 2)):
        return "缺少新交付"
    if key in {"M02", "M08"}:
        target = (1000, "cap") if key == "M02" else (1800, "reference")
        if not transport_only(session.get("budget_state") or {}, trip, *target):
            return "交通分项错误"
        failures.discard("budget_cny")
        # 不能把标题和摘要中的关键词当成真实活动。
        text = schedule_text(final["days"])
        if key == "M02" and (not any(word in text for word in ("意风", "意式"))
                             or "北京" not in final["days"][0]["evening"]):
            return "缺少意风区或晚间返回北京"
        if key == "M08" and "早茶" not in text:
            return "未排早茶"
    return "其他基本检查缺失" if failures else "新行程"


def outcome(key: str, row: dict, turns: list, session: dict) -> str:
    """先看原始结构，再按实际活动复核。禁止以生成了新快照替代业务要求。"""
    base = structural_outcome(key, row, turns, session)
    if base != "新行程":
        return base
    days = [DayPlan.model_validate(day) for day in turns[-1]["days"]]
    gaps = route_issues(key, days)
    return "活动待复核：" + "、".join(gaps) if gaps else base


def evaluate(root: Path) -> dict:
    """只接受完整 15×3 改排档案。按题分组，避免用一次成功代表三次稳定。"""
    rows = {}
    structural = {}
    seen = set()
    stable = []
    for case in (c for c in CASES if c["kind"] == "modify"):
        key = case["id"]
        passed = 0
        for repeat in (1, 2, 3):
            name = f"{key}-{repeat}"
            row = score(case, repeat, root)
            if row["sid"] in seen:
                raise ValueError(f"{name} 重复会话")
            seen.add(row["sid"])
            folder = root / name
            record = json.loads((folder / "result.json").read_text())
            session = json.loads((folder / "plans.json").read_text())[row["sid"]]
            structural[name] = structural_outcome(key, row, record["turns"], session)
            rows[name] = outcome(key, row, record["turns"], session)
            passed += rows[name] in {"新行程", "咨询保留"}
        if passed == 3:
            stable.append(key)
    if len(rows) != 45:
        raise ValueError("本口径仅适用固定 v1 的 15 道改排题")
    return {"批次": root.name, "结构检查": dict(Counter(structural.values())),
            "三次均满足结构条件": sorted({k.split("-")[0] for k in structural
                if all(structural[f"{k.split('-')[0]}-{n}"] in {"新行程", "咨询保留"} for n in (1, 2, 3))}),
            "逐项": structural, "活动检查": dict(Counter(rows.values())),
            "通过活动筛查的稳定题": stable, "活动逐项": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    print(json.dumps(evaluate(batch_path(parser.parse_args().batch)), ensure_ascii=False, indent=2))
