"""酒店展示专用美元兑人民币参考汇率。只查固定公开汇率表，不发送酒店、行程或金额。"""
from __future__ import annotations

import asyncio
import time
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, TypeAdapter

# 两个端点都只取欧洲央行同一批次的欧元基准价，不拼接不同来源或日期。
_ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
_MIRROR = "https://api.frankfurter.dev/v2/rates?base=EUR&quotes=USD,CNY&providers=ecb"


class Reference(BaseModel, frozen=True):
    """汇率与说明使用相同的六位小数，让用户能从页面独立复算到分。"""
    day: date
    cny_per_usd: Decimal = Field(gt=0, le=100, decimal_places=6)
    source: Literal["欧洲央行", "欧洲央行（Frankfurter 转引）"] = "欧洲央行"

    def yuan(self, dollars: Decimal) -> Decimal:
        return (dollars * self.cny_per_usd).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def recent(self) -> bool:
        # 以发布机构所在时区检查日期，覆盖周末与连续休市日，不使用未来或超过一周的汇率。
        today = datetime.now(ZoneInfo("Europe/Berlin")).date()
        return 0 <= (today - self.day).days <= 7


class _Quote(BaseModel):
    date: date
    base: Literal["EUR"]
    quote: Literal["USD", "CNY"]
    rate: Decimal = Field(gt=0, le=100, decimal_places=10)


def _parse(payload: bytes, mirror: bool) -> Reference:
    """美元和人民币必须各有一条；汇率是每欧元对应的货币单位，交叉相除得到人民币/美元。"""
    if len(payload) > 32768:
        raise ValueError("汇率回包过大")
    if mirror:
        rows = TypeAdapter(list[_Quote]).validate_json(payload)
    else:
        if b"<!DOCTYPE" in payload.upper():
            raise ValueError("不接受外部文档类型")
        root = ElementTree.fromstring(payload.decode("utf-8"))
        groups = root.findall("./{*}Cube/{*}Cube[@time]")
        if len(groups) != 1:
            raise ValueError("缺少唯一的汇率日期")
        group = groups[0]
        rows = [_Quote(date=group.attrib["time"], base="EUR", quote=item.get("currency"), rate=item.get("rate"))
                for item in group.findall("./{*}Cube") if item.get("currency") in ("USD", "CNY")]
    values = {r.quote: r.rate for r in rows}
    if len(rows) != 2 or len(values) != 2 or rows[0].date != rows[1].date:
        raise ValueError("汇率日期或币种不一致")
    cross = (values["CNY"] / values["USD"]).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return Reference(day=rows[0].date, cny_per_usd=cross,
                     source="欧洲央行（Frankfurter 转引）" if mirror else "欧洲央行")


class RateCache:
    """每进程共享公开汇率。缓存到期时并发查询只刷新一次，失败后短暂退避。"""
    def __init__(self):
        self._lock = asyncio.Lock()
        self._value: Reference | None = None
        self._next_refresh = 0.0

    async def current(self) -> Reference | None:
        async with self._lock:
            if time.monotonic() >= self._next_refresh:
                fresh = await self._fetch()
                if fresh is not None:
                    self._value = fresh
                self._next_refresh = time.monotonic() + (3600 if fresh else 60)
            # 刷新失败可沿用仍在有效期内的上次报价，并保留实际发布日期。
            return self._value if self._value and self._value.recent() else None

    @staticmethod
    async def _fetch() -> Reference | None:
        """每个来源最多等待两秒。任一汇率故障只影响换算，保留已核实的原价。"""
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            for url in (_ECB, _MIRROR):
                try:
                    async with asyncio.timeout(2):
                        response = await client.get(url)
                        response.raise_for_status()
                        value = _parse(response.content, url == _MIRROR)
                        if value.recent():
                            return value
                except (httpx.HTTPError, TimeoutError, ValueError, ElementTree.ParseError, ArithmeticError):
                    continue
        return None


rates = RateCache()
