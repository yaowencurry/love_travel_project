"""把归档衍生的小型文件嵌入 HTML，离线分享后仍可下载。"""
from base64 import b64encode
from datetime import timedelta
import csv
from html import escape
from io import StringIO

from travel_agent.agent_models import AgentSession
from travel_agent.meal_budget import MealBudgetLine
from travel_agent.models import DayPlan


def download_file(content: bytes, mime: str, filename: str, label: str) -> str:
    """附件元数据由调用方提供，页面文本及属性分别转义。"""
    data = b64encode(content).decode("ascii")
    return (f'<a href="data:{escape(mime)};charset=utf-8;base64,{data}" '
            f'download="{escape(filename)}">{escape(label)}</a>')


def budget_csv(rows: list[dict], names: dict[str, str]) -> str:
    """只使用已经汇总的费用行，缺价留空；UTF-8 BOM 方便表格软件识别中文。"""
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("类别", "金额（元）", "状态", "来源"))
    for row in rows:
        amount = row["amount"]
        writer.writerow((names[row["category"]], amount, "待补价" if amount is None else "已有金额", row["source"]))
    return download_file(stream.getvalue().encode("utf-8-sig"), "text/csv", "budget.csv", "下载预算表")

def meal_csv(meals: list[MealBudgetLine]) -> str:
    """单独导出每餐的参考价格与人数，避免在分类预算表中重复累计。"""
    if not meals:
        return ""

    def safe_text(value: str) -> str:
        # 外部门店名称和地址可能以表格公式符号开头，按纯文本导出。
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value

    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("餐次", "餐馆", "地址", "人均参考价（元）", "人数", "估算小计（元）"))
    for number, meal in enumerate(meals, start=1):
        # 同店多次就餐也各占一行，金额复用归档预算的逐餐舍入规则。
        writer.writerow((number, safe_text(meal.name), safe_text(meal.address),
                         meal.per_person, meal.diners, meal.amount()))
    return download_file(stream.getvalue().encode("utf-8-sig"), "text/csv", "meals.csv", "下载逐餐明细")


def daily_activity_lines(session: AgentSession, day: DayPlan, periods: dict[str, str]) -> list[str]:
    """纯文字和日历共用时段详情，只分享已保存的安排，不带原始笔记和引文。"""
    lines = []
    for key, label in periods.items():
        lines.append(f"{label} · {getattr(day, key)}")
        # 从当前时段取地点和离开时间，避免调序后仍引用原活动的信息。
        slot = f"{day.day}/{key}"
        if point := session.slot_places.get(slot):
            if name := point.get("name"):
                lines.append(f"  活动地点 · {name}")
        for stop in session.imported_stops.get(slot, []):
            lines.append(f"  追加地点 · {stop.name}")
        if departure := session.slot_departures.get(slot):
            lines.append(f"  离开活动时间 · {departure}")
    return lines


def itinerary_text(session: AgentSession, periods: dict[str, str]) -> str:
    """只提取当前日程，便于同行人自行转发；不附带预订、预算或对话。"""
    snapshot = session.snapshots[-1]
    if not snapshot.itinerary:
        return ""
    dates = snapshot.temporal_context.date_range if snapshot.temporal_context else None
    title = session.display_name or (session.trip_request.destination if session.trip_request else "我的旅行")
    lines = [f"{title} · 行程安排"]
    for day in snapshot.itinerary:
        heading = f"第 {day.day} 天 · {day.title}"
        if dates and 1 <= day.day <= (dates.end - dates.start).days + 1:
            actual = dates.start + timedelta(days=day.day - 1)
            heading = f"{actual} · {heading}"
        lines.extend(["", heading])
        lines.extend(daily_activity_lines(session, day, periods))
    return download_file(("\n".join(lines) + "\n").encode(), "text/plain", "itinerary.txt", "下载纯文字日程")
