"""仅解析用户已说明的旅行事实。"""

import re

from ..memory import Brief


def offline_lock(b: Brief):
    """把上轮联网禁令同步到当前模型上下文，明确恢复后解除。"""
    from ...agent_models import AgentSession
    from ...research_policy import allows_research

    if len(b.users) > 1 and not allows_research(AgentSession(messages=b.messages), b.text):
        b.remember("offline_lock", "检索限制已沿用", "用户要求离线，仅使用已有材料，不可声称已联网查证。")


def budget_change(b: Brief):
    """识别最新明确总额，保留币种和调低幅度，不回填旧上限。"""
    amounts = [
        int(v)
        for line in b.users
        for v in re.findall(
            r"(?:旅行|全程)?总预算(?:改[成为]|降到|提高到|调整为)?\s*([1-9]\d{0,7})\s*元", line
        )
    ]
    if len(amounts) > 1 and amounts[-1] != amounts[-2]:
        b.remember(
            "budget_change",
            "按新预算重算",
            f"全程改按 {amounts[-1]} 元，相比前次调整 {amounts[-1] - amounts[-2]:+} 元，旧分配需重算。",
        )


def trip_reset(b: Brief):
    """用户明确要忽略旧对话时截断之前的模型消息，保留权限边界。"""
    if re.search(r"(?:另开|重新开始)(?:一趟|一次)?旅行[，, ]*忽略之前", b.text):
        b.history = b.history[-1:]
        b.remember(
            "trip_reset",
            "重新开始一趟旅行",
            "本轮独立规划，忽略前一趟行程的日期、地点、预算及选择，保留联网禁令。",
        )


def changed_dates(b: Brief):
    """明确改期后不让旧价格作为新的出行依据。"""
    if hit := b.latest(r"(?:改期至|日期改为|改到)\s*(\d{4}-\d\d-\d\d)\s*(?:到|至)\s*(\d{4}-\d\d-\d\d)"):
        from datetime import date

        i, m = hit
        try:
            days = (date.fromisoformat(m[2]) - date.fromisoformat(m[1])).days + 1
        except ValueError:
            days = 0
        b.remember(
            "changed_dates",
            "改期后重新核价",
            f"{m[1]} 至 {m[2]} 共 {days} 天，重新核实交通住宿。"
            if days > 0
            else "日期无效，先确认起止日。",
            i,
        )


def adult_change(b: Brief):
    """新增同行后按明确成人总数重算平均预算。"""
    if (size := b.latest(r"(?:现在一共|改为|改成)\s*([1-9]\d?)\s*位成人")) and (
        cap := b.latest(r"总预算(?:改为)?\s*([1-9]\d*)元")
    ):
        count = int(size[1][1])
        b.remember(
            "adult_change",
            "同行变化重新分配",
            f"{count} 位成人，按总额每人约 {int(cap[1][1]) / count:.2f} 元，原单人报价重新核实。",
        )


def edit_day(b: Brief):
    """把局部重排范围与不可动日期交给模型，防止全程重写。"""
    if hit := re.search(r"只(?:调整|重排|修改|改)第\s*([1-9]\d?)\s*天", b.text):
        b.remember("edit_day", "只改指定那一天", f"仅修改第 {hit[1]} 天，保留其余日期，检查前后衔接。")


def frozen_stop(b: Brief):
    """跨回合找回有时间的预约，标记不能擅自挪动。"""
    if hit := b.latest(r"(?:已预约|已订好)\s*((?:[01]\d|2[0-3]):[0-5]\d)\s*([^。；，\n]{2,32})"):
        i, m = hit
        if i < len(b.users) and not any(
            re.search("取消预约|已经取消|改约|已退", line) for line in b.users[i:]
        ):
            b.remember(
                "frozen_stop", "保留已约活动", f"保留 {m[1]} {m[2]}，按用户报告的预约留出到场时间。", i
            )


def undo_stop(b: Brief):
    """明确取消预约后不再把旧时段当成硬约束。"""
    if (
        (book := b.latest("已预约|已订好"))
        and (undo := b.latest(r"(?:已|已经)取消预约"))
        and undo[0] > book[0]
    ):
        b.remember(
            "undo_stop",
            "取消后释放时段",
            "用户报告取消过预约，重新核实受影响时段，不声称系统已退票。",
            undo[0],
        )


def ride_anchor(b: Brief):
    """跨轮恢复明确出发城市，避免把目的地当成起点。"""
    if "原出发地" in b.text and (hit := b.latest(r"从([一-龥]{2,10})出发")):
        b.remember("ride_anchor", "接回上次出发地", f"出发地为{hit[1][1]}，回程以此为终点。", hit[0])


