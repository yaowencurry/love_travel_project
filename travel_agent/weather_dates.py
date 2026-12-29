"""识别用户明确写出的日历日，和原有周末、相对日期共用同一出行区间。"""
import re
from datetime import date, timedelta

# “下周天气”中的“天”属于天气，“下周一周”中的“一”属于时长。
# 先匹配完整的星期前缀，避免把“下个星期五”当成最近的星期五。
WEEKDAY = re.compile(
    r"(下下|下|本|这)?(?:个)?(?:周|星期|礼拜)(一(?!整?周|星期|整个星期)|[二三四五六日]|天(?!气))"
)
NEXT_WEEK = re.compile(r"(下下|下)(?:个)?(?:周|星期|礼拜)")


def week_start(today: date, prefix: str) -> date:
    """以周一为自然周首日。直接加天数，跨月、跨年、周日提问时均沿用同一规则。"""
    weeks = {"下": 1, "下下": 2}.get(prefix, 0)
    return today + timedelta(days=7 * weeks - today.weekday())


def weekday_date(match: re.Match, today: date) -> date:
    """指定相对周时以该周为准，单说周几则取最近一次（含当天）。"""
    weekday = "一二三四五六日".index(match[2].replace("天", "日"))
    if match[1]:
        return week_start(today, match[1]) + timedelta(days=weekday)
    return today + timedelta(days=(weekday - today.weekday()) % 7)

# 不匹配价格小数、时间、手机号。区间右端允许省略月份，例如 12 月 25 日至 27 日。
_DAY = re.compile(
    r"(?<![\d./-])(?:(20\d\d)[年./-])?(\d{1,2})(?:月|[-/.])(\d{1,2})(?!\d|天|晚|人|元|岁|点|时|小时)[日号]?"
    r"\s*(上午|下午|晚上)?"
)
_END = re.compile(
    r"\s*(?:至|到|—|~|～|-)\s*(?:(20\d\d)[年./-])?(?:(\d{1,2})[月./-])?"
    r"(\d{1,2})(?!\d|天|晚|人)[日号]?\s*(上午|下午|晚上)?"
)


def calendar_days(text: str, today: date) -> tuple[date, date | None, str, str] | None:
    """跨年以用户明示年份为准。没有写年份的月日取下一次，不改变已给年份的历史日期。"""
    matches = list(_DAY.finditer(text))
    if not matches:
        return None
    try:
        # 已配成区间的结束日不再独立参与选择，改期以最后一个完整表达为准。
        consumed = 0
        result = None
        for left in matches:
            if left.start() < consumed:
                continue
            # 无年份时只接受中文月日，以免把 2-3 人、票价小数和路线编号误判成日期。
            if not left[1] and "月" not in left[0]:
                continue
            start = date(int(left[1] or today.year), int(left[2]), int(left[3]))
            if not left[1] and start < today:
                start = start.replace(year=start.year + 1)
            right = _END.match(text, left.end())
            end = None
            if right:
                consumed = right.end()
                month = int(right[2] or start.month)
                year = int(right[1] or start.year + (month < start.month))
                end = date(year, month, int(right[3]))
                if end < start or (end-start).days >= 30:
                    return None
            result = start, end, left[4] or "上午", (right and right[4]) or "下午"
        return result
    except ValueError:
        # 错误日期留给模型澄清，不能请求另一个日期的预报。
        return None


# “第 2 天”用于定位当天城市，不能当成另一个出发日。日期与城市识别共用下标。
_NUMBER = r"(?:[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九]|\d{1,2})"
DAY_LABEL = re.compile(rf"(?:第\s*({_NUMBER})\s*[天日]|(?:day|D)\s*(\d{{1,2}})(?!\d)|首日|次日)", re.I)
RELATIVE = re.compile("大后天|后天|明天|今天")
OFFSETS = {"今天": 0, "明天": 1, "后天": 2, "大后天": 3}


def day_number(label: re.Match) -> int:
    """将自然语言日序转成从 1 开始的行程编号。"""
    from .trip_duration import trip_duration_days
    if label[0] in ("首日", "次日"):
        return 1 if label[0] == "首日" else 2
    return trip_duration_days((label[1] or label[2]) + "天") or 0


def dated_stops(text: str, anchor: date) -> list[tuple[date, str]]:
    """识别连续列举的按日行程。单独的更正、起止日期、重复日期不视为城市分段。"""
    from datetime import timedelta
    matches = [m for m in _DAY.finditer(text) if m[1] or "月" in m[0]]
    relative = False
    if len(matches) < 2:
        matches = list(RELATIVE.finditer(text))
        relative = True
    if len(matches) < 2 or re.search(r"改成|改到|改为|换成", text):
        return []
    stops = []
    for i, match in enumerate(matches):
        if relative:
            current = anchor + timedelta(days=OFFSETS[match[0]])
        else:
            parsed = calendar_days(match[0], stops[-1][0] if stops else anchor)
            if not parsed:
                return []
            current = parsed[0]
        part = text[match.end():matches[i + 1].start() if i + 1 < len(matches) else None]
        if not re.search(r"[一-龥]{2}", part) or (stops and current <= stops[-1][0]):
            return []
        stops.append((current, part))
    return stops if (stops[-1][0] - stops[0][0]).days < 30 else []


def route_length(text: str) -> int:
    """允许明天出发、第一天杭州、第二天苏州等未另外指定总天数的行程。"""
    labels = [day_number(m) for m in DAY_LABEL.finditer(text)]
    # 单独提到某天的活动不推断行程总长。列出多个行程日时才按最大日序补全。
    return max(labels) if len(set(labels)) > 1 else 0
