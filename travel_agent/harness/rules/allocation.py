"""把用户要求翻译为局部旅行任务。只注册匹配项，执行顺序由依赖关系决定。"""

import re
from datetime import timedelta

from ...deals.compare import money
from ..planner import Planner
from ..routing import Work


def overnights(w: Work):
    """按入住区间生成住宿夜，避免把退房日重复计费。"""
    if w.source.query.kind != "hotel" or not (
        re.search(r"按晚安排|每晚住哪|逐晚安排|中间换酒店|连住期间|整日游|全天游|住完", w.text)
    ):
        return

    def solve(p: Planner):
        return (
            "、".join(
                str(p.query.start + timedelta(days=i)) for i in range((p.query.end - p.query.start).days)
            )
            + " 入住，不含退房日"
        )

    w.planner.add("overnights", "逐晚落脚清单", solve, ())


def move_day(w: Work):
    """拆分连住段时废弃原总价，标出交接日期。"""
    if w.source.query.kind != "hotel" or not (m := re.search(r"住完\s*(\d{1,2})\s*晚后换", w.text)):
        return

    def solve(p: Planner):
        n = int(m[1])
        return (
            "换店日期 " + str(p.query.start + timedelta(days=n)) + "，分段重新核价，原整段价格不适用"
            if 0 < n < (p.query.end - p.query.start).days
            else "换店点不在住宿区间内"
        )

    w.planner.add("move_day", "换酒店交接", solve, ("overnights",))


def luggage_gap(w: Work):
    """将两家酒店的交接空档转换为行李寄存需求。"""
    if w.source.query.kind != "hotel" or not (
        m := re.search(
            r"退房\s*([01]\d|2[0-3]):([0-5]\d)[，, ]*新店\s*([01]\d|2[0-3]):([0-5]\d)入住", w.text
        )
    ):
        return

    def solve(p: Planner):
        a, b, c, d = map(int, m.groups())
        gap = (c - a) * 60 + d - b
        return f"两店间隔 {gap} 分钟，先询问行李寄存" if gap > 0 else "入住与退房无空档，另留交通时间"

    w.planner.add("luggage_gap", "换店寄存窗口", solve, ())


def full_days(w: Work):
    """先扣除入住和退房日再选整日游日期。"""
    if w.source.query.kind != "hotel" or not (re.search(r"整日游|全天游", w.text)):
        return

    def solve(p: Planner):
        return (
            "可安排整天活动："
            + "、".join(
                str(p.query.start + timedelta(days=i)) for i in range(1, (p.query.end - p.query.start).days)
            )
            if (p.query.end - p.query.start).days > 1
            else "首尾两天需安排进出，暂无完整中间日"
        )

    w.planner.add("full_days", "完整游览日", solve, ("overnights",))


def remaining_cap(w: Work):
    """按互斥住宿方案分别扣款，不把候选相加。"""
    if w.source.query.kind != "hotel" or not (
        m := re.search(r"(?:旅行总预算|整趟预算|全程总预算)\s*(\d{1,7})\s*元", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                "余 " + money(int(m[1]) * 100 - o.total)
                if int(m[1]) * 100 >= o.total
                else "超出 " + money(o.total - int(m[1]) * 100)
            )
        )

    w.planner.add("remaining_cap", "住宿后剩余资金", solve, ())


def reserve_cash(w: Work):
    """总预算的备用金不能被行程消费占用。"""
    if w.source.query.kind != "hotel" or not (m := re.search(r"(?:留出|预留)\s*(\d{1,2})%备用金", w.text)):
        return

    def solve(p: Planner):
        cap = re.search(r"(?:旅行总预算|整趟预算|全程总预算)\s*(\d{1,7})\s*元", w.text)
        if not cap:
            return ""
        return p.each(lambda o: "扣除住宿与备用金后 " + money(int(cap[1]) * (100 - int(m[1])) - o.total))

    w.planner.add("reserve_cash", "扣除紧急备用金", solve, ("remaining_cap",))