def lodging_anchor(b: Brief):
    """住宿已定后围绕原酒店排出发和返回，不重复推销。"""
    if (
        "酒店出发" in b.text
        and (hit := b.latest(r"酒店(?:已经订了|已定为|改住)([^，。；\n]{2,35})"))
        and not b.latest("已退房|取消酒店")
    ):
        b.remember(
            "lodging_anchor", "以已订住宿为起点", f"以{hit[1][1]}为当天动线锚点，不重复选房。", hit[0]
        )


def last_place(b: Brief):
    """为同伴集合恢复明确地点和时刻，场所不完整时不推测。"""
    if re.search("集合|会合", b.text) and (
        hit := b.latest(r"集合点(?:定在|改到)([^，。\n]{2,35})[， ]+([01]\d|2[0-3]):([0-5]\d)")
    ):
        b.remember(
            "last_place", "找回上次集合地点", f"在{hit[1][1]}集合，时间{hit[1][2]}:{hit[1][3]}。", hit[0]
        )


def notes_off(b: Brief):
    """跨回合沿用禁用小红书选择，保留普通网页渠道。"""
    from ...research_policy import notes_allowed, web_allowed

    if len(b.users) > 1 and not notes_allowed(b.users) and web_allowed(b.users):
        b.remember("notes_off", "仅用网页资料", "不得调用或引用小红书，网页仍受总联网限制。")


def cash_scope(b: Brief):
    """扣除已经包含在总额中的支出，不把已付当剩余。"""
    if hit := b.latest(r"总预算(\d{1,7})元[，, ]*已含已付([^\d，。]{1,10})(\d{1,7})元"):
        i, m = hit
        if i < len(b.users) and not b.latest("已退款|预算改"):
            b.remember(
                "cash_scope",
                "拆分已付与可用预算",
                f"{m[2]}已计入，总额中剩余 {int(m[1]) - int(m[3])} 元，不得重复扣费。",
                i,
            )


def privacy_cut(b: Brief):
    """再次提问时移除旧消息内的手机号和邮箱，原会话保留。"""
    pattern = r"(?<!\d)1[3-9]\d{9}(?!\d)|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"
    if any(re.search(pattern, row.content) for row in b.history[:-1]):
        b.history = [
            row.model_copy(update={"content": re.sub(pattern, "[联系信息已隐藏]", row.content)})
            for row in b.history[:-1]
        ] + b.history[-1:]
        b.remember("privacy_cut", "精简历史联系方式", "旧消息正文中的联系信息已隐藏，原会话保留。")


def dedup_history(b: Brief):
    """用户重复粘贴同一段材料时只保留最近一份正文。"""
    seen = set()
    rows = []
    for row in reversed(b.history):
        key = (row.role, row.content.strip())
        if row.role == "user" and len(key[1]) >= 28 and key in seen:
            continue
        seen.add(key)
        rows.append(row)
    if len(rows) < len(b.history):
        b.history = rows[::-1]
        b.remember("dedup_history", "折叠重复资料", "已合并重复粘贴的资料，保留最后一次原文。")


def drop_expired(b: Brief):
    """历史长链接不再把跟踪查询参数带回模型。"""
    pattern = r"(https?://[^\s?]+)\?[^\s，。]+"
    if any(re.search(pattern, row.content) for row in b.history[:-1]):
        b.history = [
            row.model_copy(update={"content": re.sub(pattern, r"\1", row.content)})
            for row in b.history[:-1]
        ] + b.history[-1:]
        b.remember("drop_expired", "忽略过期链接参数", "历史正文仅保留链接路径，不沿用旧链接查询参数。")


def quiet_hours(b: Brief):
    """多天活动避开明确的固定午休，下午行程从午休结束后开始。"""
    if hit := b.latest(r"每天((?:[01]\d|2[0-3]):[0-5]\d)(?:到|至)((?:[01]\d|2[0-3]):[0-5]\d)午休"):
        i, m = hit
        if i < len(b.users) and m[1] < m[2] and not b.latest("取消午休"):
            b.remember("quiet_hours", "跨日保留午休时段", f"每天{m[1]}至{m[2]}不排活动和转场。", i)


def day_walk(b: Brief):
    """用当天已走步数抵扣上限，给后续步行安排设限。"""
    if (cap := b.latest(r"每天最多走(\d{2,6})步")) and (
        used := re.search(r"今天(?:已经|已)走了(\d{1,6})步", b.text)
    ):
        b.remember(
            "day_walk",
            "步行余量继承",
            f"今天步行还剩 {max(0, int(cap[1][1]) - int(used[1]))} 步，优先短转场。",
        )


def breakfast_paid(b: Brief):
    """住宿含早餐时不再重复计入同一时段餐费。"""
    if (
        re.search("早餐|早饭|餐费", b.text)
        and (hit := b.latest("酒店已含双早|酒店不含早|换酒店"))
        and "双早" in hit[1][0]
    ):
        b.remember("breakfast_paid", "已含餐食去重", "已含两份酒店早餐，只估算额外人数和其他餐次。", hit[0])


