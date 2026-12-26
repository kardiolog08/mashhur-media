"""Munozara postlari (doktor 2026-12-21): haftada 2 ta, Instagram'dagi eng ko'p muhokama qilingan
kardiologiya / tibbiyot mavzulari asosida, o'zbek tilida, «robot-feyk» posti uslubida.

Jarayon:
  scan  — har kuni: Instagram Graph API hashtag qidiruvi (#cardiology va boshqalar) → eng ko'p izoh
          yig'gan postlar data/debate/candidates.jsonl ga yig'iladi (faqat mavzu, matn va havola).
  make  — seshanba va juma: oxirgi 7 kunlik nomzodlardan bitta tibbiy mavzu tanlanadi (oldin
          ishlatilmagan), ilmiy tekshiriladi, o'zbekcha munozarali post yoziladi, O'ZIMIZNING kartochka
          yasaladi (boshqaning rasmi ko'chirilmaydi) va doktorga Telegram'da manbalar bilan yuboriladi.
  /ok <nom> — doktor tasdiqlasa, community buyrug'i custom.run orqali joylaydi:
          Instagram (Mashhur kardiolog AI + Mashhur kardiolog), Facebook, Telegram kanal.
  /no <nom> — bekor qilinadi.

Qoidalar: faqat dalilga asoslangan; feyk bo'lsa — feykligini ochiq aytish; qo'rqitmaslik; davolanish
va'da qilinmaydi; har postda 103 ogohlantirishi; bemor ma'lumoti hech qachon.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from .core import DATA, ApiError, env, log, now_tk, read_json, write_json

DIR = DATA / "debate"
CAND = DIR / "candidates.jsonl"
USED = DIR / "used.json"
HASHTAGS = ["cardiology", "cardiologist", "heartdisease", "hearthealth", "medicalnews", "healthmyths"]
MAKE_DAYS = (1, 4)  # seshanba=1, juma=4 (Python weekday)

SYSTEM = """Sen — Toshkentdagi kardiolog Mashhura Sirojiddinovnaning («Mashhur kardiolog») SMM-muharriri va
ilmiy tekshiruvchisisan. Pozitsiya: dori — kerak bo'lganda, yurish va sog'lom odat — har kuni; qaysi biri
kerakligini tahlil hal qiladi. Uslub: premium, iliq, ilmiy, qo'rqitmasdan. Til: o'zbek (lotin).
Qat'iy qoidalar: faqat dalilga asoslangan ma'lumot; aniq bilmagan raqam/manbani to'qima; feyk bo'lsa —
feykligini ochiq ayt; davolanish kafolati va'da qilinmaydi; dori tashlashga undamaysan; reklama yo'q."""

PROMPT = """Instagram'da so'nggi kunlarda eng ko'p muhokama qilingan postlar (xorijiy, xeshteg qidiruvi):
{items}

Oldin ishlatilgan mavzular (takrorlama): {used}

Vazifa:
1) Kardiologiya yoki tibbiyotga oid, odamlarni bahsga chorlaydigan BITTA mavzuni tanla (mish-mish, yangi
   tadqiqot, bahsli maslahat, feyk xabar). Reklama, mahsulot sotish, shaxsiy bemor holati — tanlanmaydi.
   Mos mavzu bo'lmasa: {{"skip": true, "reason": "..."}}.
2) Mavzuni ilmiy tekshir: nima to'g'ri, nima noto'g'ri. Faqat ishonchli manbalarni (jurnal, WHO, ESC, AHA,
   fakt-tekshiruv nashrlari) nomla, havolani faqat aniq bilsang yoz.
