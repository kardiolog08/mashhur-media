"""SMM Manager: кунлик цикл.

  plan     — (06:00) пакет → хавфсизлик → дизайн/видео → медиа хостинг → слотларга тақсимлаш → сизга қисқа хулоса
  publish  — (08:30 / 12:30 / 19:30) ўз слотидаги элементларни платформаларга жойлаш
"""
from __future__ import annotations

import html
import re
from pathlib import Path

import requests

from . import design, media_host, safety, team, video
from .core import ApiError, DATA, OUT, SCHEDULE, append_jsonl, dry_run, env, log, now_tk, read_json, today, write_json
from .platforms import meta, telegram, tiktok, whatsapp, youtube  # noqa: F401

DEFAULT_SLOTS = {
    "telegram.useful_post": "08:30", "instagram.story1": "08:30", "facebook.post": "08:30",
    "instagram.post": "12:30", "youtube.shorts": "12:30", "telegram.interactive": "12:30",
    "instagram.reels": "19:30", "tiktok": "19:30", "facebook.video": "19:30", "instagram.story2": "19:30",
}
HELD_MAP = {  # слот элементи → хавфсизлик элементи
    "telegram.useful_post": "telegram.useful_post", "instagram.story1": "instagram.stories",
    "instagram.story2": "instagram.stories", "facebook.post": "facebook.post", "instagram.post": "instagram.post",
    "youtube.shorts": "youtube.shorts", "telegram.interactive": "telegram.interactive",
    "instagram.reels": "instagram.reels", "tiktok": "tiktok", "facebook.video": "facebook.video_description",
}
V2_SLOTS = {  # 08:00 расм-пост, 13:00 карусел, 19:00 асосий видео; ҳар слотда IG+FB story
    "instagram.image": "08:00", "facebook.post": "08:00", "telegram.useful_post": "08:00",
    "instagram.story1": "08:00", "facebook.story1": "08:00",
    "instagram.post": "13:00", "facebook.album": "13:00", "telegram.carousel": "13:00",
    "instagram.story2": "13:00", "facebook.story2": "13:00",
    "instagram.reels": "19:00", "youtube.shorts": "19:00", "tiktok": "19:00", "facebook.video": "19:00",
    "telegram.video": "19:00", "instagram.story3": "19:00", "facebook.story3": "19:00",
    "telegram.story_handoff": "19:00",
}
HELD_MAP.update({"telegram.video": "telegram.video_caption", "facebook.album": "facebook.album_text",
                 "telegram.carousel": "telegram.carousel_text", "instagram.image": "instagram.image",
                 "telegram.story_handoff": "telegram.video_caption",
                 "instagram.story3": "instagram.stories", "facebook.story1": "instagram.stories",
                 "facebook.story2": "instagram.stories", "facebook.story3": "instagram.stories"})
PLATFORM_OF = lambda item: item.split(".")[0]  # noqa: E731


def day_dir(date: str) -> Path:
    return DATA / "days" / date


def _caption(d: dict) -> str:
    parts = [d.get("caption_uz", "")]
    if d.get("caption_ru"):
        parts.append("🇷🇺 " + d["caption_ru"])
    if d.get("hashtags"):
        parts.append(" ".join(d["hashtags"]))
    return "\n\n".join(p for p in parts if p)[:2200]


# ---------------------------------------------------------------- PLAN

