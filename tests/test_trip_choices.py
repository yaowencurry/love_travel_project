"""RD01–RD07 独立回归。位置、票价和店名都是离线构造，使用不同于线上复现地的城市。"""
from datetime import date
from unittest.mock import AsyncMock

from travel_agent import public_references as pages
from travel_agent.meal_planning import Window, allocate, distinct_shops
from tests.test_meal_planning import restaurant

URL = "https://touch.piao.qunar.com/touch/detail_123.html"
TODAY = date(2031, 12, 30)
DAY = date(2032, 1, 1)


def product(title: str, amount: str) -> str:
    """两个金额只能按各自行内的票种解读。"""
    return (f'<div class="mp-ticket-item row"><h6 class="mp-ticket-title">{title}</h6>'
            f'<strong class="mp-ticket-sale mp-price">&yen;<em class="mp-price-num">{amount}</em></strong></div>')


def page(*rows: str, address: str = "江苏省南京市玄武区") -> str:
    return ('<title>松林公园门票-去哪儿网门票预订</title>'
            f'<p class="mp-baseinfo-address-txt">{address}</p>' + "".join(rows) + "评论：南京")


def parse(body: str, day: date = DAY):
    return pages.parse_ticket("南京松林公园景区", body, URL, 2, city="南京市", visit_date=day, today=TODAY)


def test_rd01_hall_conflict():
    """一顿可选两店、另外两顿分别受限。必须给先分配的餐次换店才能三顿都有店。"""
    slots = [Window(n,"lunch",p,"",False) for n,p in enumerate(["甲","乙","丙"],1)]
    points = {"甲":(32,118.05),"乙":(32,118.11),"丙":(32,118),
              "店1":(32,118.01),"店2":(32,118.10),"店3":(32,118.17)}
    meals = allocate(slots, [restaurant(i) for i in (1,2,3)],points,{})
    assert [[s.name for s in m.options] for m in meals] == [["店2"],["店3"],["店1"]]


def test_rd02_shop_identity():
    """同编号不同名称、同门店不同编号都要合并。同品牌异门牌仍是独立选择。"""
    shop = restaurant(1)
    renamed = shop.model_copy(update={"name":"店一","url":shop.url.removesuffix("/photos/album")})
    alias = restaurant(2).model_copy(update={"name":"店1·经典老店"})
    branch = restaurant(3).model_copy(update={"name":"店1(南门店)"})
    coords = {shop.name:(32,118),alias.name:(32,118),branch.name:(32,118.01)}
    assert distinct_shops([renamed,shop,alias,branch],coords) == [shop,branch]


def test_rd03_name_and_sale_window():
    """省略城市前缀与景区尾缀，仍需主地址相符。对非当日票和当天票分别标明条件。"""
    body = page(product("松林公园门票(连续2日内无限次入园)成人票-非当日可售","68.5"),
                product("松林公园门票成人票-仅当日可售","90"))
    offer = parse(body)
    assert "¥137" in offer.detail and "提前" in offer.detail and "连续2日" in offer.name
    assert "¥180" in parse(body,TODAY).detail and "当天购买" in parse(body,TODAY).detail
    assert not parse(body.replace("江苏省南京市玄武区","上海市南京路"))
    assert not parse(body.replace("松林公园门票-","松林公园动物馆门票-"))


def test_rd04_never_quote_bundles():
    """同页家庭套票、年卡、儿童、限售和附加体验不能成为单人成人报价。"""
    for suffix in ("双人票", "儿童票", "家庭票2大1小-标准价","(含夜游+渡船)成人票",
                   "(连续2日内无限次入园)+简餐成人票","成人票-限本地居民"):
        assert not parse(page(product("松林公园门票"+suffix,"18")))
    body = page(product("松林公园门票成人票","60"))
    assert not parse(body.replace("row", 'row" data-inactivity="true'))
    assert not parse(body.replace("</em>","</em>起"))
    assert not parse(body.replace("成人票","成人票-周末专用"))


async def test_rd05_targeted_discovery(monkeypatch):
    """首次检索空时更换入口，链接去除跟踪字段，只回读固定域名景点详情。"""
    search = AsyncMock(side_effect=[[],["https://piao.qunar.com/ticket/detail_123.html?track=1"],
                                   ["https://touch.piao.qunar.com/touch/detail.htm?id=123"]])
    read = AsyncMock(return_value=page(product("松林公园门票成人票","75")))
    monkeypatch.setattr(pages,"discover",search)
    monkeypatch.setattr(pages,"read_public",read)
    args = (1,"南京市","南京松林公园",2)
    assert not (await pages.ticket(*args)).offer
    assert "¥150" in (await pages.ticket(*args,retry=True)).offer.detail
    assert len({a.args[0] for a in search.await_args_list}) == 3
    read.assert_awaited_once_with(URL)


def test_rd06_free_sight_link():
    """同一场馆的移动端和桌面端入口归一。广告域名和外部重定向不纳入。"""
    mobile = "https://m.ctrip.com/webapp/you/sight/demo/123.html?track=xyz"
    assert pages.sight_link(mobile) == "https://gs.ctrip.com/html5/you/sight/demo/123.html"
    assert not pages.sight_link(mobile.replace("ctrip.com","ctrip.com.example"))


def test_rd07_alternative_beyond_first_cluster():
    """旧排序只看前后两公里内的一组店，导致还有合格店时仍然重复。修复后按全程一次分配。"""
    slots = [Window(1,"lunch","甲","",False),Window(1,"dinner","甲","",False)]
    coords = {"甲":(32,118),"店1":(32,118.01),"店2":(32,118.02),
              "店3":(32,118.05),"店4":(32,118.07),"店5":(32,119)}
    meals = allocate(slots, [restaurant(i) for i in range(1,6)],coords,{})
    assert [len(m.options) for m in meals] == [2,2]
    assert {o.name for m in meals for o in m.options} == {"店1","店2","店3","店4"}
