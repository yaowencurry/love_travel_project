"""离线查看已经在日程、预订和经停中出现的地点，不查询或转换坐标。"""
from decimal import Decimal
from html import escape
from xml.etree import ElementTree

from pydantic import ValidationError

from travel_agent.agent_models import AgentSession
from travel_agent.map_models import Place
from travel_agent.offline_downloads import download_file

PlaceKey = tuple[str, float, float, str]


def _map_download(entries: dict[PlaceKey, list[str]]) -> str:
    """两种离线地图附件共用去重后的 WGS84 点位，不包含预订用途或高德坐标。"""
    root = ElementTree.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    gpx = ElementTree.Element("gpx", xmlns="http://www.topografix.com/GPX/1/1", version="1.1", creator="旅行手记")
    document = ElementTree.SubElement(root, "Document")
    for crs, lon, lat, name in entries:
        if crs != "WGS84":
            continue
        marker = ElementTree.SubElement(document, "Placemark")
        # XML 1.0 不允许多数控制字符。普通标点由标准库负责转义。
        clean = "".join(char for char in name if char.isprintable())
        ElementTree.SubElement(marker, "name").text = clean
        # GPX 独立航点有明确的纬度和经度属性，不能直接复用 KML 坐标串。十进制展开避免极小坐标输出科学计数法。
        waypoint = ElementTree.SubElement(gpx, "wpt", lat=format(Decimal(str(lat)), "f"), lon=format(Decimal(str(lon)), "f"))
        ElementTree.SubElement(waypoint, "name").text = clean
        point = ElementTree.SubElement(marker, "Point")
        ElementTree.SubElement(point, "coordinates").text = f"{lon},{lat}"
    if not len(document):
        return ""
    content = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
    link = download_file(content, "application/vnd.google-earth.kml+xml", "places.kml", "下载全程地点 KML")
    skipped = len(entries) - len(document)
    note = f"，跳过 {skipped} 处 GCJ02 地点" if skipped else ""
    waypoints = ElementTree.tostring(gpx, encoding="utf-8", xml_declaration=True)
    gps = download_file(waypoints, "application/gpx+xml", "places.gpx", "下载全程航点 GPX")
    return f"<p>{link} · {gps}（含 {len(document)} 处 WGS84 地点{note}）</p>"


def _day_filters(days: list[int]) -> str:
    """原生单选框控制同级列表。只在屏幕上筛选，打印仍保留所有坐标。"""
    if len(days) < 2:
        return ""
    rules = "".join(
        f"#places-{day}:checked~ol>li:not([data-days~='{day}']){{display:none}}"
        for day in days
    )
    controls = ['<input type="radio" name="places" id="places-all" checked>'
                '<label for="places-all">全部</label>']
    for day in days:
        controls.append(f'<input type="radio" name="places" id="places-{day}">'
                        f'<label for="places-{day}">第 {day} 天</label>')
    return (f"<style>@media screen{{{rules}}}@media print{{.place-days>input,.place-days>label"
            "{display:none}}</style>" + " ".join(controls))


def offline_places(session: AgentSession, periods: dict[str, str]) -> str:
    """按坐标系、经纬度和完整名称合并重复地点，保留各处用途和首次出现的顺序。"""
    entries: dict[PlaceKey, list[str]] = {}
    dates: dict[PlaceKey, set[int]] = {}

    def add(place: Place, usage: str, day_number: int | None = None) -> None:
        key = (place.crs, place.lon, place.lat, place.name)
        # 无明确日期的充电经停仅列在全部，若同时有日程则保留日程归属。
        if day_number is not None:
            dates.setdefault(key, set()).add(day_number)
        uses = entries.setdefault(key, [])
        if usage not in uses:
            uses.append(usage)

    for day in session.snapshots[-1].itinerary:
        for period, label in periods.items():
            slot = f"{day.day}/{period}"
            usage = f"第 {day.day} 天{label}"
            if raw := session.slot_places.get(slot):
                # 老版本的主地点可能缺坐标。跳过不完整记录，不能因此阻塞其他日程导出。
                try:
                    add(Place.model_validate(raw), usage, day.day)
                except ValidationError:
                    pass
            for stop in session.imported_stops.get(slot, []):
                add(Place(name=stop.name, lon=stop.lon, lat=stop.lat, crs="GCJ02"), usage + "追加地点", day.day)
    for booking in session.reservations:
        add(booking.place, f"{booking.date} 已订 {booking.name}", booking.day)
    for stop in session.charging_stops:
        add(stop.arrival.end, "充电经停")
    if not entries:
        return ""
    filters = _day_filters(sorted(set().union(*dates.values())))
    parts = [f"<details><summary>离线地点簿（{len(entries)} 处）</summary>",
             _map_download(entries),
             '<p>复制坐标前请核对地图使用的坐标系。以下按经度、纬度排列。</p>',
             '<div class="place-days" role="group" aria-label="按天查地点">' if filters else "",
             filters, '<ol aria-label="行程地点坐标">']
    for key, uses in entries.items():
        crs, lon, lat, name = key
        days = " ".join(map(str, sorted(dates.get(key, set()))))
        attr = f' data-days="{days}"' if filters else ""
        parts.append(f"<li{attr}><strong>{escape(name)}</strong><br>{crs} · <code>{lon},{lat}</code>"
                     f"<br>{escape('、'.join(uses))}</li>")
    parts.extend(["</ol>", "</div>" if filters else "", "</details>"])
    return "".join(parts)