def plan(date: str | None = None) -> dict:
    date = date or today()
    pkg = team.build_package(date)
    if not pkg:
        telegram.notify_owner(f"⚠️ {date}: кутубхонада контент тугади — Claude'га «write next month» деб ёзинг.")
        return {}
    pkg = safety.review(pkg)
    out = OUT / date
    media: dict[str, str] = {}

    def add(key, path: Path):
        media[key] = str(path)

    ig = pkg.get("instagram", {})
    if pkg.get("_v2"):
        return _plan_v2(date, pkg, out)
    raw = video.next_raw_clip()  # сиз ёзган хом видео бўлса — Reels учун ишлатилади
    if "reels" in ig:
        add("instagram.reels", video.make(ig["reels"], out / "ig_reels.mp4", 3.5, raw))
    if "post" in ig:
        for i, p in enumerate(design.carousel(ig["post"]["slides"], out / "ig_carousel")):
            add(f"instagram.post.{i}", p)
    for i, s in enumerate(ig.get("stories", [])[:2]):
        add(f"instagram.story{i + 1}", design.story(s, out / f"ig_story{i + 1}.jpg"))
    yt = pkg.get("youtube", {}).get("shorts")
    if yt:
        add("youtube.shorts", video.make(yt, out / "yt_shorts.mp4", 3.5))
    if pkg.get("tiktok"):
        add("tiktok", video.make(pkg["tiktok"], out / "tiktok.mp4", 2.8))
    fb = pkg.get("facebook", {})
    if fb.get("post", {}).get("image"):
        add("facebook.post", design.single(fb["post"]["image"], out / "fb_post.jpg"))
    tg = pkg.get("telegram", {})
    if tg.get("useful_post", {}).get("image"):
        add("telegram.useful_post", design.single(tg["useful_post"]["image"], out / "tg_post.jpg"))
    wa = pkg.get("whatsapp", {})
    for i, s in enumerate(wa.get("status", [])[:2]):
        add(f"whatsapp.status{i + 1}", design.story(s, out / f"wa_status{i + 1}.jpg"))

    # Facebook видео — Reels видеосидан фойдаланади (оилавий аудитория учун тавсиф бошқа)
    if "instagram.reels" in media:
        media["facebook.video"] = media["instagram.reels"]

    # оммавий URL: Instagram/Facebook API медиани URL орқали олади; видеолар ҳам кейинги слотлар учун шу ерда сақланади.
    # Ушлаб қолинган (held) элементлар ҲЕЧ ҚАЧОН юкланмайди.
    held = set(pkg.get("_held", []))

    def is_held(k):
        base = "instagram.post" if k.startswith("instagram.post.") else k
        return HELD_MAP.get(base, base) in held

    public_needed = {k: Path(v) for k, v in media.items()
                     if not k.startswith("whatsapp") and k != "facebook.video" and not is_held(k)}
    rel = {k: f"{date}/{k.replace('.', '_')}{v.suffix}" for k, v in public_needed.items()}
    urls = {}
    try:
        uploaded = media_host.upload({rel[k]: v for k, v in public_needed.items()}, f"media {date}")
        urls = {k: uploaded[rel[k]] for k in public_needed}
    except Exception as e:
        log.error("Медиа хостинг: %s — Instagram/Facebook бугун ўтказиб юборилади", e)
        telegram.notify_owner(f"⚠️ Медиа хостинг ишламади: {html.escape(str(e))[:300]}")
    if "instagram.reels" in urls:
        urls["facebook.video"] = urls["instagram.reels"]

    strat = team.strategy()
    slots = {**DEFAULT_SLOTS, **strat.get("slot_map", {})}
    pkg["_media"], pkg["_urls"], pkg["_slots"] = media, urls, slots
    write_json(day_dir(date) / "package.json", pkg)

    _handoff_whatsapp(pkg)
    _owner_digest(pkg)
    return pkg


