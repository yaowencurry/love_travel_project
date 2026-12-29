"""经服务端配置的只读票务适配器。用户无法选择查询主机，不访问档案中的票务链接。"""

import os
from datetime import date
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from .availability import record
from .models import Short, Status, Trip


class Inventory(BaseModel):
    """授权服务需要返回请求对应地点、日期和场次；缺失数量不等于零。"""

    place: Short
    day: date
    slot: Short = ""
    state: Status
    left: int | None = Field(default=None, ge=0)
    price: int | None = Field(default=None, ge=0)


async def refresh_inventory(
    t: Trip, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    """仅复核当前日期、当前已登记的景点。未配置时保留用户提供的信息。"""
    url = os.getenv("TRAVEL_TICKET_ENDPOINT", "").strip()
    if not url or not t.date_key:
        return
    dest = urlsplit(url)
    if (
        dest.scheme != "https"
        or not dest.hostname
        or dest.username
        or dest.password
        or dest.query
    ):
        return
    # 不携带用户对话、身份或偏好；不跟随重定向，也不读取系统代理凭证。
    async with httpx.AsyncClient(
        transport=transport, timeout=2, trust_env=False, follow_redirects=False
    ) as client:
        for previous in [
            r for r in t.tickets if r.day == t.date_key and r.source == "授权渠道"
        ][:3]:
            try:
                res = await client.get(
                    url,
                    params={
                        "place": previous.place,
                        "day": previous.day,
                        "slot": previous.slot,
                        "group": t.group,
                    },
                )
                res.raise_for_status()
                r = Inventory.model_validate_json(res.content)
                if (r.place, r.day.isoformat(), r.slot) != (
                    previous.place,
                    previous.day,
                    previous.slot,
                ):
                    raise ValueError("场次不符")
                if r.state == "售罄" and r.left:
                    raise ValueError("库存冲突")
                record(
                    t,
                    r.place,
                    r.state,
                    previous.day,
                    r.slot,
                    "授权渠道",
                    r.left,
                    r.price,
                )
            except (httpx.HTTPError, ValidationError, ValueError):
                record(
                    t, previous.place, "失败", previous.day, previous.slot, "授权渠道"
                )
