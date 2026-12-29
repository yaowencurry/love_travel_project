"""本机出行档案的传输契约。服务器只在单次请求中处理当前档案，不写入共享行程。"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .user_tools import UserContext

Short = Annotated[str, Field(max_length=180)]
Task = Literal["景点", "住宿", "餐饮", "交通", "活动"]
Status = Literal["有票", "售罄", "不足", "未开售", "闭馆", "失败", "未知"]


class Memory(BaseModel):
    """同类事实按来源、适用范围、时间和置信度区分。"""

    key: Short
    text: Short
    source: Short = "主动保存"
    scope: Short = "通用"
    reason: Short = ""
    weight: int = Field(default=100, ge=0, le=100)
    count: int = Field(default=1, ge=1)
    enabled: bool = True
    confirmed: bool = True
    updated: date = Field(default_factory=date.today)
    until: date | None = None


class Pick(BaseModel):
    """推荐标识只在首次登记时创建，反馈或重复推送不生成新的推荐。"""

    id: Short = Field(default_factory=lambda: uuid4().hex)
    task: Task = "景点"
    name: Short
    tags: list[Short] = Field(default_factory=list, max_length=12)
    verdict: Literal["待定", "接受", "拒绝", "咨询", "比较", "暂缓"] = "待定"
    reason: Short = ""
    exposed: bool = True


class Ticket(BaseModel):
    """按具体日期、场次和来源管理票况，未知及查询失败均不等于售罄。"""

    place: Short
    state: Status
    day: Short = ""
    slot: Short = ""
    source: Short = "用户提供"
    checked: Short = ""
    left: int | None = Field(default=None, ge=0)
    price: int | None = Field(default=None, ge=0)
    link: Short = ""


class Option(BaseModel):
    name: Short
    tags: list[Short] = Field(default_factory=list, max_length=12)
    cost: int | None = Field(default=None, ge=0)
    ride: int | None = Field(default=None, ge=0)
    stay: int | None = Field(default=None, ge=0)
    score: int = 0


class Profile(BaseModel):
    name: Short = ""
    enabled: bool = True
    learn: bool = False
    entries: list[Memory] = Field(default_factory=list, max_length=100)
    seen: list[Short] = Field(default_factory=list, max_length=100)
    notes: list[Short] = Field(default_factory=list, max_length=60)
    hidden: list[Short] = Field(default_factory=list, max_length=40)


class Trip(BaseModel):
    """与偏好分开保存的单次行程事实。不同会话不可继承拒绝记录和余票。"""

    ignore: bool = False
    task: Task = "景点"
    picks: list[Pick] = Field(default_factory=list, max_length=120)
    tickets: list[Ticket] = Field(default_factory=list, max_length=80)
    options: list[Option] = Field(default_factory=list, max_length=60)
    constraints: list[Short] = Field(default_factory=list, max_length=50)
    strategies: list[Short] = Field(default_factory=list, max_length=30)
    pinned: list[Short] = Field(default_factory=list, max_length=40)
    excluded: list[Short] = Field(default_factory=list, max_length=60)
    events: list[Short] = Field(default_factory=list, max_length=80)
    origin: Short = ""
    date_key: Short = ""
    required: list[Short] = Field(default_factory=list, max_length=20)
    forbidden: list[Short] = Field(default_factory=list, max_length=20)
    max_cost: int | None = Field(default=None, ge=0)
    max_ride: int | None = Field(default=None, ge=0)
    window: int | None = Field(default=None, ge=0)
    route: list[Short] = Field(default_factory=list, max_length=40)
    previous: list[Short] = Field(default_factory=list, max_length=40)
    group: int = Field(default=1, ge=1, le=99)


class Command(BaseModel):
    remember_request: bool = False
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=12)
    op: str = Field(default="", max_length=64)
    value: str = Field(default="", max_length=24000)
    profile: Profile = Field(default_factory=Profile)
    trip: Trip = Field(default_factory=Trip)
    names: list[Short] = Field(default_factory=list, max_length=25)
    reply: str = Field(default="", max_length=12000)
    reply_id: Short = ""


class Hint(BaseModel):
    """只将本轮需要的决策材料传给模型，禁止把整份本机档案带入共享会话。"""

    user_context: UserContext | None = None
    preferences: list[Short] = Field(default_factory=list, max_length=20)
    instructions: list[Short] = Field(default_factory=list, max_length=30)
    avoid: list[Short] = Field(default_factory=list, max_length=60)
    alternatives: list[Short] = Field(default_factory=list, max_length=20)
    feedback: list[Short] = Field(default_factory=list, max_length=16)


class Result(BaseModel):
    message: str
    profile: Profile
    trip: Trip
    action: Literal["save", "create", "switch", "delete", "close", "rename", "read"] = (
        "save"
    )
    hints: Hint = Field(default_factory=Hint)


class Suggestion(BaseModel):
    """模型只标注回复中出现的具体建议。每个地点的稳定标识由本地档案分配。"""

    name: Short
    task: Task = "景点"
    tags: list[Short] = Field(default_factory=list, max_length=8)
    primary: bool = False


class Interpretation(BaseModel):
    """语义识别仅可引用本轮已展示的推荐，无法消歧时保持原样。"""

    target: Short = ""
    verdict: Literal["未知", "接受", "拒绝", "咨询", "比较", "暂缓"] = "未知"
    reason: Short = ""
    sold_out: Short = ""
    # 对售罄及记忆等跨轮状态，必须同时提供逐字原文，缺少证据只保留普通对话。
    sold_evidence: Short = ""
    preferences: list[Short] = Field(default_factory=list, max_length=5)
    save_evidence: Short = ""


Command.model_rebuild()
