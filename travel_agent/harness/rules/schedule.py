"""把用户要求翻译为局部旅行任务。只注册匹配项，执行顺序由依赖关系决定。"""

import re
from datetime import timedelta

from ...deals.compare import money
from ..planner import Planner, clock, show
from ..routing import Work


def arrival_window(w: Work):
    """按实际抵达日期和时间安排接站，跨夜班次归到次日。"""
    if w.source.query.kind != "train" or not (re.search(r"接站|到站后|抵达后", w.text)):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: f"{o.arrival} {show(clock(o.reach))} 到站" if o.arrival and clock(o.reach) else ""
        )

    w.planner.add("arrival_window", "接站时间表", solve, ())


def exit_buffer(w: Work):
    """先解析到站日，再加入用户提供的出站耗时。"""
    if w.source.query.kind != "train" or not (
        m := re.search(r"(?:到站后|抵达后)出站(?:需要|要|预留)?\s*(\d{1,3})\s*分钟", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                show(clock(o.reach) + timedelta(minutes=int(m[1]))) + " 后在出口会合"
                if clock(o.reach)
                else ""
            )
        )

    w.planner.add("exit_buffer", "接人等候起点", solve, ("arrival_window",))


def last_bus(w: Work):
    """按出发日末班时限扣除出站时间，跨夜另选接驳。"""
    if w.source.query.kind != "train" or not (
        m := re.search(r"末班车当日\s*([01]\d|2[0-3]):([0-5]\d)", w.text)
    ):
        return

    def solve(p: Planner):
        buffer = re.search(r"出站(?:需要|要|预留)?\s*(\d{1,3})\s*分钟", w.text)
        if not buffer:
            return ""
        return p.each(
            lambda o: (
                ""
                if not clock(o.reach)
                else "可衔接"
                if clock(o.reach).date() == p.query.start
                and clock(o.reach).hour * 60 + clock(o.reach).minute + int(buffer[1])
                < int(m[1]) * 60 + int(m[2])
                else "改选其他接驳"
                if clock(o.reach)
                else ""
            )
        )

    w.planner.add("last_bus", "末班接驳可行性", solve, ("exit_buffer",))


def station_start(w: Work):
    """合并市内交通与进站缓冲，保留前一晚日期。"""
    if w.source.query.kind != "train" or not (
        m := re.search(r"到车站要\s*(\d{1,3})\s*分钟[，, ]*提前\s*(\d{1,3})\s*分钟进站", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                show(clock(o.leave) - timedelta(minutes=int(m[1]) + int(m[2]))) + " 前出门"
                if clock(o.leave)
                else ""
            )
        )

    w.planner.add("station_start", "倒推出门时间", solve, ())


def train_food(w: Work):
    """按发车日午晚饭时刻判断是否需要提前备餐。"""
    if w.source.query.kind != "train" or not (re.search(r"车上(?:吃饭|午餐|晚餐)", w.text)):
        return

    def solve(p: Planner):
        h = 18 if "晚餐" in w.text else 12
        return (
            p.each(
                lambda o: (
                    "提前备餐"
                    if clock(o.leave) <= clock(o.leave).replace(hour=h, minute=0) <= clock(o.reach)
                    else "当天该餐可在车外安排"
                )
            )
            if all(clock(o.leave) and clock(o.reach) for o in p.rows[:3])
            else ""
        )

    w.planner.add("train_food", "车上用餐安排", solve, ())


def daytime(w: Work):
    """用抵达时刻限制首日可排活动，不把次日到达算进首日。"""
    if w.source.query.kind != "train" or not (
        m := re.search(r"(?:到站后|抵达后)玩到\s*([01]\d|2[0-3]):([0-5]\d)", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                f"最多 {max(0, int(m[1]) * 60 + int(m[2]) - clock(o.reach).hour * 60 - clock(o.reach).minute)} 分钟，另扣接驳"
                if clock(o.reach) and clock(o.reach).date() == p.query.start
                else "跳过首日游览"
                if clock(o.reach)
                else ""
            )
        )

    w.planner.add("daytime", "首日游玩窗口", solve, ("arrival_window",))


