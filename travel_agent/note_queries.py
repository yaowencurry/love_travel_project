"""笔记输入只接受小红书来源；地点、用户偏好与笔记正文分别处理。"""

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from travel_agent.models import TripRequest


# CLI 可以读取长链接。短链接只允许跳到小红书笔记页，不跟随任意站点。
NOTE_LINK = re.compile(
    r"https?://(?:www\.xiaohongshu\.com/(?:explore|discovery/item|search_result)/|xhslink\.com/)[A-Za-z0-9_/?=&%.-]+"
)
TOPICS = (
    "停车",
    "入口",
    "拍照",
    "机位",
    "亲子",
    "徒步",
    "美食",
    "自驾",
    "充电",
    "住宿",
    "露营",
    "滑雪",
    "温泉",
)


@dataclass(frozen=True)
class NoteTarget:
    """首轮只用用户给出的地名和主题，不构造未确认的出发地、预算或报价。"""

    destination: str
    interests: list[str] = field(default_factory=list)


def initial_target(text: str) -> NoteTarget | None:
    """普通首轮尚无结构化行程。只有明确要求查笔记且有单一目标时才提前读取。"""
    if latest_link([text]):
        return NoteTarget("用户分享的笔记")
    if not re.search(r"(?:查|搜|参考|看看|看一下|检索)小红书|小红书(?:查|搜|上查|上搜)", text):
        return None
    match = re.search(
        r"(?:从[一-龥]{2,10}?(?:到|去|前往)|目的地[是为:： ]*|(?:^|[，,。 ])去)"
        r"([一-龥·]{2,16}?)(?=玩[一二两三四五六七八九十0-9]|[，,。；;！!？?\s\d]|$)",
        text,
    )
    if not match or re.search(r"或者|还是|和|以及|我的|小红书|找人|手机号", match[1]):
        return None
    return NoteTarget(match[1])


def latest_link(messages: list[str]) -> str | None:
    """用户后发的分享链接优先；聊天里的标点不属于链接。"""
    # 允许以之前分享的顺序指定一篇，序号越界时禁止静默改读另一篇。
    from .briefing.core import normalize

    messages = list(normalize(messages).messages)
    # 更换目的地后，未重新分享的笔记不能沿用到新城市。
    selected = None
    for message in reversed(messages):
        if selected is None and (match := re.search(r"只读第(\d+)篇", message)):
            selected = int(match.group(1)[:6])
        if re.search(r"忽略(?:之前的|旧)?链接|不看这篇|重新按关键词搜", message):
            return None
        # 同条消息给出多篇时，采用最后一篇，避免始终读取第一篇。
        links = NOTE_LINK.findall(message)
        links = list(dict.fromkeys(link.rstrip(".") for link in links))
        if links:
            if selected is not None:
                return links[selected - 1].rstrip(".") if 0 < selected <= len(links) else None
            return links[-1].rstrip(".")
        if re.search(r"目的地改(?:为|成)|换个城市|换目的地", message):
            return None
    return None


def _base_terms(request: TripRequest | NoteTarget, messages: list[str]) -> str:
    """用用户提到的主题生成检索词，让行程各阶段复用同一份笔记。"""
    # 目的地可能带导航备注。备注保留在行程和缓存的目的地校验里，
    # 搜索时只提交地名，避免路线、出发时间等长描述淹没真正要查的主题。
    destination = re.sub(r"[（(](?:导航至|导航到|导航：)[^）)]*[）)]", "", request.destination).strip()
    terms = [destination or request.destination]
    for message in reversed(messages):
        # “不住宿”“无需停车”等排除条件不要拼成积极检索词。
        positive = re.sub(r"(?:不需要|不安排|不考虑|无需|不含|不)(?:" + "|".join(TOPICS) + ")", "", message)
        topics = [word for word in TOPICS if word in positive]
        if topics:
            terms.extend(topics)
            break
    else:
        # 没有常见主题时，保留用户自己写过的兴趣词。无聊天记录的调用沿用请求偏好。
        terms.extend(
            word for word in request.interests if not messages or any(word in msg for msg in messages)
        )
    if len(terms) == 1:
        terms.append("旅行攻略")
    return " ".join(dict.fromkeys(terms))


def search_terms(request: TripRequest | NoteTarget, messages: list[str]) -> str:
    "仅把用户明确指定的检索意图交给提供方，避免把完整聊天和个人信息外发。"
    from .briefing.query import refine
    from .briefing.core import normalize

    context = normalize(messages)
    # 清空偏好后保留地名，新的偏好从清空指令之后重新累计。
    remaining = re.split(r"重置检索主题|清空搜索兴趣", context.text)[-1]
    # 旧调用没有聊天记录时由请求本身提供主题；主动清空时才丢弃旧兴趣。
    default = _base_terms(request, remaining.splitlines() if remaining or not context.messages else [""])
    return refine(context, default)


async def resolve_note_url(url: str, timeout: float) -> str:
    """短链只请求公开跳转地址。校验 Location 后再交给 CLI，不传登录信息。"""
    if urlsplit(url).hostname != "xhslink.com":
        return url
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        response = await client.get(url.replace("http://", "https://", 1))
    target = urljoin(url, response.headers.get("location", ""))
    if (
        response.is_redirect
        and urlsplit(target).hostname == "www.xiaohongshu.com"
        and NOTE_LINK.fullmatch(target)
        and target.startswith("https://")
    ):
        return target
    raise ValueError("unsupported_share_link")
