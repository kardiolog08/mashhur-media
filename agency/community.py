"""Community Manager + Sales Manager: изоҳ ва хабарларга жавоб, лидларни сотувчиларга узатиш.
Ҳар соатда ишлайди (GitHub Actions). Шошилинч тиббий белгилар бўлса — 103 ва сизга дарҳол хабар."""
from __future__ import annotations

import html

from . import analytics, team
from .core import env, log, save_state, state
from .platforms import meta, telegram, youtube

MAX_REPLIES_PER_RUN = 40   # платформа чекловларини ҳурмат қилиш


def _handle(s, platform, cid, text, author, reply_fn, context=""):
    if cid in s["replied"] or not text or not text.strip():
        return 0
    s["replied"].append(cid)
    try:
        r = team.community_reply(platform, text, context)
    except Exception as e:
        log.error("community LLM: %s", e)
        return 0
    if r.get("urgent"):
        telegram.notify_owner(f"🚨 <b>Шошилинч белги</b> ({platform}, {html.escape(str(author))}):\n{html.escape(text[:500])}")
    if r.get("lead"):
        analytics.add_lead(platform)
        if telegram.sales():
            telegram.send_message(telegram.sales(),
                                  f"🔥 <b>Янги лид</b> — {platform}\nКим: {html.escape(str(author))}\n«{html.escape(text[:400])}»\n"
                                  f"Ниятi: {r.get('intent')}")
    if r.get("reply") and r.get("intent") != "spam":
        try:
            reply_fn(cid, r["reply"])
            return 1
        except Exception as e:
            log.error("%s reply: %s", platform, e)
    return 0


def run():
    s = state()
    n = 0
    if env("META_PAGE_TOKEN") and env("IG_USER_ID"):
        for m in meta.ig_recent_media(8):
            for c in meta.ig_comments(m["id"]):
                if n >= MAX_REPLIES_PER_RUN:
                    break
                if c.get("username") and c["username"].lower() == env("IG_USERNAME", "").lower():
                    continue
                n += _handle(s, "instagram", c["id"], c.get("text"), c.get("username"), meta.ig_reply,
                             (m.get("caption") or "")[:300])
    if env("META_PAGE_TOKEN") and env("FB_PAGE_ID"):
        for p in meta.fb_recent_posts(6):
            for c in meta.fb_comments(p["id"]):
                if n >= MAX_REPLIES_PER_RUN:
                    break
                if c.get("from", {}).get("id") == env("FB_PAGE_ID"):
                    continue
                n += _handle(s, "facebook", c["id"], c.get("message"), c.get("from", {}).get("name"), meta.fb_reply,
                             (p.get("message") or "")[:300])
    if env("META_PAGE_TOKEN") and env("FB_PAGE_ID"):
        n += _meta_dms(s, MAX_REPLIES_PER_RUN - n)
    if env("YT_REFRESH_TOKEN"):
        for v in youtube.recent_videos(6):
            for t in youtube.comment_threads(v["id"]):
                if n >= MAX_REPLIES_PER_RUN:
                    break
                top = t["snippet"]["topLevelComment"]
                if t["snippet"].get("totalReplyCount", 0) > 0:
                    continue
                n += _handle(s, "youtube", top["id"], top["snippet"].get("textOriginal"),
                             top["snippet"].get("authorDisplayName"), youtube.reply, v["snippet"]["title"])
    if env("TELEGRAM_BOT_TOKEN"):
        _telegram_inbox(s)
    save_state(s)
    log.info("Community: %d жавоб", n)


def _meta_dms(s, budget: int) -> int:
    """Facebook Messenger ва Instagram Direct: охирги хабар мижоздан бўлса — жавоб."""
    from datetime import datetime, timedelta, timezone
    n = 0
    own = {str(env("FB_PAGE_ID")), str(env("IG_USER_ID"))}
    own_names = {env("IG_USERNAME", "").lower()}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=23)
    for plat in ("messenger", "instagram"):
        try:
            convs = meta.conversations(plat)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            log.warning("DM %s: %s", plat, msg[:300])
            key = f"dm_perm_{plat}"
            if ("permission" in msg.lower() or "(#10)" in msg or "(#200)" in msg or "(#3)" in msg) and not s.get(key):
                s[key] = True
                telegram.notify_owner(f"ℹ️ {plat} Direct'га жавоб бериш учун Meta токенига рухсат керак. Агентга айтинг.")
            continue
        for cv in convs:
            if n >= budget:
                return n
            msgs = (cv.get("messages") or {}).get("data") or []
            if not msgs:
                continue
            last = msgs[0]
            frm = last.get("from") or {}
            if str(frm.get("id")) in own or (frm.get("username") or "").lower() in own_names:
                continue  # охирги хабар бизники — жавоб берилган
            try:
                ts = datetime.strptime(last["created_time"], "%Y-%m-%dT%H:%M:%S%z")
            except Exception:  # noqa: BLE001
                ts = cutoff
            if ts < cutoff:
                continue  # Meta 24 соат қоидаси
            # кетма-кет бир нечта хабар бўлса — бирга ўқиймиз (энг янгиси охирида)
            texts = []
            for m in msgs:
                if str((m.get("from") or {}).get("id")) in own:
                    break
                if m.get("message"):
                    texts.append(m["message"])
            text = "\n".join(reversed(texts))
            n += _handle(s, plat, f"dm:{last['id']}", text, frm.get("name") or frm.get("username"),
                         lambda _cid, t, rid=frm.get("id"): meta.send_dm(rid, t))
    return n


