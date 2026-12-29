"""餐饮参考价快照。高德人均消费仅作估算；乘人数后按整趟行程累计。"""
from decimal import Decimal, InvalidOperation

import httpx
from pydantic import BaseModel, Field
from travel_agent.amap import _get


class RestaurantPrice(BaseModel):
    poi_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=240)
    address: str = Field(max_length=500)
    per_person: float | None = Field(default=None, gt=0, le=1000000)


class MealBudgetLine(RestaurantPrice):
    # 采用时保存当时看到的价格，后续地图数据更新不影响旧预算。
    per_person: float = Field(gt=0, le=1000000)
    diners: int = Field(ge=1, le=100)

    def amount(self) -> Decimal:
        return (Decimal(str(self.per_person)) * self.diners).quantize(Decimal("0.01"))


async def restaurants(query: str) -> list[RestaurantPrice]:
    async with httpx.AsyncClient(timeout=15) as client:
        reply = await _get(client, "v5/place/text", keywords=query, types="050000",
                           show_fields="business", page_size=5)
    results = []
    for poi in reply.get("pois", []):
        if not poi.get("id") or not poi.get("name"):
            continue
        business = poi.get("business")
        raw = business.get("cost") if isinstance(business, dict) else None
        try:
            value = Decimal(str(raw))
            valid = value.is_finite() and 0 < value <= 1000000
        except InvalidOperation:
            valid = False
        # 空值和零值均不能证明这家餐馆免费，保留地点以便用户识别同名门店。
        address = " · ".join(v for v in (poi.get("cityname"), poi.get("address")) if isinstance(v,str) and v)
        results.append(RestaurantPrice(poi_id=poi["id"], name=poi["name"], address=address,
                                       per_person=float(value) if valid else None))
    return results
