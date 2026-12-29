"""检索恢复。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule


def age_limit(c: Context) -> int:
    """复用期限指读取时间，不宣称笔记的发布时间。"""
    value = c.number(r"只用(\d{1,4})分钟内的笔记")
    return min(value, 60) * 60 if value is not None else 900


def deadline(c: Context) -> int:
    """笔记来源独立于网页限时，避免长时间阻塞模型。"""
    value = c.number(r"笔记最多等(\d{1,3})秒")
    return min(value, 30) if value else 20


def read_count(c: Context, cap: int) -> int:
    """用户可以缩小阅读量，不得突破提供方设定。"""
    value = c.number(r"最多读(\d{1,2})篇")
    return min(value, cap) if value is not None else cap


def refresh(c: Context) -> str | None:
    """允许在同会话同主题下跳过成功缓存，重取正文。"""
    refresh_match = c.last(r"刷新笔记|重查笔记|刷新小红书")
    if not (refresh_match):
        return None
    return f"本次绕过成功缓存，按允许的范围重新获取。登录失败冷却期间仍需先恢复登录。"


def age(c: Context) -> str | None:
    """给已有笔记设置保鲜时间，超过期限后重查。"""
    age = c.number(r"只用(\d{1,7})(?![\d.])分钟内的笔记")
    if not (age is not None):
        return None
    return f"笔记读取记录复用期限 {age_limit(c) // 60} 分钟，按首次获取时间计算，不表示发帖时间。"


def relogin(c: Context) -> str | None:
    """用户修复登录后允许提前结束鉴权冷却期。"""
    login_match = c.last(r"已重新登录|重新检查登录")
    if not (login_match):
        return None
    return f"如需补查，可立即复查登录，不等五分钟冷却结束。实际状态以渠道返回为准。"


def wait_limit(c: Context) -> str | None:
    """控制整个来源等待时长，超时仍保留其他渠道结果。"""
    seconds = c.number(r"笔记最多等(\d{1,7})(?![\d.])秒")
    if not (seconds):
        return None
    return f"笔记渠道最多等待 {deadline(c)} 秒，超时继续规划，不将超时解释为没有攻略。"


def no_retry(c: Context) -> str | None:
    """登录状态读取瞬断时允许补一次，用户可显式禁止。"""
    disable_match = c.last(r"不要重试|不重试|禁止重试")
    if not (disable_match):
        return None
    return f"本地 HTTP 登录探测遇到连接错误时不重试。限流、认证失败和详情请求始终不重放。"


def collapse(c: Context) -> str | None:
    """按笔记标识合并重复搜索卡片，给不同作者的资料留位置。"""
    dedup_match = c.last(r"笔记去重|不要重复笔记")
    if not (dedup_match):
        return None
    return f"相同笔记只读一次，搜索卡片数量不能作为已读篇数。"


def limited(c: Context) -> str | None:
    """约束可读篇数，遇到失效候选时最多再尝试两条。"""
    count = c.number(r"最多读(\d{1,7})(?![\d.])篇")
    if not (count):
        return None
    return f"最多保留 {count} 篇正文，仍受渠道上限约束。失效时最多再尝试两个候选。"


def identity(c: Context) -> str | None:
    """排除标识不一致的笔记，避免把别处的攻略安到本地。"""
    verify_match = c.last(r"核对笔记出处|核实笔记来源")
    if not (verify_match):
        return None
    return f"比对候选和详情中提供的笔记标识，排除错配正文。标识缺失时不声称已验证身份。"


def independent(c: Context) -> str | None:
    """交叉印证时合并去空白后相同的正文，只有一份时显式降级。"""
    cross_match = c.last(r"交叉印证|多方印证|交叉验证")
    if not (cross_match):
        return None
    return f"相同正文仅算一份。少于两份则标注缺少印证，文字不同也不能证明消息独立。"


def try_again(c: Context) -> str | None:
    """同查询失败后45秒内避免自动重复等待，允许即时手动重试。"""
    retry_match = c.last(r"重试小红书|再试一次小红书")
    if not (retry_match):
        return None
    return f"本次跳过故障冷却，重新请求笔记服务。仍遵守来源和登录限制。"


area = Area(
    "检索恢复",
    (
        Rule("主动刷新笔记", refresh, "source", "杭州刷新笔记"),
        Rule("检索复用到期", age, "source", "只用5分钟内的笔记"),
        Rule("登录后立即复查", relogin, "source", "已重新登录小红书，请重查笔记"),
        Rule("小红书独立等待上限", wait_limit, "source", "查小红书，笔记最多等5秒"),
        Rule("瞬断重试控制", no_retry, "source", "小红书不要重试"),
        Rule("同篇来源合并", collapse, "source", "搜小红书，笔记去重"),
        Rule("失效详情补位", limited, "source", "小红书最多读2篇"),
        Rule("正文与候选核身", identity, "source", "核对笔记出处"),
        Rule("转载证据降级", independent, "source", "希望小红书攻略交叉印证"),
        Rule("连续故障冷却与手动重试", try_again, "source", "重试小红书"),
    ),
)
