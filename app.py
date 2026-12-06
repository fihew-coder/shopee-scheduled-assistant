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
from typing import Any
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DEFAULT_CONFIG = BASE / "config.json"
STATE = BASE / "run_state.json"
LOG = BASE / "assistant.log"
GRACE_SECONDS = 120
POLL_SECONDS = 0.25

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("shopee-assistant")


@dataclass(frozen=True)
class Job:
    name: str
    url: str
    run_at: datetime
    enabled: bool
    variant_keywords: tuple[str, ...]
    max_price_twd: int | None

    @property
    def key(self) -> str:
        return f"{self.name}|{self.run_at.isoformat()}"


def load_config(path: Path) -> tuple[ZoneInfo, list[Job], dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Config root must be a JSON object")
    tz = ZoneInfo(raw.get("timezone", "Asia/Taipei"))
    items = raw.get("jobs")
    if not isinstance(items, list) or not items:
        raise ValueError("Config must contain a non-empty jobs list")
    jobs: list[Job] = []
    names: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each job must be an object")
        name = str(item.get("name", "")).strip()
        if not name or name in names:
            raise ValueError(f"Job name is empty or duplicated: {name!r}")
        names.add(name)
        url = str(item.get("url", "")).strip()
        if not url.startswith(("https://shopee.tw/", "https://www.shopee.tw/")):
            raise ValueError(f"{name}: URL must be an HTTPS Shopee Taiwan URL")
        run_at = datetime.fromisoformat(str(item["run_at"]))
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=tz)
        keywords = item.get("variant_keywords", [])
        if not isinstance(keywords, list) or not all(isinstance(x, str) and x.strip() for x in keywords):
            raise ValueError(f"{name}: variant_keywords must be a list of non-empty strings")
        price = item.get("max_price_twd")
        if price is not None and (not isinstance(price, int) or isinstance(price, bool) or price <= 0):
            raise ValueError(f"{name}: max_price_twd must be a positive integer or null")
        jobs.append(Job(name, url, run_at, bool(item.get("enabled", False)), tuple(keywords), price))
    return tz, jobs, raw


def read_state(path: Path = STATE) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"completed": {}, "missed": {}}
    except FileNotFoundError:
        return {"completed": {}, "missed": {}}
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("State file unreadable; starting clean: %s", exc)
        return {"completed": {}, "missed": {}}


def write_state(data: dict[str, Any], path: Path = STATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def launch_chrome(profile: str, url: str, *, dry_run: bool = False) -> bool:
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if dry_run:
        log.info("[DRY RUN] Would open %s", url)
        return True
    if chrome:
        subprocess.Popen(
            [chrome, f"--user-data-dir={profile}", "--no-first-run",
             "--no-default-browser-check", "--new-tab", url],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True
    log.warning("Chrome executable not found; trying default browser")
    return bool(webbrowser.open_new_tab(url))


def notify(title: str, body: str) -> None:
    notify_bin = shutil.which("notify-send")
    if notify_bin:
        subprocess.Popen([notify_bin, title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log.info("%s: %s", title, body)


def due_jobs(jobs: list[Job], now: datetime, completed: dict[str, Any],
             missed: dict[str, Any], grace_seconds: int = GRACE_SECONDS):
    due, newly_missed = [], []
    for job in jobs:
        if not job.enabled or job.key in completed or job.key in missed:
            continue
        lateness = (now - job.run_at).total_seconds()
        if 0 <= lateness <= grace_seconds:
            due.append(job)
        elif lateness > grace_seconds:
            newly_missed.append(job)
    return due, newly_missed


def show_config(path: Path) -> None:
    tz, jobs, _ = load_config(path)
    print(f"Timezone: {tz}")
    for job in jobs:
        keywords = ", ".join(job.variant_keywords) if job.variant_keywords else "(any / single option)"
        print(f"- {'ON ' if job.enabled else 'OFF'} {job.name} | {job.run_at.astimezone(tz)}")
        print(f"  max_price={job.max_price_twd} TWD | variants={keywords}")
        print(f"  {job.url}")


def run_scheduler(config_path: Path, state_path: Path, once: bool = False) -> None:
    tz, jobs, raw = load_config(config_path)
    profile = str(Path(raw.get("browser", {}).get("profile_dir", BASE / "chrome-profile")).expanduser())
    Path(profile).mkdir(parents=True, exist_ok=True)
    state = read_state(state_path)
    state.setdefault("completed", {})
    state.setdefault("missed", {})
    log.info("Scheduler active. Timezone=%s; enabled jobs=%d", tz, sum(j.enabled for j in jobs))
    notify("蝦皮購物助手", "排程已啟動。請先確認蝦皮登入狀態；最終送單與付款由你本人確認。")
    while True:
        now = datetime.now(tz)
        due, missed = due_jobs(jobs, now, state["completed"], state["missed"])
        for job in missed:
            state["missed"][job.key] = {"marked_at": now.isoformat(), "reason": "outside_grace_window"}
            log.error("MISSED: %s scheduled at %s", job.name, job.run_at.isoformat())
        if missed:
            write_state(state, state_path)
            notify("排程已錯過", "以下商品超過補開時間窗：" + "、".join(j.name for j in missed))
        for job in due:
            try:
                log.info("Preparing product page: %s", job.name)
                notify("商品準備時間", f"{job.name} 到設定時間，正在開啟商品頁。請自行確認規格、價格及賣家。")
                launch_chrome(profile, job.url)
                state["completed"][job.key] = {"opened_at": now.isoformat(), "url": job.url}
                write_state(state, state_path)
            except Exception:
                log.exception("Failed to open product page: %s", job.name)
        if once:
            return
        time.sleep(POLL_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(description="Shopee timed product-page preparation (human-confirmed checkout)")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--check", action="store_true", help="validate and show jobs")
    parser.add_argument("--test", action="store_true", help="dry-run all enabled jobs without opening pages")
    parser.add_argument("--once", action="store_true", help="process due jobs once, then exit")
    args = parser.parse_args()
    if args.check or args.test:
        tz, jobs, raw = load_config(args.config)
        show_config(args.config)
        if args.test:
            profile = Path(raw.get("browser", {}).get("profile_dir", BASE / "chrome-profile")).expanduser()
            profile.mkdir(parents=True, exist_ok=True)
            for job in jobs:
                if job.enabled:
                    launch_chrome(str(profile), job.url, dry_run=True)
            print(f"DRY RUN OK: {sum(j.enabled for j in jobs)} enabled jobs; no browser navigation or purchase actions.")
        return
    run_scheduler(args.config, args.state, once=args.once)


if __name__ == "__main__":
    main()