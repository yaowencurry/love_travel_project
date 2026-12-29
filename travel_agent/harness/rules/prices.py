"""价格按分比较，仅校验明确指向单个商品的来源金额。"""

import re
from decimal import Decimal

from travel_agent.deals.compare import money

from ..review import Review

CURRENCY = re.compile(r"(?:[¥￥]\s*(\d[\d,]*(?:\.\d{1,2})?)|(\d[\d,]*(?:\.\d{1,2})?)\s*(?:元|块钱))")


def price_conflict(r: Review):
    """在有明确商品和报价时识别错价。预算、差价、每晚均摊与总价的语义不同。"""
    if not r.results:
        return
    for sentence in re.split(r"[。；;\n！]", r.text):
        named = [o for o in r.offers if o.title in sentence]
        if len(named) != 1:
            continue
        o = named[0]
        for match in CURRENCY.finditer(sentence):
            prefix = sentence[: match.start()].rsplit("，", 1)[-1]
            if re.search(
                "差|预算|每晚|人均|省|贵|便宜了|税费|押金|上限|另付|比原|补贴|优惠|折扣|交通|餐费", prefix
            ):
                continue
            # 金额后的“预算/上限”同样限定本数字。只看紧邻后缀，不能让远处的预算覆盖错误报价。
            suffix = sentence[match.end():].lstrip()
            if re.match(r"(?:的)?(?:预算|上限|差价|押金|税费)", suffix):
                continue
            cents = int(Decimal((match[1] or match[2]).replace(",", "")) * 100)
            if cents != o.total:
                r.block(
                    "price_conflict",
                    "报价与来源不符",
                    f"已改用 {o.title} 的来源价格 {money(o.total)}，{o.basis}。",
                )
                return
