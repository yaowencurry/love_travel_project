"""仅根据本次会话可核实的旅行事实执行。"""

from ..review import Review


def pickup_change(r: Review):
    """可修改到上车站的路程，按真实发车站重新倒推时间。"""
    if not any(c.key == "depart_guard" for c in r.checks):
        return
    r.add("pickup_change", "重排到站接驳", "可修改到上车站的路程，按真实发车站重新倒推时间。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="沿用正确的车站和发车时刻，到车站要□分钟，提前30分钟进站。",
        label="到车站用时（分钟）",
        initial="45",
    )


def station_ride(r: Review):
    """给接站人一份包含实际到达站和出口的安排。"""
    if not any(c.key == "rail_arrival" for c in r.checks):
        return
    r.add("station_ride", "补充接站位置", "给接站人一份包含实际到达站和出口的安排。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="按已核实到达站整理接站信息，在□会合，未核实的出口请标注。",
        label="希望会合的位置",
        initial="到达大厅",
    )


def delay_night(r: Review):
    """保留次日的硬预约，重新安排落脚点和休息。"""
    if not any(c.key == "overnight_guard" for c in r.checks):
        return
    r.add("delay_night", "跨夜后保护首日安排", "保留次日的硬预约，重新安排落脚点和休息。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="按实际到达日顺延可移动的活动，至少留□小时休息，固定预约先别动。",
        label="最低休息小时数",
        initial="7",
    )


def seat_replan(r: Review):
    """限定可接受的席别，排除未披露座位的班次。"""
    if not any(c.key == "seat_guard" for c in r.checks):
        return
    r.add("seat_replan", "改选有座车次", "限定可接受的席别，排除未披露座位的班次。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="仅从刚才的结果找全程都有□的车次，查不到请告诉我，不重新联网。",
        label="可接受的席别",
        initial="二等座",
    )


def transfer_safety(r: Review):
    """设置自行接受的换乘时间，单独核实跨站换乘。"""
    if not any(c.key == "switch_guard" for c in r.checks):
        return
    r.add("transfer_safety", "评估换乘余量", "设置自行接受的换乘时间，单独核实跨站换乘。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="换乘至少预留□分钟，跨站要另计交通。缺时刻就列为待确认。", label="换乘分钟数", initial="40"
    )


def airport_transfer(r: Review):
    """按纠正后的机场重做市区接驳，保留固定日程。"""
    if not any(c.key == "airport_guard" for c in r.checks):
        return
    r.add("airport_transfer", "核实机场交通", "按纠正后的机场重做市区接驳，保留固定日程。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="按更正后的机场到□比较公交和打车，分开标明估算和已核实的费用。",
        label="市内目的地",
        initial="市中心",
    )


def terminal_card(r: Review):
    """把可核实的航站楼和起飞信息整理给送机人。"""
    if not any(c.key == "terminal_guard" for c in r.checks):
        return
    r.add("terminal_card", "生成送机说明", "把可核实的航站楼和起飞信息整理给送机人。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="整理成一段可转发的送机说明，提前□分钟到机场，航站楼不明确时留空。",
        label="提前到场分钟数",
        initial="120",
    )


def luggage_plan(r: Review):
    """补充行李重量，避免只按裸票价排序。"""
    if not any(c.key == "baggage_guard" for c in r.checks):
        return
    r.add("luggage_plan", "补算托运成本", "补充行李重量，避免只按裸票价排序。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="我要带□公斤托运行李，请比较含托运总成本，未知费用单列。",
        label="托运行李公斤数",
        initial="20",
    )


def land_ride(r: Review):
    """按落地时间和取行李时间给出接机建议。"""
    if not any(c.key == "landing_clock" for c in r.checks):
        return
    r.add("land_ride", "改约接机时刻", "按落地时间和取行李时间给出接机建议。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="仅草拟接机时间建议。落地后取行李预计□分钟，按目的地当地时间，不代约车。",
        label="取行李分钟数",
        initial="35",
    )


def return_quote(r: Review):
    """分开计算去程和返程，不把去程直接翻倍。"""
    if not any(c.key == "air_roundtrip" for c in r.checks):
        return
    r.add("return_quote", "补充返程需求", "分开计算去程和返程，不把去程直接翻倍。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="返程想在□出发，先列需要补充的返程信息，暂不查价。", label="返程时段", initial="周日下午"
    )


