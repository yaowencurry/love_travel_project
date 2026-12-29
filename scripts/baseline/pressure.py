"""根据已经完成的任务调整下一批的并行度。只控制排队，不改变题序、时限或评分。"""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass


@dataclass
class Window:
    """小批开始，遇长尾或限流减半，一组稳定返回后再缓慢增加。"""
    maximum: int
    healthy: int = 0

    def __post_init__(self):
        if self.maximum < 1:
            raise ValueError("并发数必须为正")
        self.limit = min(self.maximum, 6)

    def observe(self, calls):
        # 不把工具慢、模型答错、业务拒绝当成网关故障。没有收到的请求也不能算健康样本。
        if not calls:
            return
        slow = max(c["seconds"] for c in calls)
        if slow >= 60 or any(c.get("status")==429 or not c.get("received") for c in calls):
            self.limit = max(1, self.limit // 2)
            self.healthy = 0
        elif slow <= 25:
            self.healthy += 1
            if self.healthy >= max(3, self.limit):
                self.limit = min(self.maximum, self.limit + 1)
                self.healthy = 0
        else:
            self.healthy = 0


class Admission:
    """缩容时只等待在途请求完成，不能取消已经发生费用的任务。"""
    def __init__(self, maximum: int):
        self.window = Window(maximum)
        self.active = 0
        self.changed = asyncio.Condition()
        self.disconnects = 0
        self.stopped = False
        self.schema_rejected = False

    def observe(self, calls):
        """按完成的任务计数，单任务内部重连不能重复计数。停发后只排空在途任务。"""
        self.window.observe(calls)
        # 响应协议由整批共用，首个明确拒绝立即停止派发。普通 400 不推断成全局故障。
        if any(c.get("schema_rejected") for c in calls):
            self.schema_rejected = self.stopped = True
            return
        # 只对整个任务都未收到响应的连接故障熔断。读超时或模型答错仍保留原始评分。
        if calls and all(not c.get("received") and (c.get("cause") in {"ConnectTimeout", "ConnectError"}
                         or c.get("status") in {401, 402, 403}) for c in calls):
            self.disconnects += 1
            if self.disconnects >= 3:
                self.stopped = True
        elif calls:
            self.disconnects = 0

    @asynccontextmanager
    async def slot(self):
        async with self.changed:
            await self.changed.wait_for(lambda: self.stopped or self.active < self.window.limit)
            admitted = not self.stopped
            if admitted:
                self.active += 1
        if not admitted:
            # 不创建任务目录，后续 resume 才能准确判断哪些需求从未发送。
            yield None
            return
        try:
            yield self.window.limit
        finally:
            async with self.changed:
                self.active -= 1
                self.changed.notify_all()
