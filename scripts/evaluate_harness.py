"""回放已存的模拟场景，独立核对事实、拒绝项和动作结果。无需密钥，不访问网络。

在仓库根目录执行 python -m scripts.evaluate_harness。退出码 1 表示存在失败。
此处的输入是刻意构造的边界样本，不能用通过率估算模型在线准确率。
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from tests.test_harness import cases, evaluate


def evaluate_suite(paths: list[Path]) -> dict:
    """分别统计被纠正的错误、保留的答复及失败，保留对应的用例名供复查。"""
    counts = Counter()
    failures = []
    for path in paths:
        case = json.loads(path.read_text())
        try:
            report = evaluate(case)
            check = next((c for c in report.checks if case["expected"] in c.title + c.detail), None)
            answer = report.correction or case["answer"]
            if not check:
                raise ValueError("预期操作没有执行")
            if any(t in answer for t in case.get("forbid", [])):
                raise ValueError("已知错误仍可见")
            if any(
                t not in answer + " ".join(c.detail for c in report.checks)
                for t in case.get("validate", [])
            ):
                raise ValueError("缺少预期输出")
            if check.level == "corrected" and not report.correction:
                raise ValueError("仅提示风险而未改正回复")
            counts[check.level] += 1
        except (AssertionError, ValueError, TypeError, KeyError) as error:
            failures.append({"case": path.stem, "error": str(error)[:150]})
    return {
        "synthetic": True,
        "live_model_calls": 0,
        "total": len(paths),
        "passed": sum(counts.values()),
        "outcomes": dict(counts),
        "failures": failures,
    }


if __name__ == "__main__":
    report = evaluate_suite(cases)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report["failures"])))