def _handoff_whatsapp(pkg: dict):
    """WhatsApp Status визуаллари ва сотувчилар учун тайёр хабарлар → Telegram."""
    if not SCHEDULE["enabled"].get("whatsapp", False) or not telegram.owner():
        return
    st =[Path(v) for k, v in sorted(pkg["_media"].items()) if k.startswith("whatsapp.status")]
    try:
        if st and "whatsapp.status" not in pkg["_held"]:
            telegram.send_media_group(telegram.owner(), st, "📲 Бугунги WhatsApp Status (2 та). Сақлаб, Status'га жойланг.")
        msgs = pkg.get("whatsapp", {}).get("client_messages", [])
        if msgs and "whatsapp.client_messages" not in pkg["_held"]:
            body = "\n\n".join(f"<b>{html.escape(m.get('situation', ''))}</b>\n{html.escape(m.get('text', ''))}" for m in msgs)
            telegram.send_message(telegram.sales(), "💬 <b>Бугунги тайёр хабарлар (сотувчилар учун)</b>\n\n" + body)
    except Exception as e:
        log.error("WhatsApp handoff: %s", e)


def _owner_digest(pkg: dict):
    held = pkg.get("_held", [])
    lines = [f"🗓 <b>{pkg['date']}</b> — мавзу: <i>{html.escape(pkg.get('theme_uz', ''))}</i>",
             "Контент тайёр ва жадвал бўйича жойланади: 08:30 · 12:30 · 19:30."]
    if held:
        lines.append("\n⛔ <b>Хавфсизлик фильтри ушлаб қолди (жойланмайди):</b>")
        for p in held:
            r = pkg["_review"][p]
            lines.append(f"• {p}: {html.escape('; '.join(r['issues'])[:200])}")
    plan = pkg.get("youtube", {}).get("weekly_longform_plan")
    if plan:
        lines.append("\n🎬 <b>Шу ҳафта YouTube узун видео режаси:</b>")
        for v in plan:
            lines.append(f"• {html.escape(v.get('title', ''))} — {html.escape(v.get('shooting_notes', ''))}")
    telegram.notify_owner("\n".join(lines))


# ---------------------------------------------------------------- PUBLISH

def _local(pkg, key) -> Path:
    p = Path(pkg["_media"][key])
    if p.exists():
        return p
    url = pkg["_urls"].get(key)
    if not url:  # видеолар хостингга чиқмаган бўлса — артефакт йўқ
        raise FileNotFoundError(f"{key} медиаси топилмади")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(requests.get(url, timeout=300).content)
    return p


VIDEO_COPIES = ("youtube.shorts", "tiktok", "facebook.video", "telegram.video")
COPY_OF = {"facebook.post": "instagram.image", "telegram.useful_post": "instagram.image",
           "facebook.story1": "instagram.story1", "facebook.story2": "instagram.story2", "facebook.story3": "instagram.story3"}
COPIES = tuple(COPY_OF)


PDF_START = "2026-12-12"  # docs/Ovoz_matnlari_12dek-7yan.pdf даги 1-матн шу кун


def _voice_reminder(today_: str, ahead: int = 3):
    """Ҳар куни эрталаб: яқин кунлар учун овоз йўқ бўлса — эгасига эслатма (PDF рақамлари билан)."""
    from datetime import date as _d, timedelta
    from .core import ROOT
    if not telegram.owner():
        return
    lib = sorted(p.stem for p in (ROOT / "library").glob("20*.json") if p.stem >= PDF_START)
    start = _d.fromisoformat(today_) + timedelta(days=1)
    want = [(start + timedelta(days=i)).isoformat() for i in range(ahead)]
    missing = [(lib.index(d) + 1, d) for d in want if d in lib and not video.voice_for(d)]
    if not missing:
        return
    months = {"01": "январь", "12": "декабрь"}
    items = "\n".join(f"• <b>{n}-матн</b> — {int(d[8:])}-{months.get(d[5:7], d[5:7])}" for n, d in missing)
    telegram.notify_owner("🎙 <b>Овоз кутилмоқда</b>\n\nPDF'даги қуйидаги матнларни шу ботга овозли хабар қилиб юборинг:\n"
                          f"{items}\n\nОвоз келмаса, видео суратлар ва матн билан чиқаверади.")


