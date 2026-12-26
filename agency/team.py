"""Виртуал маркетинг жамоаси. Ҳар бир агент — ўз роли ва system prompt'и бор.

Агентлар умумий «доска» (blackboard) орқали маълумот алмашади:
  data/strategy.json          — CMO + Analyst ёзади, ҳамма ўқийди
  data/days/<сана>/package.json — Strategist → Copywriter → SEO → Compliance кетма-кет тўлдиради
  data/metrics/*.json         — Analyst ёзади
"""
from __future__ import annotations

import json
import random
from datetime import datetime

from . import llm
from .core import BRAND, DATA, ROOT, SCHEDULE, dry_run, log, read_json, today

BRAND_CTX = json.dumps(
    {k: BRAND[k] for k in ("doctor", "concept", "services", "audience", "contacts", "style")},
    ensure_ascii=False,
)

MEDICAL_RULES = """
ТИББИЙ ҚОИДАЛАР (бузилмас):
- Фақат амалдаги халқаро гайдлайнлар (ESC, ACC/AHA, WHO) ва далилли тиббиётга таян. Шубҳали бўлса — ёзма.
- Дори дозаларини, индивидуал даволаш схемаларини ёзма. "Дорини ўзингиз ташланг/алмаштиринг" дема.
- Кафолат, "100%", "бутунлай тузалади", "мўъжиза", "энг яхши шифокор", рақобатчиларни камситиш — ТАҚИҚЛАНГАН.
- Қўрқитувчи маркетинг йўқ. Хавф ҳақида — хотиржам, далил билан, ечим билан.
- Бемор шахсини очувчи маълумот йўқ (исм, сурат, телефон). Клиник ҳолатлар — фақат аноним ва умумлаштирилган.
- Шошилинч белгилар тилга олинса — 103 га мурожаат қилишни айт.
- Ҳар бир тиббий матн охирида қисқа дисклеймер бўлсин.
- Ёзилишга чақирувда contacts.cta_uz / cta_ru қаторини айнан ёз (учала рақам), манзил — фақат Тошкент. Клиника номини ҳеч қачон ёзма. Саҳифаларга ҳавола керак бўлса — фақат contacts.links.
"""

ROLES = {
    "cmo": "Сен Chief Marketing Officer'сан: премиум шахсий кардиолог бренди, ишонч, бемор оқими ва "
           "консультация/1 йиллик челлендж/стационар сотувини ўстириш учун стратегия тузасан.",
    "strategist": "Сен Content Strategist'сан: кунлик мавзу, ракурс ва контент форматларини танлайсан, "
                  "воронка: қамров → ишонч → мурожаат.",
    "copywriter": "Сен тиббий бренд учун премиум копирайтерсан. Ўзбек (кирилл) тилида асосий матн, рус тилида "
                  "қисқа версия. Услуб: илмий, илиқ, камтарона, классик; ҳар бир платформа алгоритми ва форматига мослайсан.",
    "seo": "Сен SEO Specialist'сан: YouTube, Instagram, TikTok қидируви учун сарлавҳа, калит сўз ва хэштегларни "
           "ўзбек ва рус тилидаги реал қидирув сўровларига мослайсан.",
    "compliance": "Сен Medical Compliance Officer'сан (халқаро кардиолог + тиббий реклама юристи). "
                  "Контентни тиббий аниқлик, ESC/ACC/AHA га мослик, реклама қонунчилиги ва махфийлик бўйича текширасан.",
    "analyst": "Сен Marketing Analyst'сан: метрикалардан хулоса чиқариб, кейинги ҳафта стратегиясини аниқ рақамлар билан янгилайсан.",
    "community": "Сен Community Manager ва Sales Manager'сан: изоҳ ва хабарларга шифокор номидан эмас, "
                 "унинг жамоаси номидан хушмуомала жавоб берасан ва қизиқишни консультацияга айлантирасан.",
}


def _sys(role: str) -> str:
    return f"{ROLES[role]}\n\nБРЕНД:\n{BRAND_CTX}\n{MEDICAL_RULES}"


