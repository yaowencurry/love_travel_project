"""从最新归档生成独立行程单。正文离线可读，地图及笔记按需联网打开。"""
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from html import escape
from urllib.parse import urlencode

from travel_agent.agent_models import AgentSession
from travel_agent.booking_calendar import booking_calendar_link, cancellation_calendar, daily_calendar_link, departure_calendar_link
from travel_agent.offline_downloads import budget_csv, itinerary_text, meal_csv
from travel_agent.offline_places import offline_places
from travel_agent.map_models import Place
from travel_agent.plan_adjustments import budget_rows
from travel_agent.reservations import Reservation

COST_NAMES = {"transport": "交通", "parking": "停车", "charging": "充电", "meal": "餐饮",
              "hotel": "住宿", "attraction": "门票", "other": "其他"}
PERIODS = {"morning": "上午", "afternoon": "下午", "evening": "晚上"}


def link(url: str, label: str) -> str:
    """所有 URL 都由本站构造或经来源域名校验；内容和属性分别转义。"""
    return f'<a href="{escape(url, quote=True)}" rel="noreferrer">{escape(label)}</a>'


def place_link(place: Place, label: str) -> str:
    """导航使用归档坐标系和经纬度，避免同名车站或充电站混淆。"""
    query = urlencode({"to": f"{place.lon},{place.lat},{place.name}",
                       "coordinate": "gaode" if place.crs == "GCJ02" else "wgs84", "mode": "car"})
    url = escape("https://uri.amap.com/navigation?" + query, quote=True)
    return f'<p><a aria-label="{escape(label)}" href="{url}">{escape(label)}</a></p>'


def risk_label(value: str) -> str:
    """归档可能使用英文档位或中文说明，已知档位翻译，其他原文转义。"""
    levels = {"low": "低", "medium": "中", "moderate": "中", "high": "高"}
    return escape(levels.get(value.strip().lower(), value))


# 筛选只作用于屏幕。旧浏览器不支持 :has 时保留完整清单，打印也始终显示所有物品。
PACKING_STYLE = """<style>
.packing-filter,.packing-complete{display:none}
@media screen {
  @supports selector(:has(input:checked)) {
    .packing-filter{display:block}
    .packing-filter:has(input:checked) ~ p:has(input:checked){display:none}
    .packing-list:not(:has(p input:not(:checked))) .packing-complete{display:block}
  }
}
</style>"""


def _schedule_summary(session: AgentSession) -> str:
    """核对原计划与实际日号。旧归档可能漏天、重复或超出，不按数组长度重排活动。"""
    request = session.trip_request
    if not request:
        return ""
    counts = Counter(day.day for day in session.snapshots[-1].itinerary)
    expected = set(range(1, request.days + 1))
    actual = set(counts)
    issues = []
    for label, numbers in (
        ("缺少安排", expected - actual),
        ("超出原计划", actual - expected),
        ("重复安排", {number for number, count in counts.items() if count > 1}),
    ):
        if numbers:
            issues.append(label + "：" + "、".join(f"第 {number} 天" for number in sorted(numbers)))
    duration = f"已安排 {sum(number > 0 for number in actual)} 天" if issues else f"{request.days} 天"
    summary = f"<p>{escape(request.origin)} 出发 · {duration} · {request.travelers} 人同行</p>"
    if issues:
        summary += (f'<aside aria-label="日程完整性核对">原计划 {request.days} 天，请核对日期。'
                    + "；".join(issues) + "。</aside>")
    return summary


