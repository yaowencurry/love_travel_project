"""无状态的本机记忆与行程助手接口。不读写服务器行程，也不代用户下单。"""

from travel_agent.model_access import model_access
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from . import catalog
from .core import Spec
from .models import Command, Result

router = APIRouter(prefix="/api/planning")


@router.get("/guide", response_model=list[Spec])
def guides() -> list[Spec]:
    return [a.spec for a in catalog.actions]


@router.post("/guide", response_model=Result, dependencies=[model_access])
async def apply(command: Command) -> Result:
    try:
        if command.op == "extract":
            # 个人中心主动提取同样由模型选择原文，只创建待确认候选。
            from .core import require, result
            from .turn import interpret
            from .memory import remember_quotes

            require(command)
            command.remember_request = True
            vote = await interpret(command)
            found = remember_quotes(command, vote.preferences, explicit=True)
            return result(command, "待确认：" + "、".join(found) if found else "没有新的长期偏好。")
        if command.op == "turn":
            from .provider import refresh_inventory
            from .turn import interpret, process

            await refresh_inventory(command.trip)
            return process(command, await interpret(command))
        for action in catalog.actions:
            if command.op == action.spec.key:
                return action.apply(command)
        raise HTTPException(404, "未找到此项操作，请重新打开。")
    except (ValidationError, OverflowError, IndexError):
        raise HTTPException(422, "内容不完整或超出可用范围，原记录未修改。") from None
    except ValueError as exc:
        reason = str(exc)
        raise HTTPException(
            422,
            reason
            if reason and reason[0].isascii() is False
            else "请按示例检查数字、时间和分隔符。",
        ) from None
