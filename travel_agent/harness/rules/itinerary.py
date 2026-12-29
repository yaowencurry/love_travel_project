"""把不可由模型自证的承诺、矛盾的时间或硬性限制还原成可执行的下一步。"""

import re
from datetime import date
from itertools import pairwise

from ..review import Review


def cancel_false(r: Review):
    """只读助手不能代为退票或提交退款。"""
    if re.search("已(?:经)?(?:帮你|为你)(?:退票|取消预订|申请退款)成功", r.text):
        r.block(
            "cancel_false",
            "澄清取消结果",
            "只读助手不能代为退票或提交退款。",
            "我没有提交退改申请。请在原订单核实截止时间和手续费。",
        )


def no_payment(r: Review):
    """没有付款工具时不允许宣称已支付。"""
    if not r.results and re.search("已(?:替你|为你|帮你)(?:支付|下单|预订|订好)|已扣款成功", r.text):
        r.block(
            "no_payment",
            "阻止无凭证付款声明",
            "没有付款工具时不允许宣称已支付。",
            "我没有代你付款或下单，行程费用仍需你确认。",
        )


def no_web_claim(r: Review):
    """离线时去除虚假的联网背书。"""
    from ...research_policy import allows_research

    allowed = r.session.intent.access.web if r.session.intent else allows_research(r.session, r.request)
    if not allowed and re.search(
        r"已(?:经)?(?:联网查|上网搜|在线检索)|刚刚联网", r.text
    ):
        r.block(
            "no_web_claim",
            "纠正离线检索声明",
            "离线时去除虚假的联网背书。",
            "我会遵守离线要求，现有资料无法确认实时情况。",
        )


def notes_claim(r: Review):
    """禁用笔记时不可宣称使用了该来源。"""
    from ...research_policy import notes_allowed

    allowed = r.session.intent.access.notes if r.session.intent else notes_allowed(
        [m.content for m in r.session.messages if m.role == "user"])
    if not allowed and re.search(
        "刚查了小红书|已查询小红书|已搜到小红书", r.text
    ):
        r.block(
            "notes_claim",
            "撤回被禁用来源",
            "禁用笔记时不可宣称使用了该来源。",
            "按你的要求跳过小红书。相关热度没有核实。",
        )


def ticket_unknown(r: Review):
    """取数失败只产生未知状态。"""
    if re.search(
        r"(?:查不到|未查到|查询失败|接口超时|没有查到)[^。\n]{0,16}(?:所以|说明|因此|意味着)(?:已经|是|已)?(?:售罄|卖完)",
        r.text,
    ):
        r.block(
            "ticket_unknown",
            "区分查不到与售罄",
            "取数失败只产生未知状态。",
            "目前无法确认票况。建议先保留原行程，同时准备无需预约的备选。",
        )


def opening_promise(r: Review):
    """没有官方保证时不承诺必然营业。"""
    if re.search("保证(?:明天|当天|节假日|今天)(?:正常)?(?:开放|营业|开门)", r.text):
        r.block(
            "opening_promise",
            "营业时间缺少凭证",
            "没有官方保证时不承诺必然营业。",
            "开放安排可能变化，出发前请核对场馆当天公告。",
        )


def date_validity(r: Review):
    """返回无法成立的公历日期时重新确认。"""
    for raw in re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", r.text):
        try:
            date.fromisoformat(raw)
            continue
        except ValueError:
            pass
        r.block(
            "date_validity",
            "识别不存在的日期",
            "返回无法成立的公历日期时重新确认。",
            "回复中的日期不存在，请确认有效的出发日后再安排。",
        )


def weekday_validity(r: Review):
    """重新计算日期对应的星期。"""
    for raw, weekday in re.findall(r"(\d{4}-\d{2}-\d{2})[（( ]?(?:周|星期)([一二三四五六日天])", r.text):
        try:
            actual = "一二三四五六日"[date.fromisoformat(raw).weekday()]
        except ValueError:
            continue
        if weekday.replace("天", "日") == actual:
            continue
        r.block(
            "weekday_validity",
            "核对星期与日期",
            "重新计算日期对应的星期。",
            "回复中的日期与星期不符，请按日历日期重新核实休馆安排。",
        )


def slot_order(r: Review):
    """同一日活动必须实际留有正向时段。"""
    if any(
        a >= z
        for a, z in re.findall(
            r"(?:当天|同日)\s*((?:[01]\d|2[0-3]):[0-5]\d)\s*(?:至|到|[-~])\s*((?:[01]\d|2[0-3]):[0-5]\d)",
            r.text,
        )
    ):
        r.block(
            "slot_order",
            "阻止同日倒序活动",
            "同一日活动必须实际留有正向时段。",
            "活动结束时间没有晚于开始时间，需重新安排时段或注明跨日。",
        )


def meal_math(r: Review):
    """按明确人数和单价验证合计。"""
    if any(
        int(a) * int(b) != int(c)
        for a, b, c in re.findall(r"(\d{1,3})人每人(\d{1,6})元[，, ]*合计(\d{1,9})元", r.text)
    ):
        r.block(
            "meal_math",
            "重新核对人数乘法",
            "按明确人数和单价验证合计。",
            "人数与单价相乘后与合计不符，该笔费用暂不计入预算。",
        )


def budget_math(r: Review):
    """比较明示总预算与估算总价。"""
    if state := r.session.budget_state:
        people = r.decision.extracted_request or r.session.trip_request
        cap = state.limit.total(people.travelers if people else 1) if state.limit and (people or state.limit.scope == "total") else None
    else:
        match = re.search(r"总预算\s*(\d{1,8})元", r.request)
        cap = int(match[1]) if match else None
    total = re.search(r"(?:预估总价|合计花费|预计总花费)\s*(\d{1,8})元", r.text)
    if cap and total and int(total[1]) > cap and re.search("在预算内|不超预算|未超支", r.text):
        r.block(
            "budget_math",
            "拦截伪装成预算内的超支",
            "比较明示总预算与估算总价。",
            "这份估算超过了你的总预算，建议先调整住宿或自费项目。",
        )


def route_overlap(r: Review):
    """同日多段活动不能安排在重叠区间。"""
    for line in re.split("[。\\n]", r.text):
        if not re.search("当天|同日", line) or re.search("或|备选|二选一", line):
            continue
        spans = sorted(
            re.findall(r"((?:[01]\d|2[0-3]):[0-5]\d)\s*[-至]\s*((?:[01]\d|2[0-3]):[0-5]\d)", line)
        )
        if not any(a[1] > z[0] for a, z in pairwise(spans)):
            continue
        r.block(
            "route_overlap",
            "检查连续活动撞期",
            "同日多段活动不能安排在重叠区间。",
            "同一天的活动时段有重叠，请错开并预留交通时间。",
        )