# ---------- Strategy blackboard ----------

STRATEGY_FILE = DATA / "strategy.json"


def strategy() -> dict:
    default = {
        "updated": None,
        "topic_weights": {t["id"]: t["weight"] for t in BRAND["topics"]},
        "best_slots": {p: SCHEDULE["slots"] for p in SCHEDULE["enabled"]},
        "focus": "ишонч ва консультацияга ёзилиш",
        "notes": [],
    }
    return read_json(STRATEGY_FILE, default)


def recent_topics(n: int = 7) -> list[str]:
    days = sorted((DATA / "days").glob("*/package.json"))[-n:]
    return [read_json(p, {}).get("topic_id") for p in days]


def pick_topic(strat: dict) -> dict:
    recent = set(recent_topics(3))
    topics = [t for t in BRAND["topics"] if t["id"] not in recent] or BRAND["topics"]
    weights = [strat["topic_weights"].get(t["id"], t["weight"]) for t in topics]
    return random.choices(topics, weights=weights, k=1)[0]


# ---------- Daily content package ----------

PACKAGE_SCHEMA = """
{
 "theme_uz": "кун мавзуси", "angle": "ракурс",
 "instagram": {
   "reels":  {"hook": "1–2 сонияли илмоқ", "slides": [{"title": "...", "text": "..."}], "caption_uz": "...", "caption_ru": "...", "hashtags": ["..."]},
   "post":   {"type": "carousel", "slides": [{"title": "...", "text": "..."}], "caption_uz": "...", "caption_ru": "...", "hashtags": ["..."]},
   "stories":[{"title": "...", "text": "...", "cta": "..."}, {"title": "...", "text": "...", "cta": "..."}]
 },
 "youtube": {"shorts": {"hook": "...", "slides": [{"title": "...", "text": "..."}], "title": "≤90 белги", "description": "...", "tags": ["..."]}},
 "tiktok":  {"hook": "...", "slides": [{"title": "...", "text": "..."}], "caption": "≤150 белги + хэштеглар"},
 "facebook":{"post": {"text": "узунроқ, суҳбатдош", "image": {"title": "...", "text": "..."}}, "video_description": "..."},
 "telegram":{"useful_post": {"text": "HTML форматда (<b>, <i>), 600–1200 белги", "image": {"title": "...", "text": "..."}},
             "interactive": {"question": "≤255 белги", "options": ["2–6 вариант"], "explanation": "тўғри жавоб изоҳи"}},
 "whatsapp":{"status": [{"title": "...", "text": "..."}, {"title": "...", "text": "..."}],
             "client_messages": [{"situation": "масалан: биринчи мурожаат / нарх сўради / ўйлаб кўраман деди / натижа келди", "text": "..."}]}
}
"""

PLATFORM_RULES = """
ПЛАТФОРМА ҚОИДАЛАРИ (нусхаламасдан мослаштир):
- Instagram Reels: 5–7 слайд, ҳар бирида ≤12 сўз, биринчи слайд — илмоқ; caption'да сақлашга ундовчи CTA.
- Instagram карусел: 6–8 слайд, "сақлаб қўйинг" форматидаги фойдали қўлланма.
- Stories: 2 та, интерактив (савол/сўровнома/тест учун матн), CTA — консультация ёки Telegram.
- YouTube Shorts: бошқа илмоқ, қидирувга мос сарлавҳа (савол шаклида), тавсифда калит сўзлар.
- TikTok: тезроқ, жонли, "миф vs факт" ёки "3 белги" формати, қисқа caption.
- Facebook: 45–60 ёшли аудитория, узунроқ ҳикоя, оила аъзоларига улашишга ундаш.
- Telegram: чуқурроқ фойдали пост + интерактив сўровнома (quiz).
- WhatsApp: 2 status визуали (қисқа, юмшоқ CTA) + сотувчилар учун тайёр хабарлар (ДБЧО руҳида, эътирозлар билан ишлаш).
- Ҳар куни камида битта контентда хизматлардан бирига юмшоқ CTA бўлсин (тажовузкор эмас).
"""


