"""行程实付记录。与工具报价、分项预算独立保存，所有金额使用人民币分。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Category = Literal["transport", "parking", "charging", "meal", "hotel", "attraction", "other"]


class ActualExpense(BaseModel):
    """用途仅供本机核账，不要求上传支付凭证或交易标识。"""
    category: Category
    label: str = Field(min_length=1, max_length=80)
    cents: int = Field(strict=True, gt=0, le=10_000_000_000)
    # 预付和补款可以发生在行程之外。老记录日期未知，不用归档时间代填。
    spent_on: date | None = None

    @field_validator("spent_on", mode="before")
    @classmethod
    def calendar_day(cls, value: object) -> object:
        """消费日期使用当地日历日，拒绝被解析为时间戳的数字。"""
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
            raise ValueError("请填写有效的消费日期。")
        return value

    @field_validator("label")
    @classmethod
    def single_line(cls, value: str) -> str:
        label = value.strip()
        if not label or len(label.splitlines()) != 1:
            raise ValueError("请用一行文字填写支出用途。")
        return label


def update_expenses(entries: list[ActualExpense], item: ActualExpense | None, remove: int | None,
                    replace: int | None = None) -> None:
    """按版本校验后的序号原位修改，同名消费互不影响。满额时仍允许更正。"""
    if replace is not None:
        if item is None or remove is not None or not 0 <= replace < len(entries):
            raise ValueError("请核对要更正的支出。")
        entries[replace] = item
    elif item is not None and remove is None:
        if len(entries) >= 1000:
            raise ValueError("每趟旅行最多记录 1000 笔支出。")
        entries.append(item)
    elif item is None and remove is not None and 0 <= remove < len(entries):
        entries.pop(remove)
    else:
        raise ValueError("请核对要修改的支出。")
