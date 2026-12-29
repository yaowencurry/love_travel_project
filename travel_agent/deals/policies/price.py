"""报价核对。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, money, registry


def breakdown(b: Board):
    """逐项对照全程税前、税额和实际参考价。"""
    b.show(
        lambda o: (
            f"税前 {money(o.pretax)} · 税费 {money(o.tax)} · 报价 {money(o.total)}"
        )
    )


bind = registry("报价核对", ["hotel"])
rules = [
    bind(
        "breakdown", "拆开税费", "逐项对照全程税前、税额和实际参考价", "", breakdown
    ),
]