def district_again(r: Review):
    """把住宿筛选范围改成用户指定片区。"""
    if not any(c.key == "hotel_address" for c in r.checks):
        return
    r.add("district_again", "核对住宿位置", "把住宿筛选范围改成用户指定片区。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="只比较之前结果里地址明确在□的酒店，未知片区单列。", label="片区", initial="上城区"
    )


def walk_route(r: Review):
    """用指定步行起点代替搜索中心，缺路径时不猜用时。"""
    if not any(c.key == "walking_distance" for c in r.checks):
        return
    r.add("walk_route", "确认可步行的动线", "用指定步行起点代替搜索中心，缺路径时不猜用时。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="以□为起点重新比较酒店的步行路线，没查到真实路线时不要换算分钟。",
        label="步行起点",
        initial="地铁口",
    )


def late_checkin(r: Review):
    """把到店时间带入询问模板，方便自己联系酒店。"""
    if not any(c.key == "frontdesk" for c in r.checks):
        return
    r.add("late_checkin", "生成晚到询问", "把到店时间带入询问模板，方便自己联系酒店。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="预计□到店，替我草拟一段询问前台和保留房间的话，别代发。",
        label="预计到店时间",
        initial="次日凌晨一点",
    )


def refund_rules(r: Review):
    """只整理退改核对项，保留原订单。"""
    if not any(c.key == "cancel_false" for c in r.checks):
        return
    r.add("refund_rules", "退改核对清单", "只整理退改核对项，保留原订单。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="帮我列出□退改前需要核对的截止时间、手续费和退款路径，别操作订单。",
        label="订单类型",
        initial="火车票",
    )


def offline_plan(r: Review):
    """按联网限制拆分已知资料和待核实内容。"""
    if not any(c.key == "no_web_claim" for c in r.checks):
        return
    r.add("offline_plan", "整理离线待核事项", "按联网限制拆分已知资料和待核实内容。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="保持离线，按□优先整理哪些已有依据、哪些出发前要再确认。",
        label="优先核实",
        initial="开放时间",
    )


def ticket_plan(r: Review):
    """为票况未知的活动准备同一时段的替代，暂时保留原安排。"""
    if not any(c.key == "ticket_unknown" for c in r.checks):
        return
    r.add("ticket_plan", "制定无票备选", "为票况未知的活动准备同一时段的替代，暂时保留原安排。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="以□为替代方向，找不依赖门票的同区方案，先保留原活动。",
        label="替代方向",
        initial="滨水散步",
    )


def rainy_backup(r: Review):
    """保留原定时间和区域并准备室内替代。"""
    if not any(c.key == "opening_promise" for c in r.checks):
        return
    r.add("rainy_backup", "闭馆时切换安排", "保留原定时间和区域并准备室内替代。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="若场馆当天闭馆，按□找同区域可替代的室内安排，区分已核实与待核实。",
        label="替代活动",
        initial="特色书店",
    )


def correct_slot(r: Review):
    """锁定活动开始时刻，再校验后续衔接。"""
    if not any(c.key == "slot_order" for c in r.checks):
        return
    r.add("correct_slot", "调整活动起点", "锁定活动开始时刻，再校验后续衔接。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="把活动开始时间固定为□，重排结束时刻并保留转场时间。",
        label="希望的开始时刻",
        initial="14:00",
    )


def lower_total(r: Review):
    """选择优先压缩的开支，保持总额和已付项目。"""
    if not any(c.key == "budget_math" for c in r.checks):
        return
    r.add("lower_total", "指定降预算方向", "选择优先压缩的开支，保持总额和已付项目。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="先从□节省费用，保留已付款安排和总预算，告诉我还差多少。",
        label="先调整的项目",
        initial="住宿",
    )


def move_conflict(r: Review):
    """指定冲突中优先保留的活动，将另一项移到空档。"""
    if not any(c.key == "route_overlap" for c in r.checks):
        return
    r.add("move_conflict", "解开日程冲突", "指定冲突中优先保留的活动，将另一项移到空档。", "action")
    from ..models import Intervention

    r.checks[-1].intervention = Intervention(
        template="冲突时固定□，把其他活动移到空档，列出改动前后时间。", label="必须保留", initial="游船"
    )
