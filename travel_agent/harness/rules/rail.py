"""明确的车站和换乘要求优先于同城推荐。"""

import re

from ...deals.rail import station
from ..routing import Work


def boarding(w: Work):
    """校验同城车次的发车站，按繁简站名归一化。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"只从([一-龥]{2,10}站)出发", w.text):
        w.select(
            "boarding",
            "锁定实际上车站",
            "只保留指定乘车站",
            lambda o: station(o.departure) == station(m[1]),
        )


def leave_station(w: Work):
    """跨城衔接时排除目的城市其他站。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"只在([一-龥]{2,10}站)下车", w.text):
        w.select(
            "leave_station",
            "锁定实际下车站",
            "按车票实际到达站筛选",
            lambda o: station(o.arrival) == station(m[1]),
        )


def through_seat(w: Work):
    """把多段列车共同提供的席别作为硬条件。"""
    if w.source.query.kind != "train":
        return
    if m := re.search("全程只坐(一等座|二等座|商务座|硬座|软卧|硬卧)", w.text):
        w.select(
            "through_seat",
            "要求全程同席别",
            "按各段已披露席别交集核实，不承诺余票",
            lambda o: m[1] in o.seats,
        )


def transfer_count(w: Work):
    """将用户能接受的换乘次数作用到实际车次。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"最多换乘\s*(\d)\s*次", w.text):
        w.select(
            "transfer_count",
            "执行换乘次数上限",
            "只保留已知换乘次数合规的车次",
            lambda o: o.transfers is not None and o.transfers <= int(m[1]),
        )


def connection_time(w: Work):
    """按车站当地时间核实总行程分钟，包含中转换车。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"(?:铁路|坐车)全程不超过\s*(\d{1,2})\s*小时", w.text):
        w.select(
            "connection_time",
            "落实列车总耗时限制",
            "总时长包含换乘等待",
            lambda o: o.duration is not None and 0 < o.duration <= int(m[1]) * 60,
        )


def rail_clock(w: Work):
    """按旅客最早出发时刻核对可选班次。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"发车不早于\s*((?:[01]\d|2[0-3]):[0-5]\d)", w.text):
        w.select(
            "rail_clock",
            "避开赶不上首班的车次",
            "按出发站当地时间核对",
            lambda o: len(o.leave) >= 16 and o.leave[11:16] >= m[1],
        )


def no_night(w: Work):
    """当天需要入住时拒绝次日才抵达的候选。"""
    if w.source.query.kind != "train":
        return
    if re.search("只坐当天到|不要过夜车|不坐跨夜", w.text):
        w.select(
            "no_night",
            "排除跨夜列车",
            "核实到达的日历日期",
            lambda o: bool(o.reach) and o.reach[:10] == str(w.source.query.start),
        )


def specific_train(w: Work):
    """同行人需要搭乘同一车次时按完整车次号匹配。"""
    if w.source.query.kind != "train":
        return
    if m := re.search(r"只看车次\s*([A-Za-z]\d{1,5})", w.text):
        w.select(
            "specific_train",
            "锁定已商定车次",
            "核实完整车次编号",
            lambda o: m[1].upper() in o.title.split(" / "),
        )
