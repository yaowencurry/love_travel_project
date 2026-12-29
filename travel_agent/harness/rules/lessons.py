"""仅解析用户已说明的旅行事实。"""

import re

from ..memory import Brief


def missing_supply(b: Brief):
    """上一轮票况取数失败后不能把未知当作售罄或已开放。"""
    if b.saw("ticket_unknown") and re.search(r"门票|票况|订票", b.text):
        b.remember(
            "missing_supply",
            "记住未核实的票况",
            "先保留原时段并列出免预约备选，未获得有效来源前不能判断售罄。",
        )


def learn_station(b: Brief):
    """本会话先前发生“纠正上错车站风险”时，在相关追问中复用纠正依据。"""
    if b.saw("depart_guard") and re.search(r"上车站", b.text):
        b.remember(
            "learn_station",
            "保留出发站核对要求",
            "先从原班次读取完整站名再做接驳，不能用城市中心替代实际出发站。",
        )


def learn_arrival(b: Brief):
    """本会话先前发生“复核下车地点”时，在相关追问中复用纠正依据。"""
    if b.saw("rail_arrival") and re.search(r"下车", b.text):
        b.remember(
            "learn_arrival", "下车后重算市内路线", "先核对上一程到达站，撤销由错误车站推算的交通时长。"
        )


def learn_train_clock(b: Brief):
    """本会话先前发生“复核发车时刻”时，在相关追问中复用纠正依据。"""
    if b.saw("departure_clock") and re.search(r"出门", b.text):
        b.remember(
            "learn_train_clock",
            "发车变化后倒排出门",
            "按已核实发车时刻倒推，出门时间需扣除进站和去车站两段时间。",
        )


def learn_midnight(b: Brief):
    """本会话先前发生“跨夜不能当日到达”时，在相关追问中复用纠正依据。"""
    if b.saw("overnight_guard") and re.search(r"第一晚", b.text):
        b.remember(
            "learn_midnight",
            "用实际抵达日校正住宿",
            "先确认实际抵达的日历日，凌晨入住要向酒店确认是否需预订前夜。",
        )


def learn_seat(b: Brief):
    """本会话先前发生“撤回无依据的座席承诺”时，在相关追问中复用纠正依据。"""
    if b.saw("seat_guard") and re.search(r"座位", b.text):
        b.remember(
            "learn_seat", "沿用未证实的座席限制", "仅从这趟车已披露的席别选择，票价不能作为有座的证明。"
        )


def learn_change(b: Brief):
    """本会话先前发生“核对换乘次数”时，在相关追问中复用纠正依据。"""
    if b.saw("switch_guard") and re.search(r"中转", b.text):
        b.remember(
            "learn_change",
            "换乘不足时保留直达备选",
            "把不同车站之间的转场单列；换乘余量没有依据时保留直达备选。",
        )


def learn_duration(b: Brief):
    """本会话先前发生“核对列车实际耗时”时，在相关追问中复用纠正依据。"""
    if b.saw("duration_guard") and re.search(r"路上", b.text):
        b.remember(
            "learn_duration",
            "复算途中能用的时间",
            "以已核实总时长为上限，扣除换乘和上下车时间后再安排途中活动。",
        )


def learn_airport(b: Brief):
    """本会话先前发生“纠正机场混淆”时，在相关追问中复用纠正依据。"""
    if b.saw("airport_guard") and re.search(r"接机", b.text):
        b.remember(
            "learn_airport",
            "机场更正后重查接送范围",
            "先核实到达机场代码，再判断接机服务是否覆盖，不能沿用其他机场的价格。",
        )


def learn_terminal(b: Brief):
    """本会话先前发生“核对值机航站楼”时，在相关追问中复用纠正依据。"""
    if b.saw("terminal_guard") and re.search(r"送机", b.text):
        b.remember(
            "learn_terminal",
            "核实航站楼后再约车",
            "按实际航班出发航站楼确认下客区域，未披露的信息请向机场核实。",
        )


def learn_bags(b: Brief):
    """本会话先前发生“不承诺免费托运”时，在相关追问中复用纠正依据。"""
    if b.saw("baggage_guard") and re.search(r"机票", b.text):
        b.remember(
            "learn_bags",
            "含行李的票价比较",
            "对比时单列行李费用和免费额度，未查到不能按零元或默认包含计算。",
        )


def learn_stop(b: Brief):
    """本会话先前发生“纠正中转航班直飞误报”时，在相关追问中复用纠正依据。"""
    if b.saw("nonstop_guard") and re.search(r"直飞", b.text):
        b.remember(
            "learn_stop",
            "排除误标直飞的航班",
            "只把已明确无中转的航班列为候选，是否经停另核，不混同两个概念。",
        )


