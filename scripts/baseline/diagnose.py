"""只读 v1 归档，按任务意图区分交付、咨询、金额范围和超时来源。永不重写历史分数。"""
from __future__ import annotations

import argparse
from collections import Counter
import json

from .report import CASES, score
from .workspace import batch_path


def fresh_completion(events, message_count: int) -> bool:
    """事件按会话累积，只有最后一次提交后的快照与完成事件才代表本轮交付。"""
    # 首条输入随 session.created 写入，后续改排必须有明确的用户消息边界。
    start = max((i + 1 for i, event in enumerate(events)
                 if event["event"] == "agent.message" and event["data"].get("role") == "user"), default=0)
    last_events = {event["event"] for event in events[start:]}
    return (message_count == 1 or start > 0) and {"agent.snapshot", "agent.completed"} <= last_events


def preserved_advice(turns, events) -> bool:
    """M11 只让解释多带一人。要求保留两人行程、回应第三人变化，且本轮没有重新查价。"""
    if len(turns) != 2:
        return False
    before, after = turns
    start = max((i+1 for i,e in enumerate(events)
                 if e["event"] == "agent.message" and e["data"].get("role") == "user"), default=0)
    if not start or not before["days"] or not after["answers"] or len(after["answers"]) <= len(before["answers"]):
        return False
    if any(e["event"] == "agent.tool" and e["data"].get("tool","").startswith("quote_")
           for e in events[start:]):
        return False
    # 仅作自动筛查。没有工具事件不能证明未发生失败的外部访问，具体解释仍需人工看原文。
    text = after["answers"][-1]
    return (before["days"] == after["days"] and before["quotes"] == after["quotes"]
            and all((turn.get("trip") or {}).get("travelers") == 2 for turn in turns)
            and "天一阁" in str(after["days"])
            and any(s in text for s in ("三人", "3人", "第三人", "多一人", "多带一人", "三位"))
            and any(s in text for s in ("票", "住宿", "房型", "费用", "预算")))


def money_scope(state, trip, target: int) -> str:
    """歧义题记录实际结构，不能因正文出现相同数字就判为正确，也不代用户指定用途。"""
    values = []
    if (trip or {}).get("budget_cny") == target:
        values.append("全程")
    if state.get("pending_amount") == target:
        values.append("待确认")
    if any(e["category"] == "transport" and e["amount"] == target for e in state.get("expenses", [])):
        values.append("交通")
    return "口径冲突" if len(values)>1 else (values or ["缺少结构化记录"])[0]


def diagnose(batch):
    """分母固定，只读首份记录。资料可用性、答复正确与任务超时分别计数。"""
    counters = {name: Counter() for name in (
        "超时主因", "模型超时最后阶段", "M11咨询", "M02与M08金额", "P44全程预算",
        "Q07至Q09点评", "酒店工具提示超时", "报价题技术失败", "实际并发上限",
        "X02冲突解释", "P20日程交付")}
    sessions = set()
    for case in CASES:
        key = case["id"]
        for n in (1, 2, 3):
            row = score(case, n, batch)
            folder = batch / f"{key}-{n}"
            record = json.loads((folder/"result.json").read_text())
            sessions.add(row["sid"])
            counters["实际并发上限"][str(record.get("concurrency", "旧版未记录"))] += 1
            if row["status"] == "timeout":
                # 总时限取消时，最后一个调用未必是慢的那个，两个维度不能相加。
                last = (record["calls"] or [{}])[-1].get("phase", "未知")
                counters["模型超时最后阶段"][last] += 1
                cause = "整场240秒" if record.get("error")=="TimeoutError" else last
                counters["超时主因"][cause] += 1
            if key not in {"M11","M02","M08","P44","X02","P20"} and case["kind"] != "quote":
                continue
            failed = row["status"] in {"timeout", "stalled", "error"}
            session = json.loads((folder/"plans.json").read_text())[row["sid"]]
            state = session.get("budget_state") or {}
            if key == "X02":
                # “做不到”也可能解释正确。保留旧关键词得分，另列待人工核对的编号。
                label = "技术失败" if failed else (f"未命中待复核 X02-{n}" if row["failed"] else "命中主题词")
                counters["X02冲突解释"][label] += 1
            elif key == "P20":
                # 仅说明是否交付，追问是否必要必须回读原文，不能靠主题词臆断原因。
                delivered = session["stage"] == "completed" and fresh_completion(session["events"], 1)
                label = "技术失败" if failed else ("本轮已交付" if delivered else f"未交付待复核 P20-{n}")
                counters["P20日程交付"][label] += 1
            elif key == "M11":
                passed = not failed and preserved_advice(record["turns"], session["events"])
                counters["M11咨询"]["符合保留原方案要求" if passed else "未通过"] += 1
            elif key in {"M02", "M08", "P44"}:
                group = "P44全程预算" if key=="P44" else "M02与M08金额"
                kind = money_scope(state, session.get("trip_request"), case["budget_cny"])
                counters[group]["技术失败" if failed else kind] += 1
            elif failed:
                counters["报价题技术失败"][key] += 1
            elif key in {"Q07", "Q08", "Q09"}:
                states = [e["data"]["dianping"]["state"] for e in session["events"]
                          if e["event"] == "agent.tool" and e["data"].get("dianping")]
                counters["Q07至Q09点评"][states[-1] if states else "无点评事件"] += 1
            elif key in {"Q01","Q02","Q03","Q04","Q05"} and "超时" in row["answer"]:
                counters["酒店工具提示超时"][key] += 1
    assert len(sessions) == len(CASES)*3
    return counters


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batches", nargs="+", help="只读完整批次名，可同时指定相邻批次和首轮")
    names = parser.parse_args().batches
    print(json.dumps({name:diagnose(batch_path(name)) for name in names}, ensure_ascii=False, indent=2))
