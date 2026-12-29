"""区分查价入住条件与库存下限，两处使用同一语法，避免吞掉真正的多间房请求。"""

import re

_DIGITS = "零一二三四五六七八九"
_STOCK = re.compile(
    r"(?:剩余|余房|还剩|库存|余量)\s*(?:至少|不少于|大于等于|≥)\s*([1-9]\d{0,2}|[一二两三四五六七八九])\s*间"
)


def minimum_stock(text: str) -> int | None:
    """明确要求最少余房时返回间数，未表明方向的描述不作为筛选条件。"""
    match = _STOCK.search(text)
    if not match:
        return None
    value = match[1].replace("两", "二")
    return int(value) if value.isdecimal() else _DIGITS.index(value)


def unsupported_party(text: str) -> bool:
    """只移除余房限制本身，其他位置仍按真实的入住人数和房间要求校验。"""
    return bool(
        re.search(
            r"儿童|小孩|孩子|婴儿|亲子|家庭房|(?:多|两|[二三四五六七八九十]|[2-9]|[1-9]\d+)\s*间",
            _STOCK.sub("", text),
        )
    )
