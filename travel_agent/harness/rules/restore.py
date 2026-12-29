"""在只读归档上恢复行程。"""

import re

from ...deals.compare import money
from ..restore import Restore


def first_result(p: Restore):
    """尝试多次筛选后恢复这段会话最早的原始候选。"""
    if re.search(r"恢复最早|回到最初的报价", p.text):
        p.take("first_result", "回到最初的报价", p.archive[0], f"原始查询有 {len(p.archive[0].offers)} 项")


def recall_offer(p: Restore):
    """找回最近一次包含指定商品的完整口径，避免把其他日期价格移植过来。"""
    if m := re.search(r"找回(.{2,40}?)的报价", p.text):
        for source in reversed(p.archive):
            if items := [o for o in source.offers if o.title == m[1]]:
                p.take(
                    "recall_offer",
                    "按名称找回报价",
                    source.model_copy(update={"offers": items}),
                    f"{m[1]}，原查询日期 {source.query.start}",
                )
                return


def recall_city(p: Restore):
    """在多城任务中按城市恢复最近一次已查结果。"""
    if not (m := re.search(r"调出([一-龥]{2,12})的旧价格", p.text)):
        return
    if found := next((s for s in reversed(p.archive) if s.query.destination == m[1]), None):
        p.take(
            "recall_city",
            "按目的地找回记录",
            found,
            f"{found.query.destination}，原查询 {found.query.start}",
        )


def undo_filter(p: Restore):
    """找到同一查询中更宽的历史快照，还原被筛掉的选项。"""
    if re.search(r"撤回上次筛选|取消上一轮筛选", p.text):
        row = p.archive[-1]
        before = next(
            (
                s
                for s in reversed(p.archive[:-1])
                if s.query == row.query and len(s.offers) > len(row.offers)
            ),
            None,
        )
        p.take(
            "undo_filter",
            "撤回上次筛选",
            before or row,
            "已恢复筛选前记录" if before else "没有更早的宽松记录，保留当前结果",
        )


def resume_drop(p: Restore):
    """用户指定不可用选项后直接在历史副本中移除，其他条件不变。"""
    if m := re.search(r"旧报价去掉([^，。]{1,40})", p.text):
        row = p.archive[-1]
        if any(o.title == m[1] for o in row.offers):
            p.take(
                "resume_drop",
                "排除临时失效的选项",
                row.model_copy(update={"offers": [o for o in row.offers if o.title != m[1]]}),
                "仅此次剔除" + m[1],
            )


def no_risk(p: Restore):
    """从历史房型中找回明确有免费取消说明的选项，不承诺当前可退。"""
    if re.search(r"历史里找可取消住宿", p.text):
        row = p.archive[-1]
        if row.query.kind == "hotel":
            items = [o for o in row.offers if any(re.search("免[费費]取消", label) for label in o.labels)]
            p.take(
                "no_risk",
                "恢复有退改说明的住宿",
                row.model_copy(update={"offers": items}),
                f"原标签符合 {len(items)} 项，请重看截止时间",
            )


def resume_budget(p: Restore):
    """扣除用户最新支出后用剩余预算重新过滤历史住宿。"""
    if m := re.search(r"原报价按余额筛选，总额(\d{1,7})元，已花(\d{1,7})元", p.text):
        row = p.archive[-1]
        cap = (int(m[1]) - int(m[2])) * 100
        if row.query.kind == "hotel":
            p.take(
                "resume_budget",
                "恢复后按余额重筛",
                row.model_copy(
                    update={"offers": [o for o in row.offers if o.total is not None and o.total <= cap]}
                ),
                f"剩余 {money(cap)}，仅比较原住宿总价",
            )


def resume_pair(p: Restore):
    """只送入指定的两个历史商品，不混合不同检索口径。"""
    if m := re.search(r"从旧结果比较([^。和]+)和([^。]+)", p.text):
        row = p.archive[-1]
        matches = [o for o in row.offers if o.title in m.groups()]
        if len({o.title for o in matches}) == 2:
            p.take(
                "resume_pair",
                "恢复两项点名对比",
                row.model_copy(update={"offers": matches}),
                "仅比较同批两项",
            )


def restore_date(p: Restore):
    """避免不同日期的同酒店报价覆盖彼此。"""
    if not (m := re.search(r"调出(\d{4}-\d\d-\d\d)入住的记录", p.text)):
        return
    if found := next(
        (s for s in reversed(p.archive) if s.query.kind == "hotel" and str(s.query.start) == m[1]), None
    ):
        p.take("restore_date", "按原入住日期取回", found, f"入住 {m[1]}，离店 {found.query.end}")


def restore_by_kind(p: Restore):
    """交通与住宿交替查询后只接回指定任务，保留其他任务记录。"""
    if m := re.search(r"继续之前的(住宿|航班|列车)任务", p.text):
        kind = {"住宿": "hotel", "航班": "flight", "列车": "train"}[m[1]]
        if found := next((s for s in reversed(p.archive) if s.query.kind == kind), None):
            p.take("restore_by_kind", "单独恢复住宿任务", found, f"只恢复{m[1]}，其余任务未修改")
