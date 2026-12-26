"""Marketing Analyst: кунлик метрикалар, ҳафталик/ойлик ҳисобот ва стратегияни автоматик янгилаш."""
from __future__ import annotations

import csv
import html
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import llm, team
from .core import BRAND, DATA, SCHEDULE, env, log, now_tk, read_json, today, write_json
from .platforms import meta, telegram, tiktok, youtube

LEADS = DATA / "leads.csv"   # date,source,status  (исм/телефон САҚЛАНМАЙДИ)


def _safe(name, fn):
    try:
        return fn()
    except Exception as e:
        log.warning("%s метрикалари олинмади: %s", name, e)
        return None


def collect(date: str | None = None) -> dict:
    date = date or today()
    end = int(now_tk().timestamp())
    start = end - 86400
    m: dict = {"date": date, "collected_at": now_tk().isoformat()}
    if env("META_PAGE_TOKEN"):
        m["instagram"] = {
            "account": _safe("IG", lambda: meta.ig_account_insights(start, end)),
            "posts": _safe("IG posts", lambda: [{"id": x["id"], "type": x.get("media_product_type"),
                                                 "ts": x.get("timestamp"), **meta.ig_media_insights(x["id"])}
                                                for x in meta.ig_recent_media(15)]),
        }
        m["facebook"] = {
            "page": _safe("FB", meta.fb_page_stats),
            "posts": _safe("FB posts", lambda: [{"id": p["id"], "ts": p.get("created_time"), **meta.fb_post_stats(p["id"])}
                                                for p in meta.fb_recent_posts(10)]),
        }
    if env("YT_REFRESH_TOKEN"):
        m["youtube"] = {
            "channel": _safe("YT", youtube.channel_stats),
            "videos": _safe("YT videos", lambda: [{"id": v["id"], "title": v["snippet"]["title"],
                                                   "ts": v["snippet"]["publishedAt"], **v.get("statistics", {})}
                                                  for v in youtube.recent_videos(15)]),
        }
    if env("TIKTOK_REFRESH_TOKEN"):
        m["tiktok"] = {"user": _safe("TT", tiktok.user_stats), "videos": _safe("TT videos", tiktok.recent_videos)}
    if env("TELEGRAM_CHANNEL_ID"):
        m["telegram"] = {"members": _safe("TG", telegram.member_count)}
    m["leads"] = leads_summary(1)
    write_json(DATA / "metrics" / f"{date}.json", m)
    prune_youtube_data()
    return m


def prune_youtube_data(days: int = 30):
    """YouTube API Services сиёсати: API орқали олинган маълумот 30 кундан кейин ўчирилади."""
    from datetime import timedelta
    cutoff = (now_tk() - timedelta(days=days)).strftime("%Y-%m-%d")
    for f in sorted((DATA / "metrics").glob("*.json")):
        if f.stem < cutoff:
            d = read_json(f, {})
            if "youtube" in d:
                d.pop("youtube")
                write_json(f, d)


def add_lead(source: str, status: str = "new"):
    new = not LEADS.exists()
    LEADS.parent.mkdir(parents=True, exist_ok=True)
    with open(LEADS, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "source", "status"])
        w.writerow([today(), source, status])


def leads_summary(days: int) -> dict:
    if not LEADS.exists():
        return {"total": 0}
    since = (now_tk() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = [r for r in csv.DictReader(open(LEADS, encoding="utf-8")) if r["date"] > since]
    by_status = Counter(r["status"] for r in rows)
    return {"total": sum(1 for r in rows if r["status"] == "new"),
            "converted": {k: v for k, v in by_status.items() if k != "new"},
            "by_source": dict(Counter(r["source"] for r in rows if r["status"] == "new"))}


def _period(days: int) -> dict:
    files = sorted((DATA / "metrics").glob("*.json"))[-days:]
    metrics = [read_json(f, {}) for f in files]
    pubs = []
    pf = DATA / "published.jsonl"
    if pf.exists():
        since = (now_tk() - timedelta(days=days)).strftime("%Y-%m-%d")
        pubs = [json.loads(line) for line in pf.read_text(encoding="utf-8").splitlines() if line and json.loads(line)["date"] > since]
    return {"metrics_first": metrics[0] if metrics else {}, "metrics_last": metrics[-1] if metrics else {},
            "published": pubs, "leads": leads_summary(days), "strategy": team.strategy()}


def _offline_report(data: dict, days: int) -> str:
    pubs = data["published"]
    per = Counter(p["item"].split(".")[0] for p in pubs)
    topics = Counter(p.get("topic") for p in pubs)
    L = data["leads"]
    return (f"📊 <b>{days} кунлик ҳисобот</b>\n"
            f"Жойланди: {len(pubs)} та ({', '.join(f'{k}: {v}' for k, v in per.items()) or '—'})\n"
            f"Мавзулар: {', '.join(f'{k}: {v}' for k, v in topics.items()) or '—'}\n"
            f"Мурожаатлар: {L.get('total', 0)} · Конверсия: {L.get('converted', {})}\n"
            "<i>LLM калити қўшилгач, чуқур таҳлил ва стратегия автоматик янгиланади.</i>")


def report(days: int = 7) -> str:
    data = _period(days)
    if not llm.available():
        text = _offline_report(data, days)
        telegram.notify_owner(text)
        return text
    res = llm.chat_json(
        team._sys("analyst"),
        f"Давр: охирги {days} кун. Маълумотлар (давр бошидаги ва охиридаги метрикалар, жойланган контент — мавзу ва слот билан, "
        f"мурожаатлар):\n{json.dumps(data, ensure_ascii=False)[:60000]}\n\n"
        f"Мавжуд слотлар: {SCHEDULE['slots']}. Мавзу id'лари: {[t['id'] for t in BRAND['topics']]}.\n"
        "Қайтар: {\"report_uz\": \"Telegram HTML, ≤1500 белги: асосий рақамлар (кўришлар, reach, engagement, сақлаш, улашиш, "
        "обуначилар ўсиши, профилга ташриф, мурожаат→консультация конверсияси), энг яхши/ёмон 3 контент ва НЕГА, "
        "кейинги ҳафта учун 3 та аниқ қарор\", "
        "\"topic_weights\": {id: 0.3–2.0}, \"slot_map\": {\"instagram.reels\": \"HH:MM\", ...}, \"focus\": \"...\", \"notes\": [\"...\"]}",
        max_tokens=4000, temperature=0.3,
    )
    strat = team.strategy()
    valid_t = {t["id"] for t in BRAND["topics"]}
    for k, v in (res.get("topic_weights") or {}).items():
        if k in valid_t:
            strat["topic_weights"][k] = max(0.3, min(2.0, float(v)))
    sm = {k: v for k, v in (res.get("slot_map") or {}).items() if v in SCHEDULE["slots"]}
    if sm:
        strat["slot_map"] = {**strat.get("slot_map", {}), **sm}
    strat["focus"] = res.get("focus", strat.get("focus"))
    strat["notes"] = (res.get("notes") or [])[:10]
    strat["updated"] = today()
    write_json(team.STRATEGY_FILE, strat)
    text = res.get("report_uz", "")
    write_json(DATA / "reports" / f"{today()}_{days}d.json", {"report": text, "strategy": strat})
    telegram.notify_owner(text)
    return text
