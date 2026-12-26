"""Eng ko'p ko'rilgan videolarni (@mashhurkardiolog) qayta montaj qilib, .ai tarmoqlariga kuniga bittadan joylash.

Navbat: data/repost/<NN-nomi>/ — video.mp4 + post.json {title, caption, caption_tg, tags}.
Har ishga tushishda birinchi tugallanmagan papka olinadi; natija done.json ga yoziladi (qayta joylanmaydi).
Video ommaviy repo ichida turgani uchun GitHub Pages URL'i to'g'ridan-to'g'ri ishlatiladi.
"""
from __future__ import annotations

import json

from .core import DATA, log
from .media_host import public_url, wait_live

PLATFORMS = ("instagram", "facebook", "youtube", "tiktok", "telegram")


def _next():
    root = DATA / "repost"
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []:
        done = json.loads((d / "done.json").read_text()) if (d / "done.json").exists() else {}
        if not all(done.get(k) for k in PLATFORMS) and not done.get("skip_until_next"):
            return d, done
    return None, None


def run(name: str | None = None) -> dict:
    if name:
        d = DATA / "repost" / name
        done = json.loads((d / "done.json").read_text()) if (d / "done.json").exists() else {}
    else:
        d, done = _next()
        if not d:
            log.info("Repost navbati bo'sh")
            return {}
        if done:  # oldin boshlangan, xatolar bilan — bugun shuni tugatamiz, ertaga keyingisi
            done["skip_until_next"] = True
    spec = json.loads((d / "post.json").read_text(encoding="utf-8"))
    vid = d / "video.mp4"
    url = public_url(f"data/repost/{d.name}/video.mp4")
    cap, title, tags = spec["caption"], spec["title"], spec.get("tags", [])
    from .platforms import meta, telegram, tiktok, youtube

    def step(key, fn):
        if done.get(key):
            return
        try:
            done[key] = str(fn())
            log.info("✅ %s: %s", key, done[key])
        except Exception as e:  # noqa: BLE001
            log.error("❌ %s: %s", key, e)
            done[key + "_error"] = str(e)[:300]
        (d / "done.json").write_text(json.dumps(done, ensure_ascii=False, indent=1))

    if not done.get("instagram") or not done.get("facebook"):
        wait_live([url])
    step("instagram", lambda: meta.ig_reel(url, cap[:2200]))
    step("facebook", lambda: meta.fb_video(url, cap, title))
    step("youtube", lambda: youtube.upload(vid, title[:100], cap, tags, shorts=True))
    step("tiktok", lambda: tiktok.upload(vid, cap[:2200]))
    step("telegram", lambda: telegram.send_video(telegram.channel(), vid, spec.get("caption_tg", cap)[:1000])["message_id"])
    try:
        telegram.notify_owner("🎬 Qayta montaj «%s»:\n%s" % (title, "\n".join(f"{k}: {v}" for k, v in done.items())))
    except Exception as e:  # noqa: BLE001
        log.warning("owner notify: %s", e)
    return done