3) O'zbekcha post yoz — tuzilishi: ilmoqli savol → «kardiolog sifatida haqiqatni aytaman» → 2-4 ta ilmiy
   fakt (🔬) → kardiolog nuqtai nazari (❤️) → 3 variantli ovoz berish savoli (1️⃣ 2️⃣ 3️⃣) → «izohda raqam va
   NEGA deb yozing» → ulashishga chaqiriq → 103 ogohlantirishi (mavzu yurak/qon tomir xavfiga tegsa) →
   5-7 xeshteg (#mashhurkardiolog bilan).

Faqat JSON:
{{"skip": false, "topic": "qisqa mavzu nomi", "slug": "lotin-harflarda-2-4-soz",
  "source_post": "qaysi Instagram postidan ilhomlandik (havola)",
  "verdict": "to'g'ri | qisman to'g'ri | feyk | bahsli",
  "card_title": "kartochka sarlavhasi, 4-9 so'z, savol shaklida",
  "card_text": "kartochka ostidagi 1 qator, 12 so'zgacha",
  "caption": "to'liq post matni, 2000 belgigacha",
  "sources": [{{"name": "...", "url": "..."}}],
  "tags": ["..."]}}"""


def _ig_top(tag: str) -> list[dict]:
    from .platforms import meta
    hid = meta._get("ig_hashtag_search", user_id=meta.ig_id(), q=tag).get("data", [{}])[0].get("id")
    if not hid:
        return []
    d = meta._get(f"{hid}/top_media", user_id=meta.ig_id(),
                  fields="caption,comments_count,like_count,permalink,timestamp,media_type", limit=25)
    return d.get("data", [])


def scan() -> str:
    DIR.mkdir(parents=True, exist_ok=True)
    seen = {json.loads(l)["permalink"] for l in CAND.read_text(encoding="utf-8").splitlines() if l.strip()} \
        if CAND.exists() else set()
    added, errors = 0, []
    for tag in HASHTAGS:
        try:
            for m in _ig_top(tag):
                if not m.get("permalink") or m["permalink"] in seen or not (m.get("caption") or "").strip():
                    continue
                seen.add(m["permalink"])
                with open(CAND, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"day": now_tk().strftime("%Y-%m-%d"), "tag": tag,
                                        "permalink": m["permalink"], "comments": m.get("comments_count") or 0,
                                        "likes": m.get("like_count") or 0,
                                        "caption": m["caption"][:600]}, ensure_ascii=False) + "\n")
                added += 1
        except Exception as e:  # noqa: BLE001
            errors.append(f"#{tag}: {str(e)[:120]}")
    if errors and not added:
        from .platforms import telegram
        telegram.notify_owner("⚠️ Munozara mavzulari qidiruvi ishlamadi (Instagram hashtag ruxsati kerak bo'lishi "
                              "mumkin: instagram_basic + Instagram Public Content Access).\n" + "\n".join(errors[:3]))
    log.info("debate scan: +%d, xato %d", added, len(errors))
    return f"scan +{added}"


def _recent(days: int = 7) -> list[dict]:
    if not CAND.exists():
        return []
    since = (now_tk() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = [json.loads(l) for l in CAND.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r["day"] >= since]
    rows.sort(key=lambda r: (r["comments"] * 3 + r["likes"]), reverse=True)
    return rows[:25]


def make(force: bool = False) -> str:
    from . import design, llm
    from .platforms import telegram
    if not force and now_tk().weekday() not in MAKE_DAYS:
        return "make: bugun emas"
    used = read_json(USED, [])
    if any(u.get("day") == now_tk().strftime("%Y-%m-%d") for u in used):
        return "make: bugun allaqachon tayyorlangan"
    rows = _recent()
    if not rows:
        telegram.notify_owner("ℹ️ Munozara posti: bu hafta Instagram'dan nomzod mavzu topilmadi, post tayyorlanmadi.")
        return "make: nomzod yo'q"
    items = "\n".join(f"- [{r['comments']} izoh, {r['likes']} like] {r['permalink']}\n  {r['caption'][:400]}"
                      for r in rows)
    spec = llm.chat_json(SYSTEM, PROMPT.format(items=items, used=", ".join(u["topic"] for u in used[-40:]) or "—"),
                         max_tokens=6000, temperature=0.6)
    if spec.get("skip"):
        telegram.notify_owner(f"ℹ️ Munozara posti bu safar tayyorlanmadi: {spec.get('reason', '')}")
        return "make: skip"
    slug = re.sub(r"[^a-z0-9-]+", "-", (spec.get("slug") or "mavzu").lower()).strip("-")[:40] or "mavzu"
    name = f"{now_tk():%Y-%m-%d}-munozara-{slug}"
    folder = DATA / "custom" / name
    folder.mkdir(parents=True, exist_ok=True)
    design.card(spec["card_title"], spec.get("card_text", ""), out=folder / "image.jpg", variant="dark",
                cta="Fikringizni izohda yozing 👇")
    write_json(folder / "post.json", {
        "title": spec["topic"], "caption": spec["caption"], "tags": spec.get("tags", []),
        "platforms": ["instagram", "instagram2", "facebook", "telegram"],
        "status": "pending", "kind": "munozara", "source_post": spec.get("source_post"),
        "verdict": spec.get("verdict"), "sources": spec.get("sources", [])})
    used.append({"day": now_tk().strftime("%Y-%m-%d"), "topic": spec["topic"], "name": name})
    write_json(USED, used)
    src = "\n".join(f"• {s.get('name')}: {s.get('url') or '—'}" for s in spec.get("sources", [])) or "—"
    telegram.send_photo(telegram.owner(), folder / "image.jpg",
                        f"🗣 Munozara posti tayyor: {spec['topic']}\nXulosa: {spec.get('verdict')}", html=False)
    telegram.send_message(telegram.owner(), spec["caption"], html=False)
    telegram.send_message(telegram.owner(),
                          f"Ilhom manbai: {spec.get('source_post') or '—'}\nIlmiy manbalar:\n{src}\n\n"
                          f"✅ Joylash uchun: /ok {name}\n❌ Bekor qilish: /no {name}", html=False)
    return f"make: {name}"


def approve(name: str, ok: bool) -> str:
    from . import custom
    from .platforms import telegram
    f = DATA / "custom" / name / "post.json"
    if not re.fullmatch(r"[0-9a-z-]+", name) or not f.exists():
        telegram.notify_owner(f"Bunday post topilmadi: {name}")
        return "not-found"
    spec = read_json(f, {})
    if spec.get("status") != "pending":
        telegram.notify_owner(f"«{name}» allaqachon: {spec.get('status')}")
        return spec.get("status", "?")
    spec["status"] = "approved" if ok else "rejected"
    spec["decided_at"] = datetime.now().isoformat()
    write_json(f, spec)
    if not ok:
        telegram.notify_owner(f"❌ Bekor qilindi: {name}")
        return "rejected"
    custom.run(name)
    return "published"


def run(force: bool = False) -> str:
    out = [scan()]
    try:
        out.append(make(force))
    except ApiError as e:
        out.append(f"make xato: {e}")
        log.error("debate make: %s", e)
    return "; ".join(out)
