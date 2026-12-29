from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv


def load_runtime_env(root: str | Path | None = None) -> bool:
    base_path = Path(root) if root is not None else Path.cwd()
    env_path = base_path / ".env"
    local_env_path = base_path / ".env.local"
    loaded = False
    if env_path.exists():
        loaded = load_dotenv(env_path, override=False) or loaded
    if local_env_path.exists():
        loaded = load_dotenv(local_env_path, override=False) or loaded
    return loaded
