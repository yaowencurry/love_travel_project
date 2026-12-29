"""用户确认后的约束只保存必要字段，原订单及联系人信息不进入归档。"""
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Literal
from pydantic import BaseModel, Field, model_validator
from travel_agent.map_models import Place

if TYPE_CHECKING:
    from travel_agent.agent_models import AgentSession


class Reservation(BaseModel):
    kind: Literal["train", "hotel", "admission", "flight"]
    name: str = Field(min_length=1, max_length=80)
    day: int = Field(ge=1, le=30)
    date: date
    deadline: time
    place: Place
    buffer_minutes: int = Field(ge=0, le=240)
    cancel_by: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")

    @model_validator(mode="after")
    def check_cancellation(self) -> "Reservation":
        """取消期限可以早于出发日，仅限定为同一北京时间口径下不晚于最晚到店。"""
        if self.cancel_by is not None:
            cutoff = datetime.fromisoformat(self.cancel_by)
            if self.kind != "hotel" or cutoff > datetime.combine(self.date, self.deadline.replace(tzinfo=None)):
                raise ValueError("请核对酒店取消期限和最晚到店时间。")
        return self

    @property
    def deadline_label(self) -> str:
        """导出和日历共用票面时刻含义，航班按起飞时刻记录，不推测登机截止时间。"""
        return {"train":"发车", "hotel":"最晚到店", "admission":"入场", "flight":"起飞"}[self.kind]


def calendar_numbers(session: "AgentSession") -> list[int]:
    """兼容旧版导出的序号，防止错位后向日历应用发送属于另一条预订的标识。"""
    numbers = session.reservation_calendar_numbers
    if numbers is None:
        return list(range(len(session.reservations)))
    if (len(numbers) != len(session.reservations) or len(set(numbers)) != len(numbers)
            or any(number < 0 or number >= session.next_reservation_number for number in numbers)):
        raise ValueError("预订与日历编号不一致，请核对行程归档。")
    return numbers


def remove_reservation(session: "AgentSession", index: int) -> None:
    """先记下下一条可用编号，再删除相应记录。即使删光预订也不复用旧编号。"""
    if not 0 <= index < len(session.reservations):
        raise ValueError("找不到这条预订，请刷新行程。")
    numbers = calendar_numbers(session)
    if session.reservation_calendar_numbers is None:
        session.next_reservation_number = len(numbers)
        session.reservation_calendar_numbers = numbers
    session.reservation_calendar_numbers.pop(index)
    session.reservations.pop(index)


class ReservationEdit(BaseModel):
    """以版本校验通过的归档序号替换整条预订，保持原日历事件编号。"""
    index: int = Field(strict=True, ge=0)
    booking: Reservation


def validate_reservation(session: "AgentSession", item: Reservation, replacing: int | None = None) -> None:
    """有真实行程日期时交叉核对天数；旧行程由用户指定对应天数。"""
    snap = session.snapshots[-1]
    if not any(day.day == item.day for day in snap.itinerary):
        raise ValueError("请选择行程内的日期。")
    dates = snap.temporal_context.date_range if snap.temporal_context else None
    if dates and dates.start + timedelta(days=item.day - 1) != item.date:
        raise ValueError("确认单日期和选中的行程日不一致。")
    # 增补取消提醒不能成为重复录入同一笔预订的理由。
    identity = item.model_dump(exclude={"cancel_by"})
    if any(index != replacing and saved.model_dump(exclude={"cancel_by"}) == identity
           for index, saved in enumerate(session.reservations)):
        raise ValueError("这条预订已经加入行程。")


def edit_reservation(session: "AgentSession", edit: ReservationEdit) -> None:
    """检查日期、重复记录后再替换。改签不改变已有归档的顺序或触发外部操作。"""
    if edit.index >= len(session.reservations):
        raise ValueError("找不到这条预订，请刷新行程。")
    validate_reservation(session, edit.booking, replacing=edit.index)
    session.reservations[edit.index] = edit.booking


def add_reservation(session: "AgentSession", item: Reservation) -> None:
    """新记录按归档顺序追加，历史编号独立于页面排序。"""
    validate_reservation(session, item)
    if session.reservation_calendar_numbers is not None:
        calendar_numbers(session).append(session.next_reservation_number)
        session.next_reservation_number += 1
    session.reservations.append(item)


class BufferEdit(BaseModel):
    """按当前归档中的位置更新预留时长；调用方先验证归档版本。"""
    index: int = Field(ge=0, strict=True)
    minutes: int = Field(ge=0, le=240, strict=True)
