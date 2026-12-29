from __future__ import annotations

import os
from unittest.mock import AsyncMock

import pytest

# 普通单测不访问真实比价服务。新来源用例按需启用并替换传输层。
os.environ["TRAVEL_TRIVAGO_ENABLED"] = "0"
os.environ["TRAVEL_BREK_ENABLED"] = "0"

for key in (
    # 本地登录服务只能由显式集成测试访问。
    "TRAVEL_DIANPING_ENABLED",
    "XHS_HTTP_ENDPOINT",
    "XHS_MCP_ENDPOINT",
    "XHS_COOKIES",
    "MEDIA_CRAWLER_XHS_COOKIES",
    "MEDIA_CRAWLER_XHS_COMMAND",
    "MEDIA_CRAWLER_XHS_ROOT",
):
    os.environ.setdefault(key, "")


@pytest.fixture(autouse=True)
def offline_exchange_rate(monkeypatch):
    """隔离全局汇率服务。普通报价测试不应因当天汇率或外网可达性改变正文。

    验证换算的用例可以显式注入固定汇率。独立创建的 RateCache 仍走对应测试的模拟传输。
    """
    from travel_agent.deals.hotel_fx import rates

    monkeypatch.setattr(rates, "current", AsyncMock(return_value=None))


@pytest.fixture(autouse=True)
def offline_hotel_discovery(monkeypatch):
    """普通离线测试不向外部检索或公开目录发请求，专门用例再注入合成的门店页。"""
    from travel_agent.deals import hotel_discovery, hotel_reviews

    monkeypatch.setattr(hotel_discovery, "search_exa", AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(hotel_discovery, "document", AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(hotel_discovery, "_cache", {})
    monkeypatch.setattr(hotel_reviews, "_feedback", {})
