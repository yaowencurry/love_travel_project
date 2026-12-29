"""只读补充评分。只给有正向证据的行为判通过，关键词、快照和旧分均不能单独证明成功。"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .diagnose import fresh_completion, preserved_advice
from .report import CASES, score
from .workspace import batch_path
from .observations import Observations


def schedule_text(days: list) -> str:
    """只查实际安排，排除标题、模型解释和旧版中已删除的景点。"""
    return " ".join(str(day.get(key, "")) for day in days for key in ("morning", "afternoon", "evening"))


def assess(key: str, turns: list, session: dict) -> str:
    """技术失败由调用者先处理。业务条件缺少语义证据时交给人工，不用命中率代替正确率。"""
    final = turns[-1]
    events = session["events"]
    if key in {"M11", "E03"}:
        if not preserved_advice(turns, events):
            return "未保留原行程"
        before, after = turns
        boundary = max((i for i, e in enumerate(events) if e["event"] == "agent.message"
                        and e["data"].get("role") == "user"), default=-1)
        if any(e["event"] == "agent.completed" for e in events[boundary+1:]):
            return "咨询重复交付"
        if not (before.get("result") and after.get("result") and session.get("result")
                and before["stage"] == after["stage"] == "completed" and before["trip"] == after["trip"]):
            return "正式结果或需求丢失"
        # 原始评分归档没有逐轮日期，尽量从会话快照核对，不能将空值相等当作证明。
        snapshots = session.get("snapshots", [])
        period = ((snapshots[-1].get("temporal_context") or {}).get("date_range") or {}) if snapshots else {}
        if not period:
            return "日期待人工核对"
        return "通过" if period.get("start") == "2027-03-20" and period.get("end") == "2027-03-21" else "咨询改动日期"
    if key in {"A03", "A05", "A07", "A10"}:
        topics = {"A03":"travel_date", "A05":"budget", "A07":"travel_date", "A10":"other"}
        items = (session.get("pending_decision") or {}).get("decision_items", [])
        if final["days"] or final["quotes"] or any(e["event"] == "agent.tool" and
                e["data"].get("tool") in {"dianping_search","quote_hotels","quote_transport"} for e in events):
            return "未经回答提前行动"
        if [i.get("topic") for i in items] != [topics[key]]:
            return "缺指定问题或多问"
        title = items[0].get("title", "")
        if key == "A03" and "入住" not in title:
            return "缺入住日期问题"
        if key == "A07" and "出发" not in title:
            return "缺出发日期问题"
        return "待核对过敏原问句" if key == "A10" else "通过"
    if key == "X02":
        # 同义解释需单独裁决，关键词遗漏不能直接算失败，出现关键词也不能证明理由正确。
        return "待核对跨城重叠解释"
    if key in {"P20", "P24", "P31", "P43", "P47"} and session.get("pending_decision"):
        return "待核对追问是否必要"
    if key.startswith("Q"):
        if final["days"] or final.get("result"):
            return "单项查询擅自排程"
        if key in {"Q07", "Q08", "Q09"}:
            channels = [e["data"]["dianping"]["state"] for e in events
                        if e["event"] == "agent.tool" and e["data"].get("dianping")]
            return "点评-" + (channels[-1] if channels else "无事件")
        if key in {"Q06","Q10"}:
            if final["quotes"] or any(e["event"]=="agent.tool" and e["data"].get("tool") in
                    {"agent_reach_search","xhs_cli_search","dianping_search"} for e in events):
                return "违反禁网"
            return "待核对禁网正文"
        return "有候选待核对硬条件" if any(q.get("offers") for q in final["quotes"]) else "无报价"
    if key.startswith("M"):
        if len(turns) != 2 or not final["days"] or final["stage"] != "completed" or not fresh_completion(events,2):
            return "未完成本轮改排"
        if key in {"M02","M08"}:
            # v1 的总额分保持不动。分项诊断要求区分上限和参考数。
            amount, purpose = (1000,"cap") if key=="M02" else (1800,"reference")
            expenses = (session.get("budget_state") or {}).get("expenses", [])
            if not any(e["category"]=="transport" and e["amount"]==amount and e["purpose"]==purpose for e in expenses):
                return "缺少正确交通分项"
        if key in {"M04","M05","M07","M10","M13","M15"}:
            if schedule_text(turns[0]["days"]) == schedule_text(final["days"]):
                return "改排复用旧日程"
            text = schedule_text(final["days"])
            anchors = {"M04":("瘦西湖",),"M05":("高铁","动车"),"M07":("博物",),"M10":("博物馆",),
                       "M13":("祖庙",),"M15":("栈桥",)}
            if not any(term in text for term in anchors[key]):
                return "逐日安排缺少目标"
            # 独立于产品校验。自动筛查只标记明确错误，不能用简单词表把语义判成通过。
            if key == "M15":
                if "栈桥" not in schedule_text(final["days"][:1]):
                    return "首日缺栈桥"
                if "栈桥" in schedule_text(final["days"][1:]):
                    return "待核对后续重复游览"
            if key == "M13" and "祖庙" not in final["days"][0].get("morning", ""):
                return "祖庙未排在上午"
            if key == "M07" and len(final["days"]) != 3:
                return "未增加一天"
            if key in {"M04", "M10"}:
                forbidden = "无锡|太湖" if key == "M04" else "龙门石窟"
                if re.search(forbidden, text):
                    return "待核对是否仍安排取消地点"
            if key == "M05" and "自驾" in text:
                return "待核对是否仍安排自驾"
            return "待核对禁止项及时间"
    return "待人工复核"


def audit(root: Path) -> dict:
    """按题号加重复序号保留失败。缺档或混用题库直接停止，不能缩小正式批次分母。"""
    results = {}
    seen = set()
    observations = Observations()
    for case in CASES:
        for n in (1, 2, 3):
            key = case["id"]
            name = f"{key}-{n}"
            row = score(case, n, root)
            folder = root / name
            rec = json.loads((folder/"result.json").read_text())
            if rec.get("case") != case or rec.get("run") != n or row["sid"] in seen:
                raise ValueError(f"{name} 有输入、重复序号或会话冲突，停止合并。")
            seen.add(row["sid"])
            observations.add(rec)
            session = json.loads((folder/"plans.json").read_text())[row["sid"]]
            if row["status"] in {"timeout","stalled","error"}:
                outcome = "首轮未成" if key.startswith("M") and len(rec["turns"]) < 2 else row["status"]
            else:
                outcome = assess(key, rec["turns"], session)
            results[name] = outcome
    manifest = root / "frozen" / "manifest.json"
    dates = json.loads(manifest.read_text())["dates"] if manifest.is_file() else None
    return {"批次":root.name, "分布":dict(Counter(results.values())), "观测":observations.report(),
            "日期预警":{k:v for k,v in dates.items() if v["past"] or v["relative"]} if dates else None,
            "逐题":results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    print(json.dumps(audit(batch_path(parser.parse_args().batch)),ensure_ascii=False,indent=2))