def render_itinerary(session: AgentSession, *, include_budget: bool = True) -> str:
    snapshot = session.snapshots[-1]
    destination = session.trip_request.destination if session.trip_request else ""
    title = session.display_name or f"{destination}行程单"
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">', PACKING_STYLE,
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<meta name="referrer" content="no-referrer">',
             '<style>body{max-width:42rem;margin:auto;padding:1rem;color:#172a22;font:17px/1.6 system-ui;overflow-wrap:anywhere}h1,h2,h3{line-height:1.35}p{white-space:pre-line}a{color:#096747}section{border-top:1px solid #ddd}@media print{nav{display:none}h2,h3{break-after:avoid}p,li{orphans:3;widows:3}body{max-width:none;font-size:11pt}}</style>',
             f'<title>{escape(title)}</title><main><h1>{escape(title)}</h1>']
    # 只在支持选择器的屏幕上显示开关。离线阅读无需脚本，打印继续采用纸张字号。
    parts.append(
        '<style>.reader-toggle{display:none}@media screen{@supports selector(body:has(input:checked)){'
        '.reader-toggle{display:block}body:has(#large-text:checked){font-size:22px;line-height:1.8}'
        'body:has(#large-text:checked) h1{font-size:1.45em}'
        # 断网时折叠外部入口，保留同页锚点和内嵌的日历、文字及地点文件。
        'body:has(#hide-network:checked) a[href^="http" i]{display:none!important}}}</style>'
        '<label class="reader-toggle"><input type="checkbox" id="large-text">大字阅读</label>'
        '<label class="reader-toggle"><input type="checkbox" id="hide-network">隐藏联网链接</label>'
    )
    parts.append(_schedule_summary(session))
    if weather := snapshot.weather_context:
        # 下载后不会实时刷新天气，标明这是规划时记录的参考信息。
        parts.append(f'<p>规划时天气参考 · {escape(weather.destination)} · {escape(weather.summary)} · {escape(weather.family_advice)}</p>')
        if weather.source == "open_meteo":
            parts.append('<details><summary>预报说明</summary>根据 <a href="https://open-meteo.com/">Open-Meteo</a> 逐小时预报按当地时段整理，非实时观测。<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></details>')
            for daily in weather.days:
                parts.append(f"<p>{daily.day} · {escape(daily.city or weather.destination)} · {escape(daily.advice)}</p>")
    if holiday := snapshot.holiday_context:
        parts.append(f'<p>规划时出行提醒 · 客流风险 {risk_label(holiday.crowding_risk)} · 价格风险 {risk_label(holiday.price_risk)}</p>')
    if destination:
        parts.append(link("https://uri.amap.com/search?" + urlencode({"keyword": destination}),
                          "在高德搜索目的地"))
    if share := itinerary_text(session, PERIODS):
        parts.append(f'<p>{share}（仅含每日安排）</p>')
    parts.append(travel_timeline(session))
    parts.append(offline_places(session, PERIODS))
    parts.extend(day_sections(session))
    for spot in snapshot.photo_spots:
        # 只展示归档的拍摄建议，不把示例笔记当作已确认地点。
        parts.append(f'<section><h2>拍摄建议 · {escape(spot.spot_name)}</h2><p>{escape(spot.best_time)} · {escape(spot.pose_idea)}</p><p>{escape(spot.route_hint)}</p></section>')
    if calendar := daily_calendar_link(session, PERIODS):
        parts.append(f"<p>{calendar}（全天事件，含各时段安排）</p>")
    parts.append(booking_calendar_link(session))
    if cancellations := cancellation_calendar(session):
        parts.append(f"<p>{cancellations}（北京时间，设置提前一小时提醒，需导入日历并允许通知）</p>")
    if reminders := departure_calendar_link(session, PERIODS):
        parts.append(f"<p>{reminders}（手动填写的离开时间，按北京时间，提醒取决于日历设置）</p>")
    parts.extend(transport_sections(session))
    # 分享副本不生成分项正文和内嵌 CSV，避免隐藏区域或附件仍携带预算。
    # 活动和预订按原文保留，不能推断自由文本里的价格是否需要省略。
    if include_budget:
        parts.extend(budget_section(session))
    parts.extend(packing_section(session))
    # 同行人可能保存同一行程的多个副本，以归档更新时间标识版本。
    stamp = session.updated_at.astimezone(timezone.utc)
    parts.append(f'<footer>行程版本 · {stamp:%Y-%m-%d %H:%M:%S} UTC</footer>')
    parts.append("</main></html>")
    return "".join(parts)