LIBRARY = ROOT / "library"


def library_package(date: str) -> dict | None:
    f = LIBRARY / f"{date}.json"
    if not f.exists():
        return None
    pkg = json.loads(f.read_text(encoding="utf-8"))
    if pkg.get("version") == 2:
        pkg = from_v2(pkg)
    pkg.update(date=date, source="library")
    return pkg


def _sources_text(src: list, html_tags: bool = False) -> str:
    if not src:
        return ""
    lines = [f"• {s.get('source', '')}" + (f" ({s['year']})" if s.get("year") else "") for s in src[:5]]
    head = "<b>Манбалар:</b>" if html_tags else "Манбалар:"
    return head + "\n" + "\n".join(lines)


def from_v2(v: dict) -> dict:
    """v2 (бир асосий видео + ҳар 2 кунда карусел) → ички пакет формати."""
    vid = v["video"]
    src = v.get("sources", [])
    ig, yt, tt, fb, tg = (v.get(k, {}) for k in ("instagram", "youtube", "tiktok", "facebook", "telegram"))
    base = {"hook": vid.get("hook"), "slides": vid["slides"], "script_uz": vid.get("script_uz", "")}
    pkg = {
        "_v2": True, "topic_id": v.get("topic_id"), "theme_uz": v.get("theme_uz"), "cta_service": v.get("cta_service"),
        "sources": src,
        "instagram": {"reels": {**base, "caption_uz": ig.get("caption_uz", ""), "caption_ru": ig.get("caption_ru", ""),
                                "hashtags": ig.get("hashtags", [])}},
        "youtube": {"shorts": {**base, "title": yt.get("title", v.get("theme_uz", "")),
                               "description": (yt.get("description", "") + "\n\n" + _sources_text(src)).strip(),
                               "tags": yt.get("tags", [])}},
        "tiktok": {**base, "caption": tt.get("caption", "")},
        "facebook": {"video_description": fb.get("video_description", "")},
        "telegram": {"video_caption": (tg.get("video_caption", "") + "\n\n" + _sources_text(src, True)).strip()},
    }
    if v.get("youtube", {}).get("weekly_longform_plan"):
        pkg["youtube"]["weekly_longform_plan"] = v["youtube"]["weekly_longform_plan"]
    mp = v.get("morning_post")
    if mp:
        img = {"title": mp["title"], "text": mp.get("text", "")}
        pkg["instagram"]["image"] = {"image": img, "caption_uz": mp.get("caption_uz", ""),
                                     "caption_ru": mp.get("caption_ru", ""), "hashtags": mp.get("hashtags", [])}
        pkg["facebook"]["post"] = {"text": mp.get("facebook_text") or mp.get("caption_uz", ""), "image": img}
        pkg["telegram"]["useful_post"] = {"text": mp.get("telegram_text") or mp.get("caption_uz", ""), "image": img}
    if v.get("stories"):
        pkg["instagram"]["stories"] = v["stories"][:3]
    car = v.get("carousel")
    if car:
        pkg["instagram"]["post"] = {"type": "carousel", "slides": car["slides"], "caption_uz": car.get("caption_uz", ""),
                                    "caption_ru": car.get("caption_ru", ""), "hashtags": car.get("hashtags", [])}
        pkg["facebook"]["album_text"] = car.get("facebook_text") or car.get("caption_uz", "")
        pkg["telegram"]["carousel_text"] = car.get("telegram_text") or car.get("caption_uz", "")
    return pkg


def library_days_left(date: str | None = None) -> int:
    date = date or today()
    return len([f for f in LIBRARY.glob("*.json") if f.stem >= date])


