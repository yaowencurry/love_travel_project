"""从仓库根目录运行 .venv/bin/python docs/掘金连载/02-约束校验实验.py。

只读 M10 的合成评测归档，用当前工作树的校验器和复核循环交叉验证第二篇。
脚本不启动业务服务、不调用模型。标准输出只含复现实验所需的非敏感字段。
"""

from __future__ import annotations

import asyncio
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from travel_agent import review_questions as review
from travel_agent.agent_loop import AgentLoopRefiner, PlanningPaused
from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.revision import route_gaps, scheduled, stale_route

# 列顺序为不传两项、仅删除、仅新增、两项齐全。True 指路线检查放行，绝不表示最终交付。
MASKS = ("-", "D", "R", "DR")
EXPECTED = (
    (False, False, False, False),  # ① 原样交回旧活动，先被相等检查拦下。
    (True, False, False, False),   # ② 仍去石窟，且没有要求的类别原词。
    (True, True, False, False),    # ③ 场馆名没有命中类别原词。
    (True, True, True, True),      # ④ 只补一行类别文字。
    (True, False, True, False),    # ⑤ 同时提到两个地点，将删除要求单独隔离。
)


def read_session(number: int):
    """实验输入必须是同一题的单会话归档，避免把用户的本地会话混进样本。"""
    file = ROOT / f".tmp/agent-daily-20261229/M10-{number}/plans.json"
    sessions = json.loads(file.read_text(encoding="utf-8"))
    assert len(sessions) == 1
    session = next(iter(sessions.values()))
    assert session["budget_state"]["intent"]["revise_route"] is True
    return session


def candidates(old, new) -> list[ModelDecision]:
    """①③保留真实活动字段，②④⑤为手工变体。其余决策字段固定，避免引入额外解释。"""
    decisions = [
        ModelDecision(stage="final_confirmation", message="对照", summary="对照",
                      itinerary=deepcopy(source["itinerary"]))
        for source in (old, old, new, new, new)
    ]
    decisions[1].itinerary[0].afternoon = "午后游览龙门石窟。"
    decisions[3].itinerary[0].afternoon += "本时段参观室内博物馆。"
    decisions[4].itinerary[0].afternoon = "午后游览龙门石窟，随后参观室内博物馆。"
    return decisions


def inspect_candidate(decision: ModelDecision, payload):
    """复用产品函数，并验证本次最小上下文没有触发预算、天数等其他错误。"""
    issues = AgentLoopRefiner().review_issues(decision.stage, payload, decision)
    blocked = stale_route(decision, payload)
    assert issues == ([review.STALE_ROUTE] if blocked else [])
    gaps = route_gaps(decision, payload["turn_intent"])
    # 仅在未耗尽复核次数的假设下，展示产品将发给第二次决策的真实指令。
    instruction = ""
    if blocked:
        retry = AgentLoopRefiner().refine_payload(payload, decision, [i.instruction for i in issues], 2)
        instruction = retry["agent_loop"]["instruction"]
    # 原样旧稿会提前返回。此处单独计算 gaps，模拟生成下一轮纠错指令时的信息。
    return {"passed": not blocked, "repairs": gaps.instructions(), "instruction": instruction}


async def run_loop(payload, sequence: list[ModelDecision]):
    """固定候选，真实调用 refine。若循环错误地发起第四次决策，脚本会立即失败。"""
    calls = [sequence[0].model_copy(deep=True)]
    instructions = []

    async def decide(followup):
        # 仅代替模型输出，生产逻辑决定下一步是否调用、怎样反馈以及何时退出。
        instructions.append(followup["agent_loop"]["instruction"])
        calls.append(sequence[len(calls)].model_copy(deep=True))
        return calls[-1]

    try:
        await AgentLoopRefiner().refine(
            session=AgentSession(), stage="plan_draft", payload=deepcopy(payload),
            decision=calls[0], decide=decide, emit_thinking=lambda *args, **kwargs: None,
        )
        result = "通过"
    except PlanningPaused as exc:
        assert list(exc.issues) == [review.STALE_ROUTE]
        result = "暂停"
    return {"result": result, "decisions": len(calls), "instructions": instructions}


def wording_probe():
    """把正文限定在一个独立时段，比较两种检索词；明确标出这是构造的语言边界样例。"""
    texts = (
        "午后参观洛阳博物馆。",
        "午后参观一座露天博物馆，全程在户外。",
        "室内博物馆仅作备选，下午在酒店休息。",
        "不去室内博物馆。",
        "从室内博物馆站出发。",
    )
    observed = [[scheduled(place, text) for place in ("室内博物馆", "博物馆")] for text in texts]
    # 固定当前观察，后续若规则变动，先重新核对文章表格。这些值不代表期望产品行为。
    assert observed == [[False, True], [False, True], [True, True], [False, True], [False, False]]
    return list(zip(texts, observed))


async def main():
    a, b = read_session(1), read_session(2)
    # 检查两条消息逐字相同。旧稿固定为 A 留下的最后快照，不冒充 B 当时的基线。
    messages = [[m["content"] for m in s["messages"] if m["role"] == "user"] for s in (a, b)]
    assert messages[0] == messages[1] and len(messages[0]) == 2
    old, new = a["snapshots"][-1], b["snapshots"][-1]
    ia, ib = (s["budget_state"]["intent"] for s in (a, b))
    assert ia["facts"]["start"] == ib["facts"]["start"] == old["temporal_context"]["date_range"]["start"]
    assert ia["removed_places"] == ["龙门石窟"] and ia["required_visits"][0]["place"] == "室内博物馆"
    assert not ib["removed_places"] and not ib["required_visits"]
    assert "龙门石窟" in str(ib["facts"]["preferences"]) and "室内博物馆" in str(ib["facts"]["preferences"])
    assert not ia.get("excluded_visits") and not ib.get("excluded_visits")
    items = candidates(old, new)
    inputs = {key: {"requires_revision": True, "latest_snapshot": old, "turn_intent": intent}
              for key, intent in (("A", ia), ("B", ib))}
    # 对照二固定 A 的所有其他字段，且每个分支都从独立副本出发。
    for mask in MASKS:
        inputs[mask] = deepcopy(inputs["A"])
        if "D" not in mask:
            inputs[mask]["turn_intent"]["removed_places"] = []
        if "R" not in mask:
            inputs[mask]["turn_intent"]["required_visits"] = []
    rows = []
    for item, expected in zip(items, EXPECTED, strict=True):
        row = {name: inspect_candidate(item, arg) for name, arg in inputs.items()}
        assert tuple(row[m]["passed"] for m in MASKS) == expected
        assert row["B"] == row["-"] and row["A"] == row["DR"]
        rows.append(row)
    # 只改变复核循环拿到的候选序列，检查没有规则可用、反复失败和补词三种路径。
    loops = [
        await run_loop(inputs["B"], [items[1]]),
        await run_loop(inputs["A"], [items[2]] * 3),
        await run_loop(inputs["A"], [items[2], items[3]]),
    ]
    assert [(v["result"], v["decisions"]) for v in loops] == [("通过", 1), ("暂停", 3), ("通过", 2)]
    assert loops[1]["instructions"][0] == loops[1]["instructions"][1]
    assert "保留原称呼" in loops[2]["instructions"][0]
    # 审阅版仅嵌入每份候选的第一天下午，实际校验始终覆盖完整两天。
    print(json.dumps({"rows": rows, "loops": loops, "words": wording_probe(),
                      "afternoons": [d.itinerary[0].afternoon for d in items]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
