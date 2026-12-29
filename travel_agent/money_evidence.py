"""在原句中定位完整金额，再检查摘录覆盖的范围。模型只负责解释钱的用途。"""
from __future__ import annotations

from decimal import Decimal
import re
import unicodedata

_DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")}
_DIGITS.update({"两": 2, "〇": 0})
_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_SCALE = {**_UNITS, "k": 1000, "w": 10000, "": 1}
# 先匹配完整数字和倍率，避免从千分位、小数或中文金额中截取子串。
# 每组三位后不能紧跟第四位。否则「900，2027年」归一化后会吞掉年份前三位，
# 既找不到真实预算，又可能把 900,202 当作整笔金额。
_AMOUNT = re.compile(r"(?P<number>\d{1,3}(?:,\d{3}(?!\d))+|\d+)(?P<decimal>\.\d+)?"
                     r"(?P<unit>\s*[百千万kKwW])?|[零〇一二两三四五六七八九十百千万]+")


def _chinese(word: str) -> int | None:
    """按万分段。三千五按三千五百，三千零五按三千零五元，非法单位次序拒绝。"""
    if word.count("万") > 1:
        return None
    if "万" in word:
        high, low = word.split("万")
        top = _chinese(high)
        tail = _chinese(low) if low else 0
        if not top or tail is None:
            return None
        return top * 10000 + tail * (1000 if len(low) == 1 else 1)
    if not any(c in _UNITS for c in word):
        return int("".join(str(_DIGITS[c]) for c in word)) if 0 < len(word) < 12 else None
    total, digit, last, zero = 0, None, 10000, False
    for char in word:
        if char in _DIGITS:
            if digit is not None:
                return None
            if _DIGITS[char]:
                digit = _DIGITS[char]
            else:
                zero = True
            continue
        unit = _UNITS[char]
        if unit >= last or (digit is None and not (unit == 10 and not total)):
            return None
        total += (digit or 1) * unit
        digit, last, zero = None, unit, False
    return total + (digit or 0) * (1 if zero else last // 10)


def positions(source: str, quote: str, amount: int) -> set[tuple[int, int]]:
    """每个金额返回在原文中的位置，用于跨摘录去重。先按原文匹配，兼容全角数字。"""
    if not quote.strip() or quote not in source:
        return set()
    text = unicodedata.normalize("NFKC", source)
    excerpt = unicodedata.normalize("NFKC", quote)
    spans = [m.span() for m in re.finditer(re.escape(excerpt), text)]
    found = set()
    for match in _AMOUNT.finditer(text):
        if not any(a <= match.start() and match.end() <= b for a, b in spans):
            continue
        if match["number"]:
            number = match["number"].replace(",", "") + (match["decimal"] or "")
            value = Decimal(number) * _SCALE[(match["unit"] or "").strip().lower()]
        else:
            value = _chinese(match[0])
        if value == amount:
            found.add(match.span())
    return found