def _plan_v2(date: str, pkg: dict, out: Path) -> dict:
    ig = pkg["instagram"]
    media: dict[str, str] = {}
    voice = video.voice_for(date)
    main = video.make(ig["reels"], out / "main_video.mp4", 3.5, voice=voice, script=ig["reels"].get("script_uz", ""))
    problems = video.qa(main)
    if problems:  # бир марта қайта тайёрлаймиз; барибир ёмон бўлса — видео ушлаб қолинади, эгасига хабар
        log.warning("Видео сифат текширувидан ўтмади: %s — қайта тайёрланмоқда", problems)
        main = video.make(ig["reels"], out / "main_video.mp4", 3.5, voice=voice, script=ig["reels"].get("script_uz", ""))
        problems = video.qa(main)
        if problems:
            pkg.setdefault("_held", []).extend(["instagram.reels", "youtube.shorts", "tiktok",
                                                 "facebook.video_description", "telegram.video_caption"])
            telegram.notify_owner("⚠️ <b>Бугунги видео сифат текширувидан ўтмади</b> ва жойланмайди:\n• "
                                  + "\n• ".join(html.escape(p) for p in problems))
    log.info("Видео сифат текшируви: %s", "ўтди ✅" if not problems else problems)
    media["instagram.reels"] = str(main)
    for k in VIDEO_COPIES:
        media[k] = str(main)
    if "post" in ig:
        for i, p in enumerate(design.carousel(ig["post"]["slides"], out / "ig_carousel")):
            media[f"instagram.post.{i}"] = str(p)
    if "image" in ig:
        img = design.single(ig["image"]["image"], out / "morning_post.jpg")
        for k in ("instagram.image", "facebook.post", "telegram.useful_post"):
            media[k] = str(img)
    for i, s in enumerate(ig.get("stories", [])[:3]):
        st = design.story(s, out / f"story{i + 1}.jpg")
        media[f"instagram.story{i + 1}"] = media[f"facebook.story{i + 1}"] = str(st)
    held = set(pkg.get("_held", []))
    public = {k: Path(v) for k, v in media.items() if k not in VIDEO_COPIES + COPIES
              and not (k.startswith("instagram.post.") and "instagram.post" in held)
              and not (k == "instagram.reels" and "instagram.reels" in held)}
    rel = {k: f"{date}/{k.replace('.', '_')}{v.suffix}" for k, v in public.items()}
    urls = {}
    try:
        up = media_host.upload({rel[k]: v for k, v in public.items()}, f"media {date}")
        urls = {k: up[rel[k]] for k in public}
    except Exception as e:
        log.error("Медиа хостинг: %s", e)
        telegram.notify_owner(f"⚠️ Медиа хостинг ишламади: {html.escape(str(e))[:300]}")
    if "instagram.reels" in urls:
        for k in VIDEO_COPIES:
            urls[k] = urls["instagram.reels"]
    for k, src in COPY_OF.items():
        if src in urls:
            urls[k] = urls[src]
    alias = {"facebook.album": "instagram.post", "telegram.carousel": "instagram.post",
             "telegram.story_handoff": "instagram.reels"}
    slots = {k: v for k, v in V2_SLOTS.items()
             if any(m == alias.get(k, k) or m.startswith(alias.get(k, k) + ".") for m in media)}
    pkg["_media"], pkg["_urls"], pkg["_slots"], pkg["_voice"] = media, urls, slots, bool(voice)
    write_json(day_dir(date) / "package.json", pkg)
    _owner_digest(pkg)
    _voice_reminder(date)
    return pkg


