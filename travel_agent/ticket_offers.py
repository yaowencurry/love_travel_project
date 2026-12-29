"""公开门票的地点身份与票种判定。只接受主景点本身的单人成人票，绝不把起价当成交价。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from html import unescape
import re
from unicodedata import normalize

from .trip_references import ReferenceItem


def plain(text: str) -> str:
    """只读取文本，不将任意 HTML 交给模型或浏览器。"""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", text)).split())


def title(body: str) -> str:
    found = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    return plain(found[1]) if found else ""


def locality(city: str) -> str:
    """保留单字县市的后缀，防止县名被切成一个歧义字符。"""
    return re.sub(r"[县市区]$", "", city) if len(city) > 2 else city


def short_name(place: str, city: str) -> str:
    """只消除已知所在市县的前缀和通用景区尾缀，不模糊匹配子景点或附近园区。"""
    name = re.sub(r"[()\s]", "", normalize("NFKC", place))
    for prefix in (city, locality(city)):
        if prefix and name.startswith(prefix) and len(name) - len(prefix) >= 2:
            name = name[len(prefix):]
            break
    return name.removesuffix("景区") or name


def same_place(expected: str, actual: str, city: str) -> bool:
    """双方必须是同一个完整景点名，城市另由详情页主地址或结构化地区字段核验。"""
    return bool(actual and short_name(expected, city) == short_name(actual, city))


def local_address(body: str, city: str) -> bool:
    """评论、推荐行和路线里可能提到其他城市，只核对景点自身的地址栏。"""
    address = re.search(r'<p class="mp-baseinfo-address-txt"[^>]*>(.*?)</p>', body, re.S)
    if not address:
        return False
    area = re.escape(locality(city))
    # 允许省市县逐级前缀，禁止把“南京路”当作南京，或仅因推荐区出现同名城市就通过。
    return bool(re.match(r"^(?:[一-鿿]{1,12}?(?:省|市|自治州|自治区|地区)){0,2}"
                         + area + r"(?:市|县|区|自治县|旗)", plain(address[1])))


@dataclass(frozen=True)
class AdultFare:
    name: str
    price: Decimal
    condition: str


# 对连续入园、含展馆等仅承认明确列出的形式。组合商品、双人、指定人群和模糊折扣不参与比较。
_ADULT = re.compile(
    r"(?P<place>.+?)门票(?:\((?:含[^()＋+、]{1,18}|连续[1-9]日内无限次入园)\))?"
    r"成人票(?:-(?P<condition>标准价|非当日可售|仅当日可售))?"
)
_PRICE = re.compile(r'<strong class="mp-ticket-sale mp-price">(?:&yen;|¥)'
                    r'<em class="mp-price-num">([0-9]{1,5}(?:\.[0-9]{1,2})?)</em>')


def adult_fares(body: str, name: str, city: str) -> list[AdultFare]:
    """按销售行绑定名称、限制和单价，拒绝售罄、不可售和同一票种出现相互冲突的数字。"""
    fares = []
    for part in re.split(r'<div class="mp-ticket-item\b', body)[1:]:
        row = part.split("</a>", 1)[0]
        heading = re.search(r'<h6 class="mp-ticket-title[^"]*">([^<>]+)</h6>', row)
        if not heading or re.search(r'data-inactivity="true"|已售罄|已售完|暂停销售|暂不可订|已下架', row):
            continue
        product = plain(heading[1])
        match = _ADULT.fullmatch(normalize("NFKC", product))
        if not match or not same_place(name, match["place"], city):
            continue
        if re.search(r"套票|联票|[+＋]|套餐|拼团|限购|限时抢购", product):
            continue
        prices = _PRICE.findall(row)
        if len(prices) != 1 or Decimal(prices[0]) <= 0 or re.search(r'</em>\s*起', row):
            continue
        fares.append(AdultFare(product, Decimal(prices[0]), match["condition"] or "标准价"))
    return fares


def parse_ticket(place: str, body: str, url: str, adults: int | None, *, city: str = "",
                 visit_date: date | None = None, today: date | None = None) -> ReferenceItem | None:
    """取核实的票种和购买窗口，不猜当天库存。解析离线片段可不传城市，线上必须传入。"""
    header = re.fullmatch(r"(.+?)门票-去哪儿网门票预订", title(body))
    if not header or not same_place(place, header[1], city) or (city and not local_address(body, city)):
        return None
    fares = adult_fares(body, header[1], city)
    if visit_date and today and visit_date < today:
        return None
    if visit_date and today and visit_date == today:
        fares = [f for f in fares if f.condition != "非当日可售"]
    if not fares:
        return None
    # 有普通票或可提前买的票时，不用只能当天购买的价格替代。不同购买条件绝不相加。
    fare = min(fares, key=lambda f: (f.condition == "仅当日可售", f.price))
    amount = f"成人 ¥{fare.price}/人"
    if adults and adults > 1:
        amount += f"，{adults} 位成人 ¥{adults * fare.price}"
    terms = {"标准价": "", "仅当日可售": "仅限游玩当天购买。", "非当日可售": "须提前购买，游玩当天不可买此票。"}
    return ReferenceItem(name=fare.name, detail=f"{amount}。{terms[fare.condition]}公开挂牌参考，未核实出行日库存和儿童政策。",
                         source="去哪儿", url=url)
