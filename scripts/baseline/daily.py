"""每日评测入口。默认只读，正式运行复用原运行器，不引入新的模型调用或计分逻辑。"""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from .workspace import REPO, batch_path, freeze

DATA = Path(__file__).with_name("cases.json")
# 换题后必须明确版本与参照，不能用另一批题覆盖原有的每日序列。
V1 = "d8d4dfb2ca0079f5185037871a7cb0c8f44c4d38f592dc33f243083a0d5e4783"


def progress(root: Path, jobs: list[str]) -> tuple[int, list[str]]:
    """文件存在仅表示有结果。评分脚本仍需核对会话，不能在这里提前认定成功。"""
    done = sum((root / job / "result.json").is_file() for job in jobs)
    partial = [job for job in jobs if (root / job).exists() and not (root / job / "result.json").is_file()]
    print(root.name, f"已有结果 {done}/{len(jobs)}，在途或残缺 {partial}，"
          f"未启动 {len(jobs)-done-len(partial)}", flush=True)
    return done, partial


def launch(root: Path, limit: int, workers: int, lock_fd: int) -> None:
    """让原运行器在独立进程加载冻结源码并检查 Airouter。父进程意外退出时子进程仍持锁。"""
    subprocess.run(
        [sys.executable, "-B", "-m", "scripts.baseline.run",
         "--limit", str(limit), "--workers", str(workers)],
        cwd=REPO, env={**os.environ, "TRAVEL_EVAL_BATCH": root.name},
        pass_fds=(lock_fd,), check=True,
    )


def run_daily(root: Path, jobs: list[str], resume: bool) -> None:
    """只在显式新建或续跑时调用。一次任务失败也保留原结果，不做 recover。"""
    root.parent.mkdir(parents=True, exist_ok=True)
    with (root.parent / f".{root.name}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("本批已有评测进程，请只查进度。") from None
        if root.is_symlink():
            raise SystemExit("批次不能是符号链接。")
        done, _ = progress(root, jobs)
        if done == len(jobs):
            print("已收齐，跳过真实调用。请离线复算。")
            return
        if resume:
            # 续跑严禁用当前代码替换丢失的旧副本。
            if not (root / "frozen/travel_agent/agent.py").is_file():
                raise SystemExit("缺少原冻结源码，不能续跑。")
        elif root.exists():
            raise SystemExit("批次已存在。确认没有在途进程后，用 resume 接续同一日期。")
        else:
            root.mkdir(mode=0o700)
        freeze(root, DATA, workers=12)

        # 第 1 次就是正式分母的第一项。后续 --limit 仍取全部，原运行器会跳过已有目录。
        first = root / jobs[0] / "result.json"
        # 首次启动也可能发生在恢复配置后的 resume。此时仍要检查第一条再放行其余任务。
        new_probe = not first.parent.exists()
        if new_probe:
            launch(root, 1, 1, lock.fileno())
            if not first.is_file():
                raise SystemExit("首条缺少结果，保留现场，先检查运行器。")
        if first.is_file():
            row = json.loads(first.read_text())
            if (row.get("provider") != "airouter" or not row.get("archived")
                    or row.get("backend") != str(root / "frozen/travel_agent")):
                raise SystemExit("首条归档或网关与本批不符，已停止。")
            if new_probe and not any(call.get("received") for call in row["calls"]):
                raise SystemExit("首条未收到模型响应。核对网关、额度和错误后再续跑，保留首条失败。")
        launch(root, len(jobs), 12, lock.fileno())
        if progress(root, jobs)[0] != len(jobs):
            raise SystemExit("结果未收齐，保留现场，不能发布完整通过率。")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=["status", "run", "resume"], default="status",
                        help="status 只读。run 新建和 resume 续跑会产生真实模型费用。")
    parser.add_argument("--date", help="北京时间开始日 YYYYMMDD，跨日续跑必须沿用原日期")
    args = parser.parse_args()
    day = args.date or datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d")
    try:
        if datetime.strptime(day, "%Y%m%d").strftime("%Y%m%d") != day:
            raise ValueError
    except ValueError:
        parser.error("日期应为 YYYYMMDD")
    if hashlib.sha256(DATA.read_bytes()).hexdigest() != V1:
        parser.error("题库与 v1 不一致，请核实版本。")
    root = batch_path(f"agent-daily-{day}")
    cases = json.loads(DATA.read_text())
    jobs = [f"{case['id']}-{n}" for n in (1, 2, 3) for case in cases]
    if args.mode == "status":
        progress(root, jobs)
    else:
        run_daily(root, jobs, resume=args.mode == "resume")


if __name__ == "__main__":
    main()