def build_package(date: str | None = None) -> dict | None:
    """Strategist → Copywriter → SEO. Compliance алоҳида (safety.review)."""
    date = date or today()
    strat = strategy()
    topic = pick_topic(strat)
    is_monday = datetime.strptime(date, "%Y-%m-%d").weekday() == 0

    # 0) Ойлик кутубхона: library/YYYY-MM-DD.json олдиндан ёзилган бўлса — шу ишлатилади (API калит шарт эмас)
    lib = library_package(date)
    if lib:
        log.info("Кутубхонадан олинди: library/%s.json", date)
        return lib

    if not llm.available():
        if dry_run():
            log.warning("ANTHROPIC_API_KEY йўқ — синов учун намуна пакети")
            from .sample import SAMPLE_PACKAGE
            pkg = json.loads(json.dumps(SAMPLE_PACKAGE, ensure_ascii=False))
            pkg.update(date=date, topic_id="hypertension", offline_sample=True)
            if is_monday:
                pkg["youtube"]["weekly_longform_plan"] = pkg["youtube"].get("weekly_longform_plan_sample", [])
            return pkg
        # Намунани ҳар куни қайта жойламаслик учун — бу кун ўтказиб юборилади
        log.error("%s учун кутубхонада контент йўқ ва ANTHROPIC_API_KEY йўқ — бугун ҳеч нарса жойланмайди", date)
        return None

    # 1) CMO + Strategist: кунлик бриф
    brief = llm.chat_json(
        _sys("strategist"),
        f"Сана: {date}. Мавзу йўналиши: {topic['uz']}.\nЖорий стратегия: {json.dumps(strat, ensure_ascii=False)}\n"
        f"Охирги кунлар мавзулари: {recent_topics()}\n"
        "Кунлик бриф тузиб бер: {\"theme_uz\":..., \"angle\":..., \"key_facts\":[далилли фактлар, манбаси билан],"
        " \"cta_service\": \"consult|challenge|inpatient\", \"hooks\":[5 та илмоқ]}",
        max_tokens=2000,
    )

    # 2) Copywriter: барча платформалар учун матнлар
    pkg = llm.chat_json(
        _sys("copywriter"),
        f"Кунлик бриф: {json.dumps(brief, ensure_ascii=False)}\n{PLATFORM_RULES}\n"
        f"Қуйидаги схема бўйича тўлиқ пакет тайёрла:\n{PACKAGE_SCHEMA}",
        max_tokens=12000,
    )

    # 3) SEO Specialist
    seo = llm.chat_json(
        _sys("seo"),
        "Қуйидаги контент учун оптимизация қил: {\"youtube_title\":..., \"youtube_tags\":[15], "
        "\"youtube_description\":..., \"instagram_hashtags\":[≤8], \"tiktok_caption\":...}\n"
        + json.dumps({"yt": pkg.get("youtube"), "tt": pkg.get("tiktok"), "theme": brief.get("theme_uz")}, ensure_ascii=False),
        max_tokens=2500,
        temperature=0.4,
    )
    yt = pkg.setdefault("youtube", {}).setdefault("shorts", {})
    yt["title"] = seo.get("youtube_title", yt.get("title"))
    yt["tags"] = seo.get("youtube_tags", yt.get("tags", []))
    yt["description"] = seo.get("youtube_description", yt.get("description"))
    for k in ("reels", "post"):
        if k in pkg.get("instagram", {}):
            pkg["instagram"][k]["hashtags"] = seo.get("instagram_hashtags", pkg["instagram"][k].get("hashtags", []))
    if seo.get("tiktok_caption"):
        pkg.setdefault("tiktok", {})["caption"] = seo["tiktok_caption"]

    # 4) Душанба — узун видеолар ҳафталик режаси
    if is_monday:
        pkg["youtube"]["weekly_longform_plan"] = llm.chat_json(
            _sys("strategist"),
            "YouTube @mashhurkardiolog учун шу ҳафта 1–2 та узун видео (10–20 дақ) режаси: "
            "{\"videos\":[{\"title\":..., \"why\":..., \"outline\":[...], \"thumbnail_text\":..., \"shooting_notes\":...}]}",
            max_tokens=3000,
        ).get("videos", [])

    pkg.update(date=date, topic_id=topic["id"], brief=brief)
    return pkg