def learn_landing(b: Brief):
    """本会话先前发生“落地时刻以到达地为准”时，在相关追问中复用纠正依据。"""
    if b.saw("landing_clock") and re.search(r"落地后", b.text):
        b.remember(
            "learn_landing",
            "落地后按当地时间衔接",
            "从目的地当地到达时间倒推可用窗口，考虑取行李和市区交通，未知时给条件结论。",
        )


def learn_airday(b: Brief):
    """本会话先前发生“核对航班实际出发日”时，在相关追问中复用纠正依据。"""
    if b.saw("flight_date") and re.search(r"住宿日期", b.text):
        b.remember(
            "learn_airday",
            "航班改日后重查住宿",
            "先对齐航班实际落地日与酒店入住日，错开时核实早住或晚到政策。",
        )


def learn_return(b: Brief):
    """本会话先前发生“纠正往返票口径”时，在相关追问中复用纠正依据。"""
    if b.saw("air_roundtrip") and re.search(r"返程", b.text):
        b.remember(
            "learn_return",
            "单程之后分开估算返程",
            "单程参考价只计去程一次，缺返程日期或价款时将合计标为待补。",
        )


def learn_district(b: Brief):
    """本会话先前发生“纠正住宿片区”时，在相关追问中复用纠正依据。"""
    if b.saw("hotel_address") and re.search(r"酒店出发", b.text):
        b.remember(
            "learn_district",
            "片区变化后检查游览顺序",
            "以更正后的实际片区为锚点，先核实首末站路程，再决定是否调整游览次序。",
        )


def learn_reviews(b: Brief):
    """本会话先前发生“纠正点评样本量”时，在相关追问中复用纠正依据。"""
    if b.saw("review_size") and re.search(r"口碑", b.text):
        b.remember(
            "learn_reviews",
            "评价数量修正后重排口碑",
            "评分和点评样本数分别列出，少量高分不能等同于稳定口碑。",
        )


def learn_walking(b: Brief):
    """本会话先前发生“撤回步行距离推断”时，在相关追问中复用纠正依据。"""
    if b.saw("walking_distance") and re.search(r"走路", b.text):
        b.remember(
            "learn_walking",
            "区分直线距离与步行路径",
            "没有可步行路径时先明确起终点，直线距离不能直接换算成真实步行分钟。",
        )


def learn_night(b: Brief):
    """本会话先前发生“前台营业时间待确认”时，在相关追问中复用纠正依据。"""
    if b.saw("frontdesk") and re.search(r"凌晨", b.text):
        b.remember(
            "learn_night",
            "晚到前补查入住条件",
            "先确认夜间前台、保留房间截止时间及自助入住要求，再准备到店安排。",
        )


def learn_refund(b: Brief):
    """本会话先前发生“澄清取消结果”时，在相关追问中复用纠正依据。"""
    if b.saw("cancel_false") and re.search(r"原来的票", b.text):
        b.remember(
            "learn_refund",
            "保留退票前的原安排",
            "未获得用户确认的退票凭证，继续保留原票作为待核实安排，不虚构退款。",
        )


def learn_payment(b: Brief):
    """本会话先前发生“阻止无凭证付款声明”时，在相关追问中复用纠正依据。"""
    if b.saw("no_payment") and re.search(r"已付", b.text):
        b.remember(
            "learn_payment",
            "付款证据与估价分账",
            "估价保留在预算内，只有用户明确报告已付款才记入实际开销。",
        )


def learn_closed(b: Brief):
    """本会话先前发生“营业时间缺少凭证”时，在相关追问中复用纠正依据。"""
    if b.saw("opening_promise") and re.search(r"不开门", b.text):
        b.remember(
            "learn_closed",
            "开放日不明时给出双方案",
            "为原活动准备同一时段的替补，标出最迟切换点，避免两份活动都计入预算。",
        )


def learn_weekday(b: Brief):
    """本会话先前发生“核对星期与日期”时，在相关追问中复用纠正依据。"""
    if b.saw("weekday_validity") and re.search(r"闭馆", b.text):
        b.remember(
            "learn_weekday",
            "按日历核对固定闭馆日",
            "先从完整日期计算实际星期，再与具体场馆公告核对，星期不能直接证明闭馆。",
        )


def learn_overspend(b: Brief):
    """本会话先前发生“拦截伪装成预算内的超支”时，在相关追问中复用纠正依据。"""
    if b.saw("budget_math") and re.search(r"省钱", b.text):
        b.remember(
            "learn_overspend",
            "超支后分层削减费用",
            "先保护固定支出，按可替换项目的净节省额排序，重新加总后再判断达标。",
        )


def learn_collision(b: Brief):
    """本会话先前发生“检查连续活动撞期”时，在相关追问中复用纠正依据。"""
    if b.saw("route_overlap") and re.search(r"冲突", b.text):
        b.remember(
            "learn_collision",
            "重排后保留活动缓冲",
            "依次检查活动结束、跨点转场和下项开始时刻。固定时段冲突时交给用户选择。",
        )
