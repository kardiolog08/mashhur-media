"""Умумий ёрдамчилар: конфиг, йўллар, ҳолат (state), лог, HTTP."""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
OUT = ROOT / "out"          # ҳар кунлик медиа (git'га тушмайди)
TZ = timezone(timedelta(hours=5))  # Asia/Tashkent

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("agency")


def load_yaml(name: str) -> dict:
    with open(CONFIG / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


BRAND = load_yaml("brand.yaml")
SAFETY = load_yaml("safety.yaml")
SCHEDULE = load_yaml("schedule.yaml")


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def dry_run() -> bool:
    """DRY_RUN=1 — ҳеч нарса жойланмайди, фақат тайёрланади (синов режими)."""
    return env("DRY_RUN", "0") == "1"


def today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def now_tk() -> datetime:
    return datetime.now(TZ)


def read_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def append_jsonl(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


STATE_FILE = DATA / "state.json"


def state() -> dict:
    return read_json(STATE_FILE, {"replied": [], "published": [], "tokens": {}})


def save_state(s: dict) -> None:
    s["replied"] = s.get("replied", [])[-5000:]
    s["published"] = s.get("published", [])[-2000:]
    write_json(STATE_FILE, s)


class ApiError(RuntimeError):
    pass


def http(method: str, url: str, retries: int = 3, **kw) -> dict:
    """Расмий API'ларга сўров: қайта уриниш, rate-limit'ни ҳурмат қилиш (чекловларни айланиб ўтмайди)."""
    kw.setdefault("timeout", 120)
    last = None
    for attempt in range(retries):
        r = requests.request(method, url, **kw)
        if r.status_code == 429 or r.status_code >= 500:
            wait = int(r.headers.get("Retry-After", 10 * (attempt + 1)))
            log.warning("HTTP %s %s → %s, %ss кутамиз", method, url.split("?")[0], r.status_code, wait)
            time.sleep(min(wait, 120))
            last = r
            continue
        if r.status_code >= 400:
            raise ApiError(f"{method} {url.split('?')[0]} → {r.status_code}: {r.text[:500]}")
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            return {"raw": r.text}
    raise ApiError(f"{method} {url.split('?')[0]} → {last.status_code if last else '?'}: {last.text[:300] if last else ''}")
