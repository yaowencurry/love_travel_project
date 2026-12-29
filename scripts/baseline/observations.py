"""日报补充指标。统计分母和缺失量同时给出，不推算账单、不用评分替代真人验收。"""
from __future__ import annotations

from collections import Counter, defaultdict
from math import ceil
from statistics import mean


def distribution(values: list[float]) -> dict:
    """使用最近秩 P95。旧归档无记录时返回空值，不计作零秒。"""
    ordered = sorted(values)
    return {"n":len(values), "mean":round(mean(values), 3) if values else None,
            "p95":ordered[ceil(len(values)*.95)-1] if values else None}


class Observations:
    """只累计统计值，不收集归档中的对话原文、用户资料或第三方正文。"""
    def __init__(self):
        self.samples = defaultdict(list)
        self.rules = Counter()
        self.status = Counter()
        self.totals = Counter()

    def add(self, record: dict) -> None:
        self.totals["tasks"] += 1
        measured = record.get("measurements") or {}
        self.totals["instrumented"] += int(bool(measured))
        self.rules.update(measured.get("rules", {}))
        for field, value in [("queue_seconds", record.get("queue_seconds")),
                             ("first_answer", measured.get("first_answer")),
                             ("seconds", record.get("seconds"))]:
            if value is not None:
                self.samples[field].append(value)
        for event in measured.get("phases", []):
            self.samples[event["phase"]].append(event["seconds"])
            self.status[event["phase"] + "." + event["status"]] += 1
        for call in record.get("calls", []):
            self.totals["calls"] += 1
            self.totals["429"] += int(call.get("status") == 429)
            self.totals["returned"] += int(bool(call.get("received")))
            self.totals["visible_tokens"] += call.get("tokens") or 0
            self.totals["missing_usage"] += int(call.get("tokens") is None)
            if call.get("phase") == "review" and call.get("step_remaining") is not None:
                self.samples["review_remaining"].append(call["step_remaining"])

    def report(self) -> dict:
        for name in ("seconds", "queue_seconds", "first_answer", "review_remaining"):
            self.samples.setdefault(name, [])
        return {"totals":dict(self.totals), "timings":{k:distribution(v) for k,v in self.samples.items()},
                "phase_status":dict(self.status), "rules":dict(self.rules), "actual_cost":None,
                "human_tasks":None, "fact_error_rate":None}
