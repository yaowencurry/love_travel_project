"""在临时目录模拟评测，不加载模型、不读凭据、不接触真实批次。"""
import fcntl
import json
import sys

import pytest

from scripts.baseline import daily, workspace


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """只复制一个占位源码文件。保留真实题号和序号，用来检测分母与重复启动。"""
    app = tmp_path / "travel_agent"
    app.mkdir()
    (app / "agent.py").write_text("# 模拟冻结文件")
    monkeypatch.setattr(workspace, "REPO", tmp_path)
    calls = []

    def simulate(root, limit, workers, lock_fd):
        # 模拟原运行器的真实目录行为，跳过已有任务，包括残缺目录。
        calls.append((limit, workers))
        cases = json.loads(daily.DATA.read_text())
        jobs = [f"{c['id']}-{i}" for i in (1, 2, 3) for c in cases]
        for key in jobs[:limit]:
            folder = root / key
            if folder.exists():
                continue
            folder.mkdir()
            row = dict(provider="airouter", archived=True, backend=str(root/"frozen/travel_agent"),
                       calls=[dict(received=True)])
            (folder / "result.json").write_text(json.dumps(row))

    monkeypatch.setattr(daily, "launch", simulate)
    return tmp_path / ".tmp/agent-daily-20261226", calls


def test_daily_status_and_repeat(sandbox, monkeypatch):
    """默认只读。首条和全量使用同一目录，完成后再调用不产生新的请求。"""
    root, calls = sandbox
    monkeypatch.setattr(sys, "argv", ["daily", "--date", "20261226"])
    daily.main()
    assert not root.exists() and not calls
    monkeypatch.setattr(sys, "argv", ["daily", "run", "--date", "20261226"])
    daily.main()
    daily.main()
    assert calls == [(1, 1), (300, 12)]
    assert len(list(root.glob("???-?/result.json"))) == 300


@pytest.mark.parametrize("prepared", [False, True])
def test_daily_first_failure_stops_then_resume_keeps_original(sandbox, monkeypatch, prepared):
    """首条无响应时不自动扩大调用量。明确续跑后保留失败文件。"""
    root, calls = sandbox
    simulate = daily.launch
    first = root / "P01-1/result.json"

    def unavailable(*args):
        simulate(*args)
        row = json.loads(first.read_text())
        row["calls"] = [{"error": "TimeoutError"}]
        first.write_text(json.dumps(row))

    monkeypatch.setattr(daily, "launch", unavailable)
    jobs = ["P01-1", "P02-1"]
    if prepared:
        # 已冻结但首次配置检查就中断，恢复后第一条仍须先单独验证。
        workspace.freeze(root, daily.DATA)
    with pytest.raises(SystemExit, match="首条未收到"):
        daily.run_daily(root, jobs, prepared)
    original = first.read_bytes()
    with pytest.raises(SystemExit, match="批次已存在"):
        daily.run_daily(root, jobs, False)
    assert calls == [(1, 1)]
    monkeypatch.setattr(daily, "launch", simulate)
    daily.run_daily(root, jobs, True)
    assert calls == [(1, 1), (2, 12)] and first.read_bytes() == original


def test_daily_lock_and_partial_folders(sandbox):
    """并发写入者不得发起请求。目录残缺时不能伪造完成或覆盖已产生的证据。"""
    root, calls = sandbox
    root.parent.mkdir()
    jobs = ["P01-1", "P02-1"]
    with (root.parent / f".{root.name}.lock").open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match="已有评测进程"):
            daily.run_daily(root, jobs, False)
    assert not calls
    workspace.freeze(root, daily.DATA)
    (root / jobs[1]).mkdir()
    with pytest.raises(SystemExit, match="结果未收齐"):
        daily.run_daily(root, jobs, True)
    assert not (root / jobs[1] / "result.json").exists()