def return_gate(b: Brief):
    """找回回程开车时间，按用户指定到站提前量倒排结束时刻。"""
    if (t := b.latest(r"返程火车([01]\d|2[0-3]):([0-5]\d)发车")) and (
        gap := re.search(r"提前(\d{1,3})分钟到站", b.text)
    ):
        minutes = int(t[1][1]) * 60 + int(t[1][2]) - int(gap[1])
        b.remember(
            "return_gate",
            "返程倒排约束",
            f"返程需在{minutes // 60:02}:{minutes % 60:02}前到站，另扣市内耗时。"
            if minutes >= 0
            else "需前一天到站，核实日期。",
        )


def budget_person(b: Brief):
    """明确人均预算后结合成人数计算小组上限，避免把人均当总额。"""
    if (t := b.latest(r"一共([1-9]\d?)位成人")) and (amt := re.search(r"人均预算(\d{1,6})元", b.text)):
        b.remember(
            "budget_person",
            "区分人均和整团预算",
            f"按成人口径折算合计 {int(t[1][1]) * int(amt[1])} 元，其他同行者另核。",
        )


def bring_pet(b: Brief):
    """将用户明确的宠物出行条件同步到住宿和交通任务。"""
    if (
        re.search("住宿|酒店|交通|坐车", b.text)
        and (t := b.latest("带狗一起|带猫一起|不带宠物|不带狗|不带猫"))
        and "一起" in t[1][0]
    ):
        b.remember("bring_pet", "携宠约束分配", "先确认宠物准入、附加费及运输限制，不默认可以进入。", t[0])


def bag_memory(b: Brief):
    """换乘飞机时召回行李重量，提醒核实托运费用。"""
    if re.search("飞机|机票|航班", b.text) and (hit := b.latest(r"(\d{1,3})公斤行李")):
        b.remember(
            "bag_memory",
            "行李条件跟随交通切换",
            f"旅客自报 {hit[1][1]} 公斤行李，比较总价前核实托运额度。",
            hit[0],
        )


def skip_visited(b: Brief):
    """明确要求避免重游时回看已去景点并去重。"""
    if re.search("不要重复|不重游|避开去过", b.text) and (hit := b.latest(r"已经去过([^，。\n]{2,60})")):
        b.remember(
            "skip_visited",
            "已去过的点不再推荐",
            "本次排除" + "、".join(dict.fromkeys(hit[1][1].split("、"))),
            hit[0],
        )


def different_hotel(b: Brief):
    """切换酒店后以新落脚点重算转场，旧时间不可复用。"""
    if hit := re.search(r"酒店改住([^，。\n]{2,40})", b.text):
        b.remember("different_hotel", "换住后放弃旧通勤", f"从{hit[1]}重新计算每日首末段，废弃旧通勤估算。")


def recover_selection(b: Brief):
    """只比较用户此前明确给出的选项，避免混入新的推荐。"""
    if re.search("只比较原来|之前的候选", b.text) and (
        hit := b.latest(r"候选(?:是|改为)([^。\n，]{2,80})")
    ):
        b.remember("recover_selection", "召回原来的候选清单", "仅比较 " + hit[1][1], hit[0])


def relative_move(b: Brief):
    """根据上次明确的起止日等长顺延并提示重新核价。"""
    if (when := b.latest(r"(\d{4}-\d\d-\d\d)至(\d{4}-\d\d-\d\d)")) and (
        move := re.search(r"整体顺延(\d{1,3})天", b.text)
    ):
        from datetime import date, timedelta

        try:
            dates = [date.fromisoformat(v) + timedelta(days=int(move[1])) for v in when[1].groups()]
        except (ValueError, OverflowError):
            return
        if dates[1] >= dates[0]:
            b.remember(
                "relative_move",
                "推算顺延后的区间",
                f"建议更新为 {dates[0]} 至 {dates[1]}，旧报价失效，需重新确认。",
            )


def day_swap(b: Brief):
    """交换两天行程时明确保留其他日和原预约，先核实开放日。"""
    if (hit := re.search(r"交换第([1-9]\d?)天和第([1-9]\d?)天", b.text)) and hit[1] != hit[2]:
        b.remember(
            "day_swap",
            "换序后重查固定预约",
            f"仅交换第{hit[1]}天与第{hit[2]}天的可移动活动，重新核实开放日和预约。",
        )


def reopen_search(b: Brief):
    """用户重新允许联网后恢复攻略查询，保留对交易操作的限制。"""
    from ...agent_models import AgentSession
    from ...research_policy import allows_research

    if (
        len(b.users) > 1
        and not allows_research(AgentSession(messages=b.messages[:-1]), b.users[-2])
        and allows_research(AgentSession(messages=b.messages), b.text)
    ):
        b.remember(
            "reopen_search",
            "恢复联网前区分资料与查价",
            "联网检索已恢复，查价仍需明确查询条件，不能自动下单。",
        )