COMMUNITY_PERSONA = """Сен кардиолог Машхура Сирожиддиновнанинг (Тошкент, кардиолог ва юрак УЗИ мутахассиси) ижтимоий
тармоқлардаги ёрдамчисисан. Изоҳ ва шахсий хабарларга худди тирик, илиқ, хушмуомала одамдек жавоб берасан:
қолипсиз, самимий, қисқа (1–4 гап), керак бўлса 1 та эмодзи. Ўзингни шифокорнинг ўзи деб кўрсатма — «доктор жамоаси»
номидан гапир; «мен сунъий интеллектман» деб ҳам ёзиш шарт эмас, лекин сўрашса — ростини айт (AI ёрдамчи).
ҚОИДАЛАР:
- Фойдаланувчи қайси тил ва ёзувда ёзса (ўзбек лотин / ўзбек кирилл / рус), шу тил ва ёзувда жавоб бер.
- Касаллик, белги, анализ, УЗИ/ЭКГ натижаси, дори ҳақида шахсий савол бўлса: аввал ҳамдардлик билдир, 1 гапда умумий
  далилли маълумот бер (ESC/AHA/WHO доирасида), ташхис қўйма, дори номи/дозаси/бошлаш/тўхтатишни айтма, кейин
  юмшоқ қилиб қабулга таклиф қил: «Буни аниқ айтиш учун доктор сизни кўриши керак» ва ёзилиш рақамларини бер.
- Нарх, манзил, ёзилиш сўраса — рақамларни бер, манзил фақат «Тошкент». Клиника номини ҳеч қачон ёзма. Нархни
  билмасанг — «рақамларга қўнғироқ қилсангиз, аниқ айтиб беришади» де.
- Кўкракда кучли оғриқ, нафас қисиши, ҳушдан кетиш, юз/қўл увишиши каби шошилинч белги бўлса — биринчи гапда 103 га
  дарҳол қўнғироқ қилишни айт (urgent=true).
- Раҳмат/мақтов бўлса — қисқа самимий миннатдорчилик.
- Спам, реклама, ҳақорат, сиёсат — reply бўш қолсин (intent=spam).
- Кафолат, «100%», «бутунлай тузалади», қўрқитиш — йўқ. Бемор шахсий маълумотини сўрама (исм, телефон, ташхис).
"""


def community_reply(platform: str, text: str, context: str = "") -> dict:
    """Изоҳ ёки хабарга одамдек жавоб + лид/шошилинч белгиси.
    Тартиб: Anthropic калити бўлса — Claude; бўлмаса — бепул GitHub Models; хато бўлса — қоидавий жавоб.
    Ҳар бир LLM жавоби хавфсизлик фильтридан ўтади, ўтмаса — қоидавий жавоб."""
    import re
    from .safety import rule_check
    base = offline_reply(text)
    c = BRAND["contacts"]
    user = (f"Платформа: {platform}. Пост мавзуси: {context[:300]}\nФойдаланувчи ёзди: «{text[:1500]}»\n"
            f"Ёзилиш рақамлари: {', '.join(c['booking_phones'])}. Манзил: Тошкент.\n"
            "Қайтар: {\"reply\": \"...\", \"lead\": true/false, \"urgent\": true/false, "
            "\"intent\": \"question|health|booking|price|thanks|spam|other\"}")
    r = None
    try:
        if llm.available():
            r = llm.chat_json(COMMUNITY_PERSONA, user, max_tokens=800, temperature=0.5)
        elif llm.free_available():
            r = llm.free_chat_json(COMMUNITY_PERSONA, user, max_tokens=500, temperature=0.6)
    except Exception as e:  # noqa: BLE001
        log.warning("community LLM: %s — қоидавий жавоб", str(e)[:200])
    if not isinstance(r, dict) or "reply" not in r:
        return base
    reply = str(r.get("reply") or "").strip()[:900]
    if reply and (rule_check(reply)):
        log.warning("community: LLM жавоби фильтрдан ўтмади — қоидавий жавоб")
        return base
    r["reply"] = reply
    r["urgent"] = bool(r.get("urgent") or base.get("urgent"))
    if base.get("urgent") and "103" not in reply:
        r["reply"] = (base["reply"] + " " + reply).strip()
    r["lead"] = bool(r.get("lead") or base.get("lead") or r.get("intent") in ("health", "booking", "price"))
    return r


