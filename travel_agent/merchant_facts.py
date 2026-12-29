"""把商户原文能直接证明的条件限定在字段内。语义复核仍须判断具体偏好与旅行上下文。"""
from __future__ import annotations

import re
import unicodedata

from .turn_intent import HotelFact

# 只识别正面设施声明。搜索人数、房价、酒店名称和其他房源的设施不能充当该房型的证明。
_FACILITIES = {
    "beds": r"(?:单人|双人|大|双|特大|上下|单|三)床|(?:single|twin|double|king|queen) beds?",
    "elevator": r"电梯|升降机|\belevator\b|\blift\b",
    "non_smoking": r"禁烟|无烟|禁止吸烟|non[- ]?smoking|smoke[- ]free",
    "gym": r"健身房|健身中心|\bgym\b|fitness cent(?:er|re)",
    "quiet": r"安静|隔音|静音|quiet|soundproof",
}
_NUMBERS = str.maketrans("一二两三四五六七八九", "1223456789")


def hotel_supports(key: HotelFact, label: str, adults: int) -> bool:
    """标签必须对应所核字段。房型容量来自明确入住说明，不使用查询参数作证。"""
    text = unicodedata.normalize("NFKC", label).lower().strip()
    if re.search(r"未知|不详|未确认|可能|未核实|无法|没有|不提供|不含|不可|不支持|不保证|不确定|不安静|不隔音|\b(?:not|without|unknown)\b", text):
        return False
    if re.search(r"无(?!烟)|非(?:禁烟|无烟)|未配|暂无|\bno\s+(?!smoking)", text):
        return False
    if key == "occupancy":
        count = re.search(r"(?:可住|入住上限|可容纳|最多|限住|可入住|sleeps?|up to)\s*(\d+)\s*(?:位成人|名成人|人|成人|adults?|guests?)",
                          text.translate(_NUMBERS))
        return bool(count and int(count[1]) >= adults)
    return bool(re.search(_FACILITIES[key], text))


_HOUR = r"([01]?\d|2[0-3]):([0-5]\d)"
_RANGE = re.compile(_HOUR + r"\s*(?:[-—–~至到])\s*(?:次日)?([01]?\d|2[0-4]):([0-5]\d)")


def open_at(hours: str, requested: str) -> bool:
    """闭店时刻不算营业。分段分别检查，跨午夜顺延。分星期、节假日等复杂条件不能盲取并集。"""
    text = unicodedata.normalize("NFKC", hours)
    if re.search(r"周[一二三四五六日末]|星期|节假|暂停|休息|停业|歇业|不营业", text):
        return False
    if re.fullmatch(r"(?:每日)?(?:24小时营业|全天营业|24h)", text, re.I):
        return True
    hour, minute = map(int, requested.split(":"))
    at = hour * 60 + minute
    for start_h, start_m, end_h, end_m in _RANGE.findall(text):
        start = int(start_h) * 60 + int(start_m)
        end = int(end_h) * 60 + int(end_m)
        if end > 1440 or end == start:
            continue
        inside = start <= at < end if start < end else at >= start or at < end
        if inside:
            return True
    return False


def stated_times(text: str) -> set[str]:
    """补核回复中的明确就餐时间，排除工具营业范围本身的起止时刻。"""
    clean = _RANGE.sub("", unicodedata.normalize("NFKC", text))
    result = {f"{int(h):02d}:{m}" for h, m in re.findall(_HOUR, clean)}
    for period, hour, half in re.findall(r"(晚上|下午|早上|上午|中午)(十[一二]?|[一二三四五六七八九]|1[0-2]|[1-9])点(半?)", clean):
        value = int(hour.translate(_NUMBERS).replace("十", "1" if len(hour)>1 else "10"))
        if period in {"晚上","下午","中午"} and value < 12 and not (period == "中午" and value == 11):
            value += 12
        result.add(f"{value:02d}:" + ("30" if half else "00"))
    return result


# 只排除完整的通用动作短句。不能让“不换酒店”遮住同句附带的商户名称、地区、设施或价格。
_STAY_LOGISTICS = re.compile(
    r"(?:建议|推荐)?(?:你们|你|大家)?(?:全程|全程都|连续|一共|这)?(?:[一二两三四五六七八九十\d]+晚)?"
    r"(?:都|尽量)?(?:不(?:用|要|必)?(?:每天|天天|频繁)?(?:搬|更换|换)酒店|(?:连住|住在?|入住)同一家酒店"
    r"|(?:上午|中午|下午|傍晚|晚上|晚间)?(?:回到?|返回)酒店(?:休息|取行李|放行李)?)"
)


def explicit_claims(text: str) -> list[str]:
    """识别明显的主动商户或菜品建议，防止审核漏标。仅拒绝，不据此授予任何推荐权限。"""
    claims = []
    for part in re.split(r"[。；！？，,;!?\n]", text):
        if _STAY_LOGISTICS.fullmatch(part.strip()):
            continue
        # 只拒绝肯定的经验性结论。“无法确认是否更高”等未知声明仍可正常发布。
        # 价格压力、相对贵贱也在判断行情。只在同一分句中找价格对象与比较，避免将客流等其他指标误算为房价。
        price = re.search(
            r"(?:房价|酒店价格|住宿价格).{0,24}(?:便宜|贵|[更较偏][高低]|涨价|降价|比.{1,10}[高低])", part
        )
        cooking = re.search(r"(?:菜系|菜里|做法|烹调|烹饪).{0,24}(?:通常|一般|更容易|更适合|建议尝试)", part)
        if (price or cooking) and not re.search(r"(?:无法|不能|未能|难以|尚未)(?:确认|确定|判断|核实|断言)|是否|待核实", part):
            claims.append(part)
            continue
        if re.search(r"(?:不|未|无法|不能|暂不|没有|不作|不做)(?:再|具体)?推荐|不建议", part):
            continue
        if re.search(r"(?:推荐|首选|建议|不妨|可以试试|值得尝试|去吃).{0,32}(?:酒店|宾馆|民宿|饭店|餐厅|餐馆|小馆|客栈|旅馆|门店|餐饮店)"
                     r"|(?:推荐|建议)(?:你|您|大家)?(?:去)?(?:住在|入住|吃|点|品尝|尝尝)(?!时间|手续|酒店休息|午饭|早餐|午餐|晚餐|晚饭).{2,}", part):
            claims.append(part)
    return claims
