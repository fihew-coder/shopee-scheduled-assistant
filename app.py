#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
LOG = BASE / "assistant.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("shopee-assistant")


@dataclass
class Job:
    name: str
    url: str
    run_at: datetime
    enabled: bool
    variant_keywords: list[str]
    max_price_twd: int | None


def load_config(path: Path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    tz = ZoneInfo(raw.get("timezone", "Asia/Taipei"))
    jobs = []
    for item in raw.get("jobs", []):
        at = datetime.fromisoformat(item["run_at"])
        if at.tzinfo is None:
            at = at.replace(tzinfo=tz)
        url = item["url"].strip()
        if not url.startswith(("https://shopee.tw/", "https://www.shopee.tw/")):
            raise ValueError(f"{item.get('name')}: URL must be an HTTPS Shopee Taiwan URL")
        jobs.append(Job(
            name=item["name"], url=url, run_at=at, enabled=bool(item.get("enabled", False)),
            variant_keywords=item.get("variant_keywords", []),
            max_price_twd=item.get("max_price_twd")
        ))
    return tz, jobs, raw


def launch_chrome(profile: str, url: str):
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if chrome:
        subprocess.Popen([
            chrome, f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--new-window", url
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        log.warning("Chrome executable not found; opening URL through default browser")
        webbrowser.open_new(url)


def notify(title: str, body: str):
    notify_bin = shutil.which("notify-send")
    if notify_bin:
        subprocess.Popen([notify_bin, title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log.info("%s: %s", title, body)


def due_loop(config_path: Path):
    tz, jobs, raw = load_config(config_path)
    profile = raw.get("browser", {}).get("profile_dir", str(BASE / "chrome-profile"))
    Path(profile).mkdir(parents=True, exist_ok=True)
    fired = set()
    log.info("Scheduler active. Timezone=%s; enabled jobs=%d", tz, sum(j.enabled for j in jobs))
    notify("蝦皮購物助手", "排程已啟動。請先在瀏覽器登入蝦皮，付款及送出訂單仍由你本人確認。")
    while True:
        now = datetime.now(tz)
        for job in jobs:
            if not job.enabled:
                continue
            key = f"{job.name}|{job.run_at.isoformat()}"
            seconds = (job.run_at.astimezone(tz) - now).total_seconds()
            if key not in fired and 0 <= seconds <= 1.5:
                fired.add(key)
                log.info("Scheduled product preparation: %s", job.name)
                notify("商品準備時間", f"{job.name} 已到設定時間，正在開啟商品頁。請檢查規格、價格及賣家。")
                launch_chrome(profile, job.url)
        time.sleep(0.25)


def show_config(path: Path):
    tz, jobs, _ = load_config(path)
    print(f"Timezone: {tz}")
    for j in jobs:
        print(f"- {'ON ' if j.enabled else 'OFF'} {j.name} | {j.run_at.astimezone(tz)} | {j.url}")


def main():
    parser = argparse.ArgumentParser(description="Shopee timed product-page preparation")
    parser.add_argument("--config", type=Path, default=BASE / "config.json")
    parser.add_argument("--check", action="store_true", help="validate and show jobs without running")
    args = parser.parse_args()
    if args.check:
        show_config(args.config)
        return
    due_loop(args.config)


if __name__ == "__main__":
    main()