def _next_voice_date(caption: str) -> str | None:
    """Изоҳда сана (2026-12-15) ёки кун рақами (15) бўлса — ўша кун; бўлмаса эртадан бошлаб овози йўқ биринчи кун."""
    import re
    from datetime import timedelta
    from .core import ROOT, now_tk
    from . import video
    lib = sorted(p.stem for p in (ROOT / "library").glob("20*.json"))
    m = re.search(r"20\d\d-\d\d-\d\d", caption or "")
    if m and m.group(0) in lib:
        return m.group(0)
    m = re.fullmatch(r"\s*(\d{1,2})\s*", caption or "")
    tomorrow = (now_tk() + timedelta(days=1)).strftime("%Y-%m-%d")
    if m:
        hit = [d for d in lib if d >= tomorrow and int(d[8:]) == int(m.group(1))]
        if hit:
            return hit[0]
    return next((d for d in lib if d >= tomorrow and not video.voice_for(d)), None)


def _voice_in(msg):
    import json as _json
    from . import video
    from .core import ROOT
    f = msg.get("voice") or msg.get("audio") or msg.get("document")
    date = _next_voice_date(msg.get("caption", ""))
    if not date:
        telegram.send_message(telegram.owner(), "⚠️ Овоз учун бўш кун қолмади — янги ой контенти керак.")
        return
    ext = ".ogg" if msg.get("voice") else (".m4a" if "mp4" in (f.get("mime_type") or "") else ".mp3")
    dest = video.VOICE_INBOX / f"{date}{ext}"
    for old in video.VOICE_INBOX.glob(f"{date}*"):
        old.unlink()
    telegram.download_file(f["file_id"], dest)
    try:
        theme = _json.loads((ROOT / "library" / f"{date}.json").read_text(encoding="utf-8")).get("theme_uz", "")
    except Exception:
        theme = ""
    telegram.send_message(telegram.owner(), f"✅ Овоз қабул қилинди: <b>{date}</b> — {html.escape(theme)}\n"
                                             f"Хато бўлса /qayta деб ёзинг ва қайта юборинг.")


def _voice_undo():
    from . import video
    files = sorted(video.VOICE_INBOX.glob("20*"), key=lambda p: p.stat().st_mtime) if video.VOICE_INBOX.exists() else []
    if not files:
        telegram.send_message(telegram.owner(), "Ўчириладиган овоз йўқ.")
        return
    files[-1].unlink()
    telegram.send_message(telegram.owner(), f"🗑 {files[-1].stem} овози ўчирилди. Қайта юборинг.")