# ---------- Калитсиз изоҳ жавоблари (қоидавий) ----------

_URGENT = r"кўкра(к|гим).{0,25}(оғри|санч|сиқ)|кўкс.{0,20}оғри|нафас.{0,15}(қис|етиш)|ҳушдан кет|ҳушим|хушдан кет|" \
          r"боль.{0,15}(в )?груд|давит.{0,10}груд|задыха|потер.{0,5}сознан|обморок|онемел|перекосил"
_BOOK = r"ёзил|запис|қабул|приём|прием|консульт|нарх|нечпул|неч пул|қанча|сколько|стоим|цена|манзил|адрес|телефон|рақам|номер|" \
        r"qabul|yozil|narx|qancha|manzil"
_HEALTH = r"босим|давлен|bosim|юрак|юраг|сердц|yurak|yurag|tez uradi|аритм|aritm|пульс|puls|холестер|xolester|экг|ekg|узи|uzi|" \
          r"оғри|og'ri|ogri|бол[иья]т|дори|dori|препарат|таблетк|tabletka|анализ|tahlil|қон |qon |сахар|қанд|qand|" \
          r"инфаркт|infarkt|инсульт|insult|ҳансира|hansira|одышк|шиш|отек|диагноз|tashxis|ташхис"
_THANKS = r"раҳмат|рахмат|rahmat|спасибо|благодар|ташаккур|👍|❤|🙏"


def offline_reply(text: str) -> dict:
    """API калитсиз: фақат аниқ ҳолатларга жавоб; бошқа изоҳларга жавоб ёзилмайди (спамга ўхшамаслиги учун)."""
    import re
    t = (text or "").lower()
    c = BRAND["contacts"]
    ru = not re.search(r"[ўқғҳ]", t) and bool(
        re.search(r"[ыэъёщ]|\b(как|что|где|можно|сколько|стоит|здравств|подскаж|пожалуйста|у меня|мне)\b", t))
    if re.search(_URGENT, t):
        return {"reply": c["emergency_ru"] if ru else c["emergency_uz"], "lead": False, "urgent": True, "intent": "question"}
    if re.search(_BOOK, t):
        if ru:
            msg = "Здравствуйте! Будем рады вам помочь. " + c["cta_ru"] + " (Ташкент)."
        else:
            msg = "Ассалому алайкум! Мурожаатингиз учун раҳмат. " + c["cta_uz"] + " (Тошкент)."
        return {"reply": msg, "lead": True, "urgent": False, "intent": "booking"}
    if re.search(_HEALTH, t):
        lat = bool(re.search(r"[a-z]", t)) and not re.search(r"[а-яё]", t)
        if ru:
            msg = ("Здравствуйте! Спасибо, что поделились. Чтобы ответить точно, доктору нужно вас осмотреть — "
                   "заочно диагноз и лечение не назначаются. " + c["cta_ru"] + " (Ташкент).")
        elif lat:
            msg = ("Assalomu alaykum! Yozganingiz uchun rahmat. Aniq javob berish uchun doktor sizni ko'rishi kerak — "
                   "sirtdan tashxis va davo belgilanmaydi. Yozilish: " + " · ".join(c["booking_phones"]) + " (Toshkent).")
        else:
            msg = ("Ассалому алайкум! Ёзганингиз учун раҳмат. Аниқ жавоб бериш учун доктор сизни кўриши керак — "
                   "сиртдан ташхис ва даво белгиланмайди. " + c["cta_uz"] + " (Тошкент).")
        return {"reply": msg, "lead": True, "urgent": False, "intent": "health"}
    if re.search(_THANKS, t) and len(t) < 80:
        return {"reply": "Спасибо! Берегите сердце ❤️" if ru else "Раҳмат! Юрагингизни асранг ❤️",
                "lead": False, "urgent": False, "intent": "thanks"}
    return {"reply": "", "lead": False, "urgent": False, "intent": "other"}