def _print_options(session: AgentSession) -> str:
    """按日保留正文和对应预订。仅改变打印样式，不从 HTML 文件删除任何内容。"""
    days = [item.day for item in session.snapshots[-1].itinerary]
    if len(days) < 2 or len(set(days)) != len(days):
        return ""
    choices = ['<label><input type="radio" name="print-range" checked>打印全部</label>']
    rules = []
    for day in days:
        choices.append(f'<label><input type="radio" name="print-range" id="print-{day}">只打印第 {day} 天</label>')
        keep = ["h1", "footer", f"#day-{day}"]
        keep.extend(f"#booking-{index}" for index, item in enumerate(session.reservations) if item.day == day)
        rules.append(f'main:has(#print-{day}:checked)>:not({",".join(keep)})' + "{display:none!important}")
    # 不支持 :has 的浏览器隐藏选择器，避免承诺只打印一天却输出完整行程。
    return ('<style>.print-options{display:none}@supports selector(main:has(input:checked)){'
            '@media screen{.print-options{display:block}.print-options label{display:block}}'
            '@media print{' + "".join(rules) + '}}</style>'
            '<details class="print-options"><summary>选择打印范围</summary>'
            '<p>单日仅打印当天安排和预订详情。选好后使用浏览器打印，原文件仍含全部内容。</p>'
            + "".join(choices) + "</details>")


def arrival_time(booking: Reservation) -> datetime:
    """目录与预订正文共用抵达时间，票面日期减去提前量可能跨到前一天。"""
    return datetime.combine(booking.date, booking.deadline) - timedelta(minutes=booking.buffer_minutes)


def travel_timeline(session: AgentSession) -> str:
    """将明确填写的离开时间和建议抵达时间合并排序，锚点保留原归档序号。"""
    snapshot = session.snapshots[-1]
    dates = snapshot.temporal_context.date_range if snapshot.temporal_context else None
    entries = [(arrival_time(item), f"#booking-{index}", f"建议抵达 · {item.name}")
               for index, item in enumerate(session.reservations)]
    for day in snapshot.itinerary:
        if not dates or not 1 <= day.day <= (dates.end - dates.start).days + 1:
            continue
        for period, label in PERIODS.items():
            slot = f"{day.day}/{period}"
            if not (value := session.slot_departures.get(slot)):
                continue
            try:
                when = datetime.combine(dates.start + timedelta(days=day.day - 1), time.fromisoformat(value))
            except ValueError:
                continue
            place = session.slot_places.get(slot, {}).get("name") or f"第 {day.day} 天{label}活动"
            entries.append((when, f"#day-{day.day}", f"离开 · {place}"))
    if not entries:
        return ""
    entries.sort(key=lambda entry: entry[0].replace(tzinfo=None))
    links = [link(target, f"{when:%Y-%m-%d %H:%M} · {text}") for when, target, text in entries]
    return ("<nav><details><summary>按时间查看离开与抵达</summary>"
            + "".join(f"<p>{item}</p>" for item in links) + "</details></nav>")


