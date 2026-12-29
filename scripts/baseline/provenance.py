"""只给新批次记录可重演资料。历史目录保持原样，不补写、不根据当前环境猜测历史状态。"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import re
import shutil
from zoneinfo import ZoneInfo

EXCLUDED = {"__pycache__", "node_modules", "dist", "build", "coverage", "generated", "snapshot"}


def digest(root: Path) -> dict[str, str]:
    """只采集指定源码目录里的程序和样式，不读取私有配置、个人归档或依赖目录。"""
    hashes = {}
    for directory, dirs, files in os.walk(root):
        parent = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED and not d.startswith("."))
        for name in sorted(files):
            path = parent / name
            if not path.is_symlink() and path.suffix in {".py", ".tsx", ".ts", ".css"}:
                hashes[str(path.relative_to(root))] = sha256(path.read_bytes()).hexdigest()
    return hashes


def capabilities() -> dict[str, str | None]:
    """只记录库版本与命令可见性。依赖存在不能证明真实渠道有权限或能拿到报价。"""
    packages = {}
    for name in ("openai", "pydantic", "httpx", "mcp"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return packages


def write_manifest(repo: Path, root: Path, workers: int | None) -> None:
    """只复制可执行的评测源码和明确列出的题库，前端只留指纹，不误称走了页面。"""
    # 评测程序来自真正执行的模块，后端和题库可能位于另一份隔离工作树。
    runner = Path(__file__).resolve().parent
    frozen = root / "scripts" / "baseline"
    frozen.mkdir(parents=True)
    for path in [*runner.glob("*.py"), runner / "cases.json", runner / "extension.json"]:
        shutil.copyfile(path, frozen / path.name)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    raw = (root / "cases.json").read_bytes()
    questions = json.loads(raw)
    # 固定日期按题预警，保留原输入和分母。相对日期必须由当天的人工复核，不能擅自顺延。
    dates = {}
    for case in questions:
        text = " ".join(case["messages"])
        absolute = [f"{y}-{int(m):02}-{int(d):02}" for y, m, d in
                    re.findall(r"(20\d{2})[年/-](\d{1,2})[月/-](\d{1,2})", text)]
        dates[case["id"]] = {"past": [v for v in absolute if v < now.date().isoformat()],
                             "relative": bool(re.search("今天|明天|明晚|后天|本周|周末|下周|今晚", text))}
    info = {"version": 1, "captured": now.isoformat(), "workers": workers, "dates": dates,
            "python": platform.python_version(), "libraries": capabilities(), "browser_run": False,
            "suite": sha256(raw).hexdigest(), "backend": digest(root / "travel_agent"),
            "runner": digest(frozen), "frontend": digest(repo / "web" / "src")}
    (root / "manifest.json").write_text(json.dumps(info, ensure_ascii=False, indent=2))


def verify_manifest(root: Path) -> None:
    """中途更换运行器或改动冻结副本必须另起批次。工作树新开发不影响旧副本。"""
    path = root / "manifest.json"
    if not path.exists():
        return
    info = json.loads(path.read_text())
    if (digest(root / "travel_agent") != info["backend"]
            or digest(root / "scripts" / "baseline") != info["runner"]
            or digest(Path(__file__).resolve().parent) != info["runner"]
            or sha256((root / "cases.json").read_bytes()).hexdigest() != info["suite"]):
        raise ValueError("冻结的源码、题库或评测程序已变化，请另起批次。")
