from __future__ import annotations

import argparse
import asyncio
from pathlib import Path


COOKIE_KEY = "MEDIA_CRAWLER_XHS_COOKIES"
COOKIE_URLS = ["https://www.xiaohongshu.com", "https://www.xiaohongshu.com/explore"]


def _upsert_env_value(path: Path, key: str, value: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    replacement = f"{key}={value}"
    updated = False
    next_lines: list[str] = []
    for line in lines:
        if line.startswith(f"{key}=") or line.startswith(f"# {key}="):
            next_lines.append(replacement)
            updated = True
        else:
            next_lines.append(line)
    if not updated:
        if next_lines and next_lines[-1].strip():
            next_lines.append("")
        next_lines.append(replacement)
    path.write_text("\n".join(next_lines) + "\n", encoding="utf-8")


async def _read_cookie_string(user_data_dir: Path) -> str:
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=True,
        )
        try:
            cookies = await context.cookies(COOKIE_URLS)
        finally:
            await context.close()
    wanted = [
        cookie
        for cookie in cookies
        if "xiaohongshu.com" in cookie.get("domain", "") and cookie.get("name") in {"web_session", "a1"}
    ]
    by_name = {cookie["name"]: cookie["value"] for cookie in wanted if cookie.get("value")}
    if "web_session" not in by_name:
        raise RuntimeError("未在 MediaCrawler 浏览器缓存中找到 web_session，请先完成一次小红书登录。")
    return "; ".join(f"{name}={value}" for name, value in by_name.items())


def main() -> None:
    parser = argparse.ArgumentParser(description="Cache Xiaohongshu cookies from MediaCrawler browser_data into .env.local.")
    parser.add_argument(
        "--media-crawler-root",
        default="/Users/bytedance/Documents/MediaCrawler",
        help="MediaCrawler repository path.",
    )
    parser.add_argument(
        "--env-local",
        default="/Users/bytedance/Documents/love_travel_project/.env.local",
        help="Local env file to update. This file must stay untracked.",
    )
    args = parser.parse_args()

    root = Path(args.media_crawler_root).expanduser()
    user_data_dir = root / "browser_data" / "xhs_user_data_dir"
    if not user_data_dir.exists():
        raise RuntimeError(f"未找到 MediaCrawler 小红书浏览器缓存目录：{user_data_dir}")
    cookie_string = asyncio.run(_read_cookie_string(user_data_dir))
    _upsert_env_value(Path(args.env_local).expanduser(), COOKIE_KEY, cookie_string)
    print(f"已写入 {COOKIE_KEY} 到 {args.env_local}。")


if __name__ == "__main__":
    main()