def day_sections(session: AgentSession) -> list[str]:
    """使用日期与稳定的归档序号建立离线目录，按时段保留用户修改。"""
    parts: list[str] = []
    snapshot = session.snapshots[-1]
    # 多日行程才生成页内目录，离线锚点无需脚本或网络。
    if len(snapshot.itinerary) > 1:
        parts.append(_print_options(session))
        links = [link(f"#day-{day.day}", f"第 {day.day} 天") for day in snapshot.itinerary]
        parts.append('<nav aria-label="按天跳转">' + ' · '.join(links) + '</nav>')
    for day in snapshot.itinerary:
        parts.append(f'<section id="day-{day.day}"><h2>第 {day.day} 天 · {escape(day.title)}</h2>')
        # 老归档可能缺少日期，只为明确覆盖的行程日显示公历日期。
        dates = snapshot.temporal_context.date_range if snapshot.temporal_context else None
        if dates and day.day >= 1:
            actual = dates.start + timedelta(days=day.day - 1)
            if actual <= dates.end:
                parts.append(f'<p><time datetime="{actual}">{actual} 星期{"一二三四五六日"[actual.weekday()]}</time></p>')
        # 固定预订按原始行程日挂接，调序后仍能从当天跳转。
        for index, item in enumerate(session.reservations):
            if item.day == day.day:
                parts.append('<p>' + link(f"#booking-{index}", "当天已订 · " + item.name) + '</p>')
        for meal in snapshot.meal_recommendations:
            if meal.day == day.day:
                meal_label = {"breakfast":"早餐", "lunch":"午餐", "dinner":"晚餐", "snack":"加餐"}[meal.meal_type]
                parts.append(f'<p>{meal_label}建议 · {escape(meal.name)}（{escape(meal.area)}）· {escape(meal.why_fit)}</p>')
        # 注册记录在上方单独列出，住宿建议只显示片区和有真实报价依据的酒店名。
        if day.overnight and not any(r.kind == "hotel" and r.day == day.day for r in session.reservations):
            stay = day.overnight
            hotel = next((q.name for q in snapshot.hotel_options if q.id == stay.hotel_quote_id), None)
            detail = " · ".join(escape(v) for v in (stay.area, hotel, stay.reason) if v)
            parts.append(f"<p>住宿建议 · {detail}</p>")
        for period, label in PERIODS.items():
            parts.append(f'<h3>{label}</h3><p>{escape(getattr(day, period))}</p>')
            # 用户核对过的离开时间与活动一起导出，以便离线查看。
            if departure := session.slot_departures.get(f"{day.day}/{period}"):
                parts.append(f'<p>离开活动时间 {escape(departure)}</p>')
            # 导出时也保留追加地点的原文和已确认的高德坐标。
            for stop in session.imported_stops.get(f"{day.day}/{period}", []):
                marker = urlencode({"position": f"{stop.lon},{stop.lat}", "name": stop.name, "coordinate": "gaode"})
                parts.append('<p>' + link("https://uri.amap.com/marker?" + marker, stop.name)
                             + " · " + escape(stop.quote) + " " + link(stop.url, "笔记原文") + '</p>')
            # 仅为用户选定的地点生成精确入口；历史手输 WGS84 坐标须明确坐标系。
            place = session.slot_places.get(f"{day.day}/{period}")
            if place and "lon" in place and "lat" in place:
                params = {"to": f'{place["lon"]},{place["lat"]},{place["name"]}',
                          "coordinate": "gaode" if place.get("crs") == "GCJ02" else "wgs84",
                          "mode": "car"}
                parts.append(link("https://uri.amap.com/navigation?" + urlencode(params), "导航到" + str(place["name"])))
        for citation in day.citations:
            # 行程单可转发；只输出已归档的站内笔记地址，不输出搜索事件和对话。
            if not citation.url.startswith("https://www.xiaohongshu.com/"):
                continue
            revised = day.revised_periods and (not citation.period or citation.period in day.revised_periods)
            label = "调整前的笔记" if revised else "笔记原文"
            parts.append(f'<p>{PERIODS.get(citation.period, "当天")} · {label}「{escape(citation.quote)}」 '
                         + link(citation.url, "查看原文") + '</p>')
        parts.append('</section>')
    return parts


def transport_sections(session: AgentSession) -> list[str]:
    """保留预订日期与已选路线，仅在现有数据上计算抵达时刻和路桥费。"""
    parts: list[str] = []
    # 排序时携带归档序号，保证当天目录的链接保持稳定。
    bookings = sorted(enumerate(session.reservations), key=lambda entry: (entry[1].date, entry[1].deadline))
    for index, booking in bookings:
        # 发车前预留时间可能跨到前一日，保留日期以免误车。
        arrive_by = arrival_time(booking)
        label = booking.deadline_label
        parts.append(f'<section id="booking-{index}"><h2>已订 · {escape(booking.name)}</h2><p>{booking.date} '
                     f'{booking.deadline:%H:%M} {label} · {escape(booking.place.name)}'
                     f' · 提前 {booking.buffer_minutes} 分钟到达</p><p>建议最迟抵达 {arrive_by:%Y-%m-%d %H:%M}</p>')
        if booking.cancel_by:
            parts.append(f"<p>取消截止 {escape(booking.cancel_by.replace('T', ' '))}（北京时间，以订单为准）</p>")
        parts.extend([place_link(booking.place, "导航到预订地点"), "</section>"])
    for stop in session.charging_stops:
        # 导出使用用户选站时保存的路网估算，不重新请求地图或改变已确认路线。
        parts.append(f'<section><h2>充电经停 · {escape(stop.arrival.end.name)}</h2>'
                     f'<p>{escape(stop.direct.start.name)} → {escape(stop.direct.end.name)}</p>'
                     f'<p>相对直达 {stop.extra_km:+g} 公里，{stop.extra_minutes:+d} 分钟（不含排队和充电时间）。</p>')
        # 每段路线只展示选站时存档的里程和行驶时间。
        for label, leg in (("到充电站", stop.arrival), ("离开充电站", stop.onward)):
            parts.append(f'<p>{label} · {escape(leg.start.name)} → {escape(leg.end.name)} · {leg.km:g} 公里 · {leg.minutes} 分钟</p>')
        parts.append(place_link(stop.arrival.end, "导航到充电站"))
        # 任一段缺价时不把已知部分当作全程收费。
        tolls = (stop.arrival.tolls_cny, stop.onward.tolls_cny)
        toll_label = "待核对" if None in tolls else f"{sum(tolls):.2f} 元"
        parts.append(f'<p>经停路桥费估算 · {toll_label}（仅供路线比较）</p></section>')
    return parts