def _key_in(msg) -> bool:
    """Эгаси ботга Google AI (Gemini) калитини юборса — GitHub Secret'га сақлаймиз ва хабарни ўчирамиз."""
    import re
    m = re.search(r"AIza[0-9A-Za-z_\-]{30,45}|AQ\.[0-9A-Za-z_\-]{30,80}", msg.get("text", "") or "")
    if not m:
        return False
    key = m.group(0)
    print(f"::add-mask::{key}")
    try:
        telegram._call("deleteMessage", {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"]})
    except Exception:  # noqa: BLE001
        pass
    try:
        from .platforms.tiktok import _save_secret
        _save_secret("GEMINI_API_KEY", key)
        telegram.send_message(telegram.owner(), "🔐 Калит қабул қилинди ва яширин жойга сақланди. Хабарингиз ўчирилди. "
                                                "Энди изоҳ ва хабарларга жавоблар «одамдек» бўлади 🤍")
    except Exception as e:  # noqa: BLE001
        log.error("GEMINI_API_KEY: %s", str(e)[:200])
        telegram.send_message(telegram.owner(), "⚠️ Калитни сақлаб бўлмади, агент текширади.")
    return True


def _meta_token_in(msg) -> bool:
    """Эгаси ботга Meta (Graph API Explorer) User токенини юборса: саҳифа токенини олиб, муддатсиз эканини текширамиз
    ва META_PAGE_TOKEN'га сақлаймиз. Хабар ўчирилади."""
    import re
    import requests
    m = re.search(r"EAA[0-9A-Za-z]{60,400}", msg.get("text", "") or "")
    if not m:
        return False
    utok = m.group(0)
    print(f"::add-mask::{utok}")
    try:
        telegram._call("deleteMessage", {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"]})
    except Exception:  # noqa: BLE001
        pass
    G = f"https://graph.facebook.com/{env('META_GRAPH_VERSION', 'v23.0')}"
    say = lambda t: telegram.send_message(telegram.owner(), t)  # noqa: E731
    try:
        pages = requests.get(f"{G}/me/accounts", params={"access_token": utok, "fields": "id,name,access_token"},
                             timeout=30).json()
        page = next((p for p in pages.get("data", []) if str(p["id"]) == str(env("FB_PAGE_ID"))), None)
        if not page:
            say("⚠️ Бу токенда «Mashhurkardiolog.ai» саҳифаси топилмади. Токен яратишда саҳифани белгиланг.")
            return True
        ptok = page["access_token"]
        print(f"::add-mask::{ptok}")
        dbg = requests.get(f"{G}/debug_token", params={"input_token": ptok, "access_token": ptok}, timeout=30).json()
        d = dbg.get("data", {})
        scopes = set(d.get("scopes", []))
        need = {"pages_messaging", "instagram_manage_messages", "instagram_content_publish", "pages_manage_posts"}
        miss = sorted(need - scopes)
        if not d.get("is_valid", False):
            say("⚠️ Токен яроқсиз. Қайта яратиб юборинг.")
            return True
        if d.get("expires_at"):
            say("⚠️ Токен 1 соатлик экан. Access Token Debugger'да «Extend Access Token» тугмасини босиб, "
                "янги (узайтирилган) токенни юборинг.")
            return True
        if miss:
            say("⚠️ Токенда рухсатлар етишмаяпти: " + ", ".join(miss) + ". Уларни ҳам белгилаб, қайта яратинг.")
            return True
        from .platforms.tiktok import _save_secret
        _save_secret("META_PAGE_TOKEN", ptok)
        say("🔐 Meta токени янгиланди (муддатсиз саҳифа токени), хабарингиз ўчирилди. "
            "Энди Instagram Direct ва Messenger'га ҳам жавоб берамиз 🤍")
    except Exception as e:  # noqa: BLE001
        log.error("META token: %s", str(e)[:200])
        say("⚠️ Токенни сақлаб бўлмади, агент текширади.")
    return True


def _tg_discussion(s) -> str:
    """Канал изоҳлари гуруҳи (бўлса). Бир марта аниқлаб, state'да сақлаймиз."""
    if "tg_discussion" not in s or not s["tg_discussion"]:
        try:
            s["tg_discussion"] = str(telegram._call("getChat", {"chat_id": env("TELEGRAM_CHANNEL_ID")}).get("linked_chat_id") or "")
        except Exception:  # noqa: BLE001
            s["tg_discussion"] = ""
    return s["tg_discussion"]


def _telegram_inbox(s):
    """Ботга келган шахсий хабарлар + сотувчилар буйруғи: /lead <manba> <consult|challenge|inpatient>"""
    off = s.get("tg_offset")
    for u in telegram.get_updates(off):
        s["tg_offset"] = u["update_id"] + 1
        msg = u.get("message")
        if msg and not telegram.owner() and msg.get("chat", {}).get("type") == "private" and \
                (msg.get("from", {}).get("username") or "").lower() == env("TELEGRAM_OWNER_USERNAME", "").lower().lstrip("@") != "":
            s["tg_owner"] = str(msg["chat"]["id"])
            from .core import save_state
            save_state(s)
            telegram.send_message(s["tg_owner"], "✅ Сиз агентлик эгаси сифатида танилдингиз. Ҳисобот ва огоҳлантиришлар шу ерга келади.")
            continue
        if msg and str(msg.get("chat", {}).get("id")) == str(telegram.owner()) and (
                msg.get("voice") or msg.get("audio") or (msg.get("document") or {}).get("mime_type", "").startswith("audio")):
            _voice_in(msg)
            continue
        if msg and str(msg.get("chat", {}).get("id")) == str(telegram.owner()) and (_key_in(msg) or _meta_token_in(msg)):
            continue
        if msg and msg.get("text", "").strip() in ("/qayta", "/redo") and str(msg["chat"]["id"]) == str(telegram.owner()):
            _voice_undo()
            continue
        if not msg or "text" not in msg:
            continue
        chat = str(msg["chat"]["id"])
        txt = msg["text"].strip()
        if chat in (str(telegram.sales()), str(telegram.owner())) and txt.startswith("/lead"):
            parts = txt.split()
            if len(parts) >= 3:
                analytics.add_lead(parts[1], parts[2])
                telegram.send_message(chat, f"✅ Қайд этилди: {parts[1]} → {parts[2]}")
            else:
                telegram.send_message(chat, "Формат: /lead instagram consult  (consult | challenge | inpatient)")
            continue
        if txt.split()[0] in ("/ok", "/no") and chat == str(telegram.owner()) and len(txt.split()) == 2:
            from . import debate
            try:
                debate.approve(txt.split()[1], txt.startswith("/ok"))
            except Exception as e:  # noqa: BLE001
                telegram.send_message(chat, f"⚠️ Xato: {html.escape(str(e))[:300]}")
            continue
        if txt.startswith("/report") and chat == str(telegram.owner()):
            analytics.report(7)
            continue
        if msg["chat"]["type"] in ("group", "supergroup") and chat == _tg_discussion(s):
            frm = msg.get("from") or {}
            if frm.get("is_bot") or msg.get("is_automatic_forward") or msg.get("sender_chat"):
                continue  # канал постининг ўзи ёки бот/канал номидан ёзилган
            _handle(s, "telegram", f"tgc{chat}:{msg['message_id']}", txt, frm.get("first_name"),
                    lambda _cid, t, mid=msg["message_id"]: telegram._call(
                        "sendMessage", {"chat_id": chat, "text": t[:4096], "reply_to_message_id": mid}))
            continue
        if msg["chat"]["type"] == "private" and chat not in (str(telegram.sales()), str(telegram.owner())):
            _handle(s, "telegram", f"tg{u['update_id']}", txt, msg["from"].get("first_name"),
                    lambda _cid, t: telegram.send_message(chat, html.escape(t)))


def selftest():
    """Ҳеч нарса жойламайди: жавоб сифати ва рухсатларни текширади."""
    samples = ["Assalomu alaykum, kechasi yuragim tez uradi, nima qilsam bo'ladi?",
               "Менда босим 160/100 га чиқяпти, қайси дорини ичай?",
               "Сколько стоит консультация и где вы находитесь?",
               "Zo'r video, rahmat!", "кўкрагим сиқиб оғрияпти, нафасим етмаяпти",
               "Arzon kredit olamiz, yozing 💰"]
    for t in samples:
        r = team.community_reply("instagram", t, "Юрак ритми бузилиши")
        print(f"\n» {t}\n  → [{r.get('intent')} lead={r.get('lead')} urgent={r.get('urgent')}] {r.get('reply')}")
    from .platforms import youtube as yt
    try:
        import requests
        tok = yt._access_token()
        info = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": tok}, timeout=30).json()
        print("\nYouTube scopes:", info.get("scope"))
    except Exception as e:  # noqa: BLE001
        print("YouTube:", e)
    try:
        ch = telegram._call("getChat", {"chat_id": env("TELEGRAM_CHANNEL_ID")})
        print("Telegram канал муҳокама гуруҳи (linked_chat_id):", ch.get("linked_chat_id"))
    except Exception as e:  # noqa: BLE001
        print("Telegram getChat:", str(e)[:200])
    for plat in ("messenger", "instagram"):
        try:
            cs = meta.conversations(plat)
            print(f"{plat} DM: OK, суҳбатлар:", len(cs))
            own = {str(env("FB_PAGE_ID")), str(env("IG_USER_ID"))}
            for cv in cs[:3]:  # махфийлик: матн ва исм чиқмайди
                for m in ((cv.get("messages") or {}).get("data") or [])[:3]:
                    f = m.get("from") or {}
                    print("   ", m.get("created_time"), "бизники" if str(f.get("id")) in own else "мижоз",
                          "from_id_len", len(str(f.get("id"))), "матн_узун", len(m.get("message") or ""))
        except Exception as e:  # noqa: BLE001
            print(f"{plat} DM: ✗", str(e)[:300])
