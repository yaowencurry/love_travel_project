"""用户可复查的服务端证据。刻意与模型的输出类型分离，模型不能给自己签发核对结论。"""

from typing import Literal

from pydantic import BaseModel, Field


class Intervention(BaseModel):
    """只生成可编辑的草稿，不允许直接触发查价、订单或页面跳转。"""

    template: str = Field(max_length=360)
    label: str = Field(default="", max_length=48)
    initial: str = Field(default="", max_length=40)


class Check(BaseModel):
    intervention: Intervention | None = None
    key: str = Field(max_length=64)
    title: str = Field(max_length=60)
    detail: str = Field(max_length=600)
    level: Literal["corrected", "notice", "checked", "action"] = "notice"