def _story_handoff(pkg: dict) -> str:
    """Telegram кanal story'сини бот қўя олмайди (Bot API фақат Business). Шунинг учун story форматидаги
    видео эгасига юборилади: «Поделиться → В историю канала» — 10 сония."""
    src = _local(pkg, "telegram.video")
    dst = src.with_name("tg_story.mp4")
    if not dry_run():
        video._run(["ffmpeg", "-y", "-i", str(src), "-t", "59", "-vf", "scale=720:1280", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", str(dst)])
    if env("TG_SESSION"):  # шифокор аккаунти уланган — канал story'сини ўзимиз қўямиз
        try:
            from .platforms import tguser
            return "story:" + tguser.post_story(telegram.channel(), dst if dst.exists() else src,
                                                pkg.get("theme_uz") or "")
        except Exception as e:  # сессия ёпилган бўлса — эгасига қўлда қўйиш учун юборамиз
            log.error("Канал story автоматик чиқмади: %s", e)
            telegram.notify_owner(f"⚠️ Канал story автоматик чиқмади: {html.escape(str(e))[:200]}")
    if not telegram.owner():
        raise ApiError("TELEGRAM_OWNER_CHAT_ID йўқ")
    theme = html.escape(pkg.get("theme_uz") or "")
    cap = (f"📲 <b>Бугунги story</b> — {theme}\n\nВидеони очинг → <b>Поделиться</b> → "
           f"<b>В историю канала</b> (Mashhur Kardiolog AI). 10 сония.")
    r = telegram.send_video(telegram.owner(), dst if dst.exists() else src, cap)
    return str(r.get("message_id"))


def _do(item: str, pkg: dict) -> str:
    ig, fb, tg = pkg.get("instagram", {}), pkg.get("facebook", {}), pkg.get("telegram", {})
    u = pkg["_urls"]
    if item == "instagram.reels":
        return meta.ig_reel(u["instagram.reels"], _caption(ig["reels"]))
    if item == "instagram.post":
        keys = sorted(k for k in u if k.startswith("instagram.post."))
        if not keys:
            raise FileNotFoundError("карусел расмлари хостингда йўқ")
        return meta.ig_carousel([u[k] for k in keys], _caption(ig["post"]))
    if item in ("instagram.story1", "instagram.story2", "instagram.story3"):
        return meta.ig_story(u[item])
    if item.startswith("facebook.story"):
        return meta.fb_story(u[item])
    if item == "instagram.image":
        return meta.ig_image(u["instagram.image"], _caption(ig["image"]))
    if item == "facebook.post":
        return meta.fb_photo(u["facebook.post"], fb["post"]["text"])
    if item == "facebook.video":
        return meta.fb_video(u["facebook.video"], fb.get("video_description", ""), pkg.get("theme_uz", ""))
    if item == "youtube.shorts":
        s = pkg["youtube"]["shorts"]
        return youtube.upload(_local(pkg, "youtube.shorts"), s["title"], s.get("description", ""), s.get("tags", []))
    if item == "tiktok":
        return tiktok.upload(_local(pkg, "tiktok"), pkg["tiktok"].get("caption", ""))
    if item == "facebook.album":
        keys = sorted(k for k in u if k.startswith("instagram.post."))
        if not keys:
            raise FileNotFoundError("карусел расмлари хостингда йўқ")
        return meta.fb_album([u[k] for k in keys], fb.get("album_text", ""))
    if item == "telegram.video":
        cap = tg.get("video_caption", "")
        return str(telegram.send_video(telegram.channel(), _local(pkg, "telegram.video"), cap).get("message_id"))
    if item == "telegram.story_handoff":
        return _story_handoff(pkg)
    if item == "telegram.carousel":
        keys = sorted(k for k in pkg["_media"] if k.startswith("instagram.post."))
        files = [_local(pkg, k) for k in keys][:10]
        text = tg.get("carousel_text", "")
        r = telegram.send_media_group(telegram.channel(), files, re.sub(r"<[^>]+>", "", text)[:1024])
        if len(text) > 1024:
            telegram.send_message(telegram.channel(), text)
        return "ok" if r is not None else "ok"
    if item == "telegram.useful_post":
        text = tg["useful_post"]["text"]
        try:
            r = telegram.send_photo(telegram.channel(), _local(pkg, "telegram.useful_post"), text)
        except Exception:  # HTML хато бўлса — оддий матн
            r = telegram.send_photo(telegram.channel(), _local(pkg, "telegram.useful_post"),
                                    re.sub(r"<[^>]+>", "", text), html=False)
        return str(r.get("message_id"))
    if item == "telegram.interactive":
        q = tg["interactive"]
        return str(telegram.send_quiz(telegram.channel(), q["question"], q["options"], q.get("correct"),
                                      q.get("explanation", "")).get("message_id"))
    raise ValueError(item)


def _media_missing(pkg: dict, slot: str) -> bool:
    """Шу слотдаги ёқилган элементлардан бирининг медиаси (URL ёки локал файл) йўқми?"""
    held = pkg.get("_held", [])
    for item, s in pkg.get("_slots", {}).items():
        if s != slot or HELD_MAP.get(item) in held or not _enabled(item) or PLATFORM_OF(item) == "telegram":
            continue
        keys = [k for k in pkg.get("_media", {}) if k == item or k.startswith(item + ".")]
        if not keys:
            continue
        if not all(k in pkg.get("_urls", {}) or Path(pkg["_media"][k]).exists() for k in keys):
            return True
    return False


def _enabled(item: str) -> bool:
    plat = PLATFORM_OF(item)
    if not SCHEDULE["enabled"].get(plat, False):
        return False
    need = {"instagram": "META_PAGE_TOKEN", "facebook": "META_PAGE_TOKEN", "youtube": "YT_REFRESH_TOKEN",
            "tiktok": "TIKTOK_REFRESH_TOKEN", "telegram": "TELEGRAM_CHANNEL_ID"}[plat]
    return dry_run() or bool(env(need))


def publish(slot: str | None = None, date: str | None = None) -> dict:
    date = date or today()
    pkg = read_json(day_dir(date) / "package.json", None)
    if not pkg:
        log.warning("%s учун пакет йўқ — аввал plan ишга тушади", date)
        pkg = plan(date)
    if not pkg:
        return {}
    if slot is None:  # жорий вақтга энг яқин ўтган слот
        hm = now_tk().strftime("%H:%M")
        slot = max([s for s in SCHEDULE["slots"] if s <= hm] or [SCHEDULE["slots"][0]])
    # Эрталабки медиа хостинг муваффақиятсиз бўлган бўлса — медиани қайта яратиб, қайта юклаймиз (бир марта)
    if _media_missing(pkg, slot):
        log.warning("%s слоти учун медиа йўқ — пакет қайта тайёрланади", slot)
        pkg = plan(date) or pkg
    pub_file = day_dir(date) / "published.json"
    done = read_json(pub_file, {})
    results = {}
    for item, s in pkg["_slots"].items():
        if s != slot or item in done:
            continue
        if HELD_MAP.get(item) in pkg.get("_held", []):
            results[item] = "held"
            continue
        if not _enabled(item):
            results[item] = "disabled"
            continue
        try:
            pid = _do(item, pkg)
            done[item] = {"id": pid, "at": now_tk().isoformat(), "platform": PLATFORM_OF(item)}
            append_jsonl(DATA / "published.jsonl", {"date": date, "item": item, "id": pid, "topic": pkg.get("topic_id"),
                                                     "slot": slot, "at": done[item]["at"]})
            results[item] = f"ok:{pid}"
        except Exception as e:
            log.exception("Жойлаш хатоси %s", item)
            results[item] = f"error:{str(e)[:200]}"
    write_json(pub_file, done)
    errs = {k: v for k, v in results.items() if v.startswith("error")}
    if errs:
        telegram.notify_owner("⚠️ <b>Жойлашда хато</b> (" + slot + "):\n" +
                              "\n".join(f"• {k}: {html.escape(v)[:250]}" for k, v in errs.items()))
    log.info("Слот %s натижалари: %s", slot, results)
    return results
