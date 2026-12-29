"""评测批次独立存放。固定 Python 代码与问题集，后续修改不影响在途评测。"""
import os
from pathlib import Path
import re
import shutil

REPO = Path(__file__).resolve().parents[2]


def batch_path(name: str | None = None) -> Path:
    """只允许仓库 .tmp 下的单级批次，不允许拼接任意文件系统路径。"""
    if name is None:
        name = os.getenv('TRAVEL_EVAL_BATCH', 'agent-baseline')
    if not re.fullmatch(r'agent-[a-z0-9-]+', name):
        raise ValueError("评测目录名不合法")
    return REPO / '.tmp' / name


def freeze(out: Path, data: Path, *, workers: int | None = None) -> None:
    """每批只建立一次后端副本。发现半成品即报错，不覆盖既有源码和归档。"""
    from scripts.baseline.provenance import write_manifest, verify_manifest
    out.mkdir(parents=True, exist_ok=True)
    root = out / 'frozen'
    if not root.exists():
        temp = out / 'preparing'
        temp.mkdir()
        shutil.copytree(REPO/'travel_agent', temp/'travel_agent',
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc','dist','build','coverage',
                                                     'node_modules','generated','.env*','*.log','*.json'))
        shutil.copyfile(data, temp/'cases.json')
        write_manifest(REPO, temp, workers)
        temp.rename(root)
    if not (root/'travel_agent/agent.py').is_file() or data.read_bytes() != (root/'cases.json').read_bytes():
        raise ValueError('本批源码不完整或问题集已变化，请用新批次。')
    verify_manifest(root)
