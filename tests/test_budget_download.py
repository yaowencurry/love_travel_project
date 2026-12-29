"""从导出行程中的附件读回金额，保护零元和待补价的区别。"""
import base64
import csv
from io import StringIO
import re

from tests.test_offline_itinerary import trip
from travel_agent.itinerary_export import render_itinerary


def test_budget_download_keeps_zero_and_unknown_separate():
    session = trip()
    session.cost_overrides.update(parking=0, meal=16.25)
    html = render_itinerary(session)
    url = re.search(r'href="data:text/csv;charset=utf-8;base64,([^"]+)"', html)
    assert url
    decoded = base64.b64decode(url[1]).decode("utf-8-sig")
    rows = list(csv.DictReader(StringIO(decoded)))
    by_category = {row["类别"]: row for row in rows}
    assert len(rows) == 7
    assert float(by_category["停车"]["金额（元）"]) == 0
    assert by_category["住宿"]["金额（元）"] == ""
    assert by_category["住宿"]["状态"] == "待补价"
    assert float(by_category["餐饮"]["金额（元）"]) == 16.25