def rail_frontier(w: Work):
    """排除用时更长且票价更高的选项后再比较。"""
    if w.source.query.kind != "train" or not (re.search(r"省时和省钱|省钱和省时", w.text)):
        return

    def solve(p: Planner):
        valid = [o for o in p.rows if o.duration and o.duration > 0]
        return (
            "、".join(
                o.title
                for o in valid
                if not any(
                    (a.duration < o.duration or a.total < o.total)
                    and a.duration <= o.duration
                    and a.total <= o.total
                    for a in valid
                )
            )
            + " 在耗时和价格上各有优势或并列"
            if valid
            else ""
        )

    w.planner.add("rail_frontier", "时间票价折中", solve, ())


def air_board(w: Work):
    """按航站楼和起飞时间倒排建议到达时刻。"""
    if w.source.query.kind != "flight" or not (m := re.search(r"提前\s*(\d{1,3})\s*分钟到机场", w.text)):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                f"{o.departure} {o.terminal} "
                + show(clock(o.leave) - timedelta(minutes=int(m[1])))
                + " 前到场"
                if clock(o.leave) and o.departure
                else ""
            )
        )

    w.planner.add("air_board", "起飞前到场计划", solve, ())


def airport_hotel(w: Work):
    """核对首班接送能否满足到场提前量，必要时提议前夜住宿。"""
    if w.source.query.kind != "flight" or not (
        m := re.search(r"最早\s*([01]\d|2[0-3]):([0-5]\d)到", w.text)
    ):
        return

    def solve(p: Planner):
        gap = re.search(r"提前\s*(\d{1,3})\s*分钟到机场", w.text)
        if not gap:
            return ""
        return p.each(
            lambda o: (
                (
                    "考虑前夜住机场附近"
                    if clock(o.leave).hour * 60 + clock(o.leave).minute - int(gap[1])
                    < int(m[1]) * 60 + int(m[2])
                    else "按原出发点出行可行"
                )
                if clock(o.leave)
                else ""
            )
        )

    w.planner.add("airport_hotel", "早班机前夜住宿判断", solve, ("air_board",))


def bag_claim(w: Work):
    """根据落地时间和提取行李耗时推算接机起点。"""
    if w.source.query.kind != "flight" or not (
        m := re.search(r"取行李(?:预计|要|需)\s*(\d{1,3})\s*分钟", w.text)
    ):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                f"{o.arrival} {o.arrival_terminal} "
                + show(clock(o.reach) + timedelta(minutes=int(m[1])))
                + " 后再安排车辆"
                if clock(o.reach)
                else ""
            )
        )

    w.planner.add("bag_claim", "落地后取行李", solve, ())


def checkin_midnight(w: Work):
    """凌晨抵达提示核实前一晚房态和晚到保留，不替用户加订。"""
    if w.source.query.kind != "flight" or not (re.search(r"落地后(?:去酒店|住酒店|入住)", w.text)):
        return

    def solve(p: Planner):
        return p.each(
            lambda o: (
                "向酒店核实 "
                + str(clock(o.reach).date() - timedelta(days=int(clock(o.reach).hour < 6)))
                + " 入住及晚到保留"
                if clock(o.reach)
                else ""
            )
        )

    w.planner.add("checkin_midnight", "夜航入住日期", solve, ())


def time_value(w: Work):
    """按最快和最低价的实际差异换算每节约一小时的增量。"""
    if w.source.query.kind != "flight" or not (re.search(r"快一点要多花|节省一小时|时间成本", w.text)):
        return

    def solve(p: Planner):
        rows = [o for o in p.rows if o.duration and o.duration > 0]
        if len(rows) < 2:
            return ""
        low = min(rows, key=lambda o: o.total)
        fast = min(rows, key=lambda o: (o.duration, o.total))
        return (
            "最低价也最省时"
            if fast.duration == low.duration
            else f"从{low.title}换到{fast.title}，每节省一小时多花 {money(round((fast.total - low.total) * 60 / (low.duration - fast.duration)))}"
        )

    w.planner.add("time_value", "节约时间的实际成本", solve, ())
