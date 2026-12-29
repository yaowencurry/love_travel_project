"""复核时模型需要修正指令，旅行者只需要了解影响和可选的下一步。"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewIssue:
    """instruction 仅用于下一次模型调用。对话、进度和暂停卡使用 explanation。"""

    instruction: str
    explanation: str
    action: str
    example: str = "例如，保留原路线，只调整有冲突的部分"
    weather: bool = False
    # 雷暴等明显不适合户外活动的时段不建议按原安排出行。
    allow_outdoor_backup: bool = False


# 保留旧版指令作为归档里的识别依据，新复核直接传递同一个问题对象。
STALE_ROUTE = ReviewIssue("按本轮修改重新提供完整逐日活动，删除已取消的安排，不要复制旧版", "这版日程没有落实你的修改", "按新要求重新排程")
EMPTY_DAY = ReviewIssue("整日没有活动，补齐当天行程", "有一天还没安排活动", "补齐空白那天的行程", "例如，空出来的那天留作自由活动")
MEAL = ReviewIssue("餐饮落在行程之外，把餐饮移到实际出行日", "有一餐排在了出行日期之外", "把用餐安排到出行日内", "例如，返程当天不安排晚餐")
ORDER = ReviewIssue("多日路线倒序，按日期顺序重排路线", "每天的行程没有按日期排列", "按出行日期重排行程")
DUPLICATE = ReviewIssue("两天标题与三段活动完全重复，核实重复日并重新安排", "有两天的活动完全一样", "给重复的那天换一组活动", "例如，第二天改去逛古城")
TEMPERATURE = ReviewIssue("最低温超过最高温，重新核实气温范围", "预报中的最低温比最高温还高，气温暂时无法确定", "重新核对气温再安排行程")
RECOMMENDATION = ReviewIssue("推荐指向不存在的方案，从已有方案中重新选择", "推荐的路线不在备选方案里", "从现有路线中重新推荐")
COST = ReviewIssue("候选方案出现负总价，重新计算异常费用", "有一份方案的总价为负数，费用不可靠", "重新计算行程费用", "例如，单独列出交通费和住宿费")
IDENTITY = ReviewIssue("多套方案共用一个标识，区分各备选方案", "几份备选方案混在了一起，无法单独选择", "把备选方案分开列出")
PHOTO = ReviewIssue("拍摄建议没有地点，补充机位或移除无效建议", "有一条拍照建议没写在哪儿拍", "只保留地点明确的拍照建议", "例如，不用安排拍照地点")
ROUTE = ReviewIssue("出发地或目的地为空白，补全路线起终点", "行程里缺少出发地或目的地", "按之前的要求补全起点和终点", "例如，从上海出发，去杭州")
SUMMARY = ReviewIssue("最终卡未解释要确认的内容，给出确认摘要", "这版行程还没写清路线和主要安排", "补充行程概要")
DAYS = ReviewIssue("行程天数与已确认要求不一致", "草案的天数和你之前说的不一致", "按原定天数重排")
BUDGET = ReviewIssue("预算上限不一致，请以用户最新要求为准", "草案用的预算和你之前说的不一致", "按原预算重算费用")
DATES = ReviewIssue("出行日期不一致", "草案的日期和你之前说的不一致", "按原定日期重排")
NO_VISIT = ReviewIssue("请写出实际游玩的具体景点和活动，在 activity_marks 用 visit 标注对应日、时段和含地名的原句，不用泛称或备选充数",
                       "日程没有写清实际去哪里玩", "按原要求补齐具体地点和玩法", "例如，安排一个具体场馆，保留午休")
MISSING = ReviewIssue("缺少按天行程", "这版行程还没列出每天去哪里、做什么", "按原要求补齐每天的安排", "例如，第一天只安排一个景点")
QUOTE = ReviewIssue("所选报价没有对应来源", "有一项报价查不到来源，价格还不能确定", "只采用有来源的报价", "例如，先排路线，价格留待确认")
NOTE = ReviewIssue("笔记引文与已读正文不符", "有一条攻略建议和原文对不上", "去掉无法核实的引用")
TOOLS = ReviewIssue("请根据现有资料输出方案，不再请求工具", "这次查询后还没排出完整行程", "先用已有资料安排行程")
STALLED = ReviewIssue("规划未能推进，请补充要求后再试", "这次没能排出符合要求的新行程", "保留原要求再试一次", "例如，优先保留已预约的景点")
RESUME = ReviewIssue("规划意外中断", "上次规划中断了，对话和已有方案都已保留", "继续上次的规划")
INCOMPLETE = ReviewIssue("还需要明确出发地、目的地和行程天数，才能生成完整日程。", "还没能确认完整的路线和天数", "按之前的要求补全路线和天数", "例如，从上海去杭州，玩两天")
COVERAGE = ReviewIssue("日程还没有覆盖全部出行日期，请核对天数后重新规划。", "有些出行日期还没排进行程", "补齐遗漏的日期")

_LEGACY = {issue.instruction: issue for issue in (
    STALE_ROUTE, EMPTY_DAY, MEAL, ORDER, DUPLICATE, TEMPERATURE, RECOMMENDATION, COST, IDENTITY, PHOTO, ROUTE,
    SUMMARY, DAYS, BUDGET, DATES, NO_VISIT, MISSING, QUOTE, NOTE, TOOLS, STALLED, RESUME, INCOMPLETE, COVERAGE,
)}
_WEATHER_FIX = "请移开户外活动或在该时段写明室内备选，保留固定预约"
# 仅用于旧卡。没有活动名称和具体温度时不根据地名、季节或聊天记录补猜。
_OLD_WEATHER = re.compile(rf"(第\d+天(?:上午|下午|晚上))预报有([^，]+)，{_WEATHER_FIX}")
_RISKS = {"低温": "气温偏低", "高温": "气温偏高", "降雨": "有雨", "可能降水": "可能有降水",
          "降雪": "有雪", "有雾": "有雾", "大风": "有大风", "雷暴": "有雷暴", "冻雨": "有冻雨"}


def outdoor_issue(period: str, risks: list[str], activity: str = "") -> ReviewIssue:
    """只引用草案里的短活动名。过长的整段日程不塞进题目，也不截断地名。"""
    forecast = "、".join(_RISKS.get(r, r) for r in risks)
    name = f"「{activity}」" if 0 < len(activity) <= 24 and "\n" not in activity else "户外活动"
    return ReviewIssue(f"{period}预报有{'、'.join(risks)}，{_WEATHER_FIX}",
                       f"{period}预计{forecast}，可能影响{name}", "换成室内活动",
                       "例如，改去博物馆，已有预约不变", weather=True,
                       allow_outdoor_backup=not set(risks).intersection({"雷暴", "冻雨", "大风"}))


def archived_issues(message: str) -> list[ReviewIssue]:
    """旧版将多项纠错指令拼成一段文本。未知内容不直接展示给旅行者。"""
    result = []
    for part in message.split("；"):
        if match := _OLD_WEATHER.fullmatch(part):
            result.append(outdoor_issue(match[1], match[2].split("、")))
        elif part.startswith(RESUME.instruction):
            result.append(RESUME)
        else:
            result.append(_LEGACY.get(part, STALLED))
    return result


@dataclass(frozen=True)
class ReviewQuestion:
    """题干只问一个决定。选项本身就是可直接发给规划助手的回答。"""

    title: str
    summary: str
    options: tuple[str, ...]
    placeholder: str


def review_question(issues: list[ReviewIssue]) -> ReviewQuestion:
    """多处天气冲突共用一种调整偏好，允许在输入框里按天另写要求。"""
    weather = [i for i in issues if i.weather]
    if weather:
        detail = "。".join(i.explanation for i in weather[:2])
        if len(weather) > 2:
            detail += f"。另有 {len(weather) - 2} 个时段也受天气影响"
        options = (weather[0].action, "把户外活动改到天气合适的时段")
        if all(issue.allow_outdoor_backup for issue in weather):
            options += ("保留原安排，另备室内方案",)
        return ReviewQuestion("户外活动怎么调整？", detail + "。调整时会保留已有预约。",
                              options, weather[0].example)
    first = issues[0]
    if first == RESUME:
        return ReviewQuestion("要接着安排上次的行程吗？", first.explanation + "。", (first.action,), first.example)
    if len(issues) == 1 and first == MEAL:
        return ReviewQuestion("这餐怎么安排？", first.explanation + "。", (first.action, "取消这餐的安排"), first.example)
    if len(issues) == 1 and first == QUOTE:
        return ReviewQuestion("查不到来源的报价怎么处理？", first.explanation + "。",
                              (first.action, "先排路线，价格以后再查"), first.example)
    summary = "。".join(dict.fromkeys(i.explanation for i in issues[:2]))
    if len(issues) > 2:
        summary += f"。还有 {len(issues) - 2} 处需要调整"
    action = first.action if len(issues) == 1 else "保留原要求，一起修正这些问题"
    return ReviewQuestion("按原要求调整行程吗？", summary + "。也可以直接写下新的要求。", (action,), first.example)
