"""按明确条件在已有候选中执行，不再联网。"""

import re

from ..routing import Work


def avoid_flight(w: Work):
    """只按实际航司字段过滤，不从航班标题猜测。"""
    if w.source.query.kind != "flight":
        return
    if m := re.search(r"排除航司\s*([A-Za-z0-9]{2})\b", w.text):
        w.select(
            "avoid_flight",
            "避开指定承运人",
            "按来源披露的航司代码排除",
            lambda o: bool(o.carrier) and o.carrier.upper() != m[1].upper(),
        )


def airport_match(w: Work):
    """同时核实出发和降落机场，避免在同城不同机场间转场。"""
    if w.source.query.kind != "flight":
        return
    if m := re.search(r"只看机场\s*([A-Z]{3})\s*到\s*([A-Z]{3})", w.text):
        w.select(
            "airport_match",
            "执行指定机场组合",
            "出发与到达代码必须成对符合",
            lambda o: o.departure == m[1] and o.arrival == m[2],
        )


def terminal_match(w: Work):
    """实际送机安排限定航站楼时过滤未核实和其他航站楼。"""
    if w.source.query.kind != "flight":
        return
    if m := re.search(r"仅从\s*(T\d[A-Z]?)\s*航站楼起飞", w.text):
        w.select(
            "terminal_match", "按送机航站楼锁定", "按出发机场的航站楼字段核对", lambda o: o.terminal == m[1]
        )


def flight_nostop(w: Work):
    """按实际航班衔接次数剔除中转，不承诺经停情况。"""
    if w.source.query.kind != "flight":
        return
    if re.search(r"(?:只要|仅看|只看)?无需(?:换乘|中转|转机)|只要直飞", w.text):
        w.select("flight_nostop", "只保留无换乘航程", "无换乘不代表不经停", lambda o: o.transfers == 0)


def air_baggage(w: Work):
    """出发前需要核对行李规则时排除没有原始描述的候选。"""
    if w.source.query.kind != "flight":
        return
    if "只看有行李说明" in w.text:
        w.select(
            "air_baggage",
            "保留行李信息可查的航班",
            "有说明不代表含免费托运",
            lambda o: bool(o.baggage.strip()),
        )


def arrival_connection(w: Work):
    """输入会议时刻和机场接驳分钟后剔除当天赶不上的航班。"""
    if w.source.query.kind != "flight":
        return
    if m := re.search(
        r"当天\s*((?:[01]\d|2[0-3])):([0-5]\d)\s*开会[，, ]*预留\s*(\d{1,3})\s*分钟接驳", w.text
    ):
        w.select(
            "arrival_connection",
            "按落地当天会议筛选",
            "按目的地当地时间扣除接驳",
            lambda o: (
                o.reach[:10] == str(w.source.query.start)
                and bool(re.fullmatch(r"\d\d:\d\d", o.reach[11:16]))
                and int(o.reach[11:13]) * 60 + int(o.reach[14:16]) + int(m[3]) <= int(m[1]) * 60 + int(m[2])
            ),
        )


def air_cap(w: Work):
    """成人缓存价只用于单成人上限，不反推儿童票。"""
    if w.source.query.kind != "flight":
        return
    if m := re.search(r"(?:成人机票单价|每位成人机票)最多\s*(\d{1,7})\s*元", w.text):
        w.select(
            "air_cap",
            "按机票单价执行预算",
            "只核对单成人缓存价",
            lambda o: o.total is not None and o.total <= int(m[1]) * 100,
        )
