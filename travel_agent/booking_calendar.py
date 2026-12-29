"""将预订、酒店取消期限、每日安排和手动离开时间分别写成可离线下载的 RFC 5545 文件。"""
from travel_agent.offline_downloads import daily_activity_lines, download_file
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from travel_agent.agent_models import AgentSession
from travel_agent.reservations import calendar_numbers


def calendar_text(value: str) -> str:
    """先处理换行再转义 TEXT 分隔符，用户输入只能占一个属性值。"""
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    return (normalized.replace("\\", "\\\\").replace("\n", "\\n")
            .replace(",", "\\,").replace(";", "\\;"))


def fold_line(line: str) -> str:
    """每个物理行最多 75 字节；续行开头的空格也占一个字节。"""
    segments = []
    chunk = bytearray()
    for char in line:
        encoded = char.encode("utf-8")
        if len(chunk) + len(encoded) > 75:
            segments.append(chunk.decode())
            chunk = bytearray(b" ")
        chunk.extend(encoded)
    segments.append(chunk.decode())
    return "\r\n".join(segments)


def booking_calendar_link(session: AgentSession) -> str:
    """国内车次和到店时限按北京时间解释，再转换为跨设备可读的 UTC 时刻。"""
    if not session.reservations:
        return ""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Travel Notes//Reservations//ZH"]
    stamp = session.updated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for number, booking in zip(calendar_numbers(session), session.reservations, strict=True):
        local = datetime.combine(booking.date, booking.deadline, ZoneInfo("Asia/Shanghai"))
        start = local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        label = booking.deadline_label
        summary = calendar_text(f"{label} · {booking.name}")
        # 编号独立于当前数组位置，删除其他车票或修改预留时间都不改变 UID。
        lines.extend(["BEGIN:VEVENT", f"UID:{calendar_text(session.id)}-{number}@travel-notes.local",
                      f"DTSTAMP:{stamp}", f"DTSTART:{start}", f"SUMMARY:{summary}",
                      f"LOCATION:{calendar_text(booking.place.name)}"])
        # RFC 5545 的 GEO 按纬度、经度排列。高德坐标直接写入会偏移，
        # 此时只保留地点名称，让不支持 GEO 的日历也能正常显示。
        if booking.place.crs == "WGS84":
            lines.append(f"GEO:{booking.place.lat:.6f};{booking.place.lon:.6f}")
        if booking.buffer_minutes:
            lines.extend(["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{summary}",
                          f"TRIGGER:-PT{booking.buffer_minutes}M", "END:VALARM"])
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    attachment = calendar_attachment(lines, "reservations.ics", "下载预订日历")
    return f"<p>{attachment}（按北京时间，可导入日历应用）</p>"


def cancellation_calendar(session: AgentSession) -> str:
    """取消期限独立导入，不向已订行程日历额外添加事件，也不调用酒店服务。"""
    if not any(item.cancel_by for item in session.reservations):
        return ""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Travel Notes//Cancellation//ZH"]
    stamp = session.updated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for number, item in zip(calendar_numbers(session), session.reservations, strict=True):
        if not item.cancel_by:
            continue
        local = datetime.fromisoformat(item.cancel_by).replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        start = local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        title = calendar_text(f"取消截止 · {item.name}")
        lines.extend(["BEGIN:VEVENT", f"UID:{calendar_text(session.id)}-cancel-{number}@travel-notes.local",
                      f"DTSTAMP:{stamp}", f"DTSTART:{start}", f"SUMMARY:{title}", "TRANSP:TRANSPARENT",
                      "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT60M", f"DESCRIPTION:{title}",
                      "END:VALARM", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return calendar_attachment(lines, "cancellation.ics", "下载取消期限日历")


def calendar_attachment(lines: list[str], filename: str, label: str) -> str:
    """各日历统一用 UTF-8 字节折行并以 CRLF 结束，再嵌入离线文件。"""
    content = "\r\n".join(fold_line(line) for line in lines) + "\r\n"
    return download_file(content.encode(), "text/calendar", filename, label)


def _calendar_dates(session: AgentSession):
    """两种活动日历共用日期检查，重复日号会造成事件标识冲突。"""
    snapshot = session.snapshots[-1]
    dates = snapshot.temporal_context.date_range if snapshot.temporal_context else None
    if not dates or not snapshot.itinerary:
        return None
    days = snapshot.itinerary
    # 即使部分日期可推算，也不能把不完整文件标作全程日历。
    span = (dates.end - dates.start).days + 1
    if any(not 1 <= day.day <= span for day in days) or len({day.day for day in days}) != len(days):
        return None
    return dates


def departure_calendar_link(session: AgentSession, periods: dict[str, str]) -> str:
    """只为用户手动填写的离开时间生成独立事件，避免把全天日程误当作定时提醒。"""
    dates = _calendar_dates(session)
    if not dates or not session.slot_departures:
        return ""
    events = []
    stamp = session.updated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for day in session.snapshots[-1].itinerary:
        for period, label in periods.items():
            slot = f"{day.day}/{period}"
            value = session.slot_departures.get(slot)
            if not value:
                continue
            try:
                local = datetime.combine(dates.start + timedelta(days=day.day - 1),
                                         time.fromisoformat(value), ZoneInfo("Asia/Shanghai"))
                start = local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            except (ValueError, OverflowError):
                continue
            name = session.slot_places.get(slot, {}).get("name") or ""
            title = calendar_text(f"离开 · {name or day.title}（{label}）")
            events.extend(["BEGIN:VEVENT", f"UID:{calendar_text(session.id)}-leave-{day.day}-{period}@travel-notes.local",
                           f"DTSTAMP:{stamp}", f"DTSTART:{start}", f"SUMMARY:{title}", "TRANSP:TRANSPARENT"])
            if name:
                events.append(f"LOCATION:{calendar_text(name)}")
            events.extend(["BEGIN:VALARM", "TRIGGER:PT0S", "ACTION:DISPLAY", f"DESCRIPTION:{title}",
                           "END:VALARM", "END:VEVENT"])
    if not events:
        return ""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Travel Notes//Departures//ZH", *events, "END:VCALENDAR"]
    return calendar_attachment(lines, "departures.ics", "下载离开提醒")


def daily_calendar_link(session: AgentSession, periods: dict[str, str]) -> str:
    """一天对应一个全天事件；不把“上午”等时段推断成具体预约时刻。"""
    dates = _calendar_dates(session)
    if not dates:
        return ""
    days = session.snapshots[-1].itinerary
    stamp = session.updated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Travel Notes//Itinerary//ZH"]
    for day in days:
        start = dates.start + timedelta(days=day.day - 1)
        # RFC 5545 的 DATE 事件可以省略结束日，此时持续一天；避免最大日期上溢。
        lines.extend(["BEGIN:VEVENT", f"UID:{calendar_text(session.id)}-day-{day.day}@travel-notes.local",
                      f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}"])
        if start < start.max:
            end = start + timedelta(days=1)
            lines.append(f"DTEND;VALUE=DATE:{end:%Y%m%d}")
        # 离开时间仅作为说明，全天事件不据此推断开始时间或提醒。
        activities = "\n".join(daily_activity_lines(session, day, periods))
        lines.extend([f"SUMMARY:{calendar_text(day.title)}", f"DESCRIPTION:{calendar_text(activities)}",
                      "TRANSP:TRANSPARENT", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return calendar_attachment(lines, "itinerary-days.ics", "下载每日活动日历")