def meals_allowance(w: Work):
    """扣除房费再按实际成人数和就餐次数分配到分。"""
    if w.source.query.kind != "hotel" or not (m := re.search(r"剩下全用来吃\s*([1-9]\d?)\s*顿", w.text)):
        return

    def solve(p: Planner):
        cap = re.search(r"(?:旅行总预算|整趟预算|全程总预算)\s*(\d{1,7})\s*元", w.text)
        if not cap:
            return ""
        return p.each(
            lambda o: (
                "每人每餐最多 " + money(max(0, int(cap[1]) * 100 - o.total) // (p.query.adults * int(m[1])))
            )
        )

    w.planner.add("meals_allowance", "每餐可用上限", solve, ("remaining_cap",))


def split_stay(w: Work):
    """整间报价按同行人数分摊并保留尾差。"""
    if w.source.query.kind != "hotel" or not (
        re.search(r"(?:房费|住宿费)(?:大家|按人)?(?:平摊|均摊|AA)", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                f"每人 {money(o.total // p.query.adults)}，另有 {o.total % p.query.adults} 分尾差由付款人承担"
            )
        )

    w.planner.add("split_stay", "同行房费均摊", solve, ())


def shared_refund(w: Work):
    """垫付人只向其他同行人收回其份额。"""
    if w.source.query.kind != "hotel" or not (re.search(r"(?:我|一人)垫付全部房费", w.text)):
        return

    def solve(p: Planner):
        return p.each(lambda o: "垫付人应收回 " + money(o.total // p.query.adults * (p.query.adults - 1)))

    w.planner.add("shared_refund", "垫付结算", solve, ("split_stay",))


def shuttle_cost(w: Work):
    """用户自报的接送车费按趟加入估算，不计入平台报价。"""
    if w.source.query.kind != "hotel" or not (
        m := re.search(r"酒店接送单程\s*(\d{1,5})\s*元[，, ]*(往返|单程)", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: "含接送估算 " + money(o.total + int(m[1]) * 100 * (2 if m[2] == "往返" else 1))
        )

    w.planner.add("shuttle_cost", "含接送的落地成本", solve, ())


def extra_bed(w: Work):
    """按整段住宿核算增值服务，不承诺房型支持。"""
    if w.source.query.kind != "hotel" or not (m := re.search(r"加床每晚\s*(\d{1,5})\s*元", w.text)):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                "加床可用时预计 "
                + money(o.total + int(m[1]) * 100 * (p.query.end - p.query.start).days)
                + "，需确认房型"
            )
        )

    w.planner.add("extra_bed", "加床后房费", solve, ())


def hotel_trade(w: Work):
    """按已披露评分比较从最低价升至最高分的成本。"""
    if w.source.query.kind != "hotel" or not (re.search(r"升级口碑|住好一点多花", w.text)):
        return

    def solve(p: Planner):
        rated = [o for o in p.rows if o.score]
        if len(rated) < 2:
            return ""
        a = min(rated, key=lambda o: o.total)
        b = max(rated, key=lambda o: (o.score, -o.total))
        return (
            "最低价已是最高分"
            if a.score == b.score
            else f"从{a.title}到{b.title}，多花 {money(b.total - a.total)}，评分高 {b.score - a.score:.1f}"
        )

    w.planner.add("hotel_trade", "升级房差价回报", solve, ())


def backup_hotel(w: Work):
    """排除同酒店不同房型后选择预算影响最小的替补。"""
    if w.source.query.kind != "hotel" or not (
        re.search(r"(?:首选|第一家)(?:满房|售罄|没房)|住宿备选", w.text)
    ):
        return

    def solve(p: Planner):
        a = p.rows[0]
        others = [o for o in p.rows if o.title != a.title]
        if not others:
            return "没有其他独立酒店，需重新查询"
        b = min(others, key=lambda o: abs(o.total - a.total))
        return f"若{a.title}不可用，改看{b.title}，全程差额 {money(abs(a.total - b.total))}，需核实房态"

    w.planner.add("backup_hotel", "主选不可用时的替补", solve, ())
