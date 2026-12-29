"""区分查价咨询与用户明确授权的后续规划。"""

import re

from ..routing import Work


def plan_prices(w: Work):
    """只有当前指令明确要求继续排程时，才将价格证据带入行程复核。"""
    if re.search(
        r"只(?:要|想)?查价|只比较|先不|不要|不用|别(?:再)?规划|暂停", w.text.replace("不要下单", "")
    ):
        return
    if re.search(
        r"(?:查完后?|同时|并|再|接着|继续)(?:继续|帮我)?(?:规划行程|排行程|安排路线|做计划)", w.text
    ):
        w.plan = True
        w.note("plan_prices", "查价与行程同步", "已将本轮报价带入规划复核。未指定的商品不会自动计入订单。")