def budget_section(session: AgentSession) -> list[str]:
    """对最新分项求和；区分未知和零，逐餐明细不重复累加。"""
    parts: list[str] = []
    request = session.trip_request
    parts.append('<section><h2>分项预算</h2><ul>')
    known = Decimal(0)
    missing = 0
    rows = budget_rows(session)
    for row in rows:
        if row["amount"] is None:
            missing += 1
            amount = "待补价"
        else:
            value = Decimal(str(row["amount"]))
            known += value
            amount = f'{value:f} 元（{escape(row["source"])}）'
        # 引文只用来核对收费说明，保留分项已有金额，不把原文数字加入总额。
        detail = ""
        if evidence := row.get("evidence"):
            detail = (f'<p>笔记费用参考「{escape(evidence["text"])}」 '
                      + link(evidence["url"], "查看费用依据") + "</p>")
        parts.append(f'<li>{COST_NAMES[row["category"]]} · {amount}{detail}</li>')
    parts.append(f'</ul><p>已知金额合计 {known:f} 元，待补价 {missing} 项。</p>')
    parts.append("<p>" + budget_csv(rows, COST_NAMES) + "</p>")
    if attachment := meal_csv(session.meal_budget_lines):
        parts.append(f"<p>{attachment}（已计入餐饮预算）</p>")
    # 分项可能尚未补齐，差额始终按已知金额计算。
    if request and request.budget_cny is None:
        parts.append("<p>未设置总预算，暂不计算余额。</p>")
        if missing < len(rows):
            parts.append(f'<p>已知金额人均 {known / request.travelers:.2f} 元（{request.travelers} 人均摊）</p>')
    elif request and missing == len(rows):
        # 全部缺价时无法判断可花多少钱，不能把上限显示成可用余额。
        parts.append(f'<p>预算上限 {request.budget_cny} 元 · 全部费用待补价，暂无法计算余额和人均。</p>')
    elif request:
        balance = request.budget_cny - known
        status = "已知支出超预算" if balance < 0 else "按已知金额剩余"
        parts.append(f'<p>预算上限 {request.budget_cny} 元 · {status} {abs(balance):.2f} 元</p>')
        # 仅均摊已知金额，不推断每个人的实际付款。
        parts.append(f'<p>已知金额人均 {known / request.travelers:.2f} 元（{request.travelers} 人均摊）</p>')
    for line in session.meal_budget_lines:
        # 逐餐明细已包含在餐费分类中，列出乘法供同行人复核。
        parts.append(f'<p>餐费明细 · {escape(line.name)} · {line.per_person:g} 元 × {line.diners} 人 = {line.amount()} 元</p>')
    parts.append("</section>")
    return parts


def packing_section(session: AgentSession) -> list[str]:
    """根据已订和选站情况生成当次打开可用的勾选项。"""
    parts: list[str] = []
    # 勾选用于当次阅读；纸质行程也可直接在方框中打勾。
    parts.append('<section class="packing-list"><h2>出发前核对</h2><p>勾选仅在本次打开时使用。</p>')
    parts.append('<label class="packing-filter"><input type="checkbox"> 只看未打包</label>')
    items = ["证件和随身物品", "保存行程单"]
    if session.reservations:
        items.append("备好预订凭证")
    if session.charging_stops:
        items.append("核对出发电量")
    for item in dict.fromkeys([*items, *session.packing_items]):
        parts.append(f'<p><label><input type="checkbox"> {escape(item)}</label></p>')
    parts.append('<div class="packing-complete" role="status">已全部打包</div>')
    parts.append('</section>')
    return parts
