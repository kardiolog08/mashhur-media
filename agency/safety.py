"""Medical Compliance: қоидавий фильтр + LLM текшируви. Шубҳали элементлар жойланмайди."""
from __future__ import annotations

import json
import re

from . import llm
from .core import BRAND, DATA, SAFETY, log, write_json

ITEMS = [
    "instagram.reels", "instagram.post", "instagram.stories",
    "youtube.shorts", "tiktok", "facebook.post", "facebook.video_description",
    "telegram.useful_post", "telegram.interactive", "whatsapp.status", "whatsapp.client_messages",
    "telegram.video_caption", "facebook.album_text", "telegram.carousel_text", "instagram.image",
]


def get_item(pkg: dict, path: str):
    cur = pkg
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _texts(obj) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return "\n".join(_texts(v) for v in obj.values())
    if isinstance(obj, list):
        return "\n".join(_texts(v) for v in obj)
    return ""


def rule_check(text: str) -> list[str]:
    issues = []
    low = text.lower()
    for pat in SAFETY["forbidden_patterns"]:
        if re.search(pat, low, re.I):
            issues.append(f"тақиқланган ибора: /{pat}/")
    if re.search(SAFETY["dosage_pattern"], low, re.I):
        issues.append("аниқ дори дозаси")
    c = BRAND["contacts"]
    brand_phones = {re.sub(r"\D", "", p) for p in [c.get("booking_phone", ""), *c.get("booking_phones", [])] if p}
    for pat in SAFETY["pii_patterns"]:
        for m in re.finditer(pat, text):
            if re.sub(r"\D", "", m.group(0)) not in brand_phones:
                issues.append("бегона телефон рақами (PII)")
    return issues


def llm_check(pkg: dict) -> dict:
    """{item_path: {"risk": 0-10, "issues": [...], "fix": "..."}}"""
    if not (SAFETY.get("llm_review") and llm.available()):
        return {}
    payload = {p: get_item(pkg, p) for p in ITEMS if get_item(pkg, p) is not None}
    from .team import _sys
    res = llm.chat_json(
        _sys("compliance"),
        "Ҳар бир элементни текшир: тиббий хато, гайдлайнга зидлик, кафолат/ваъда, қўрқитиш, доза, "
        "индивидуал маслаҳат, бемор махфийлиги, реклама қонунчилигига зидлик. Риск 0 (тоза) — 10 (жуда хавфли).\n"
        "Жавоб: {\"<item_path>\": {\"risk\": int, \"issues\": [..], \"fix\": \"қисқа тавсия\"}}\n\n"
        + json.dumps(payload, ensure_ascii=False),
        max_tokens=4000,
        temperature=0.0,
    )
    return res


def review(pkg: dict) -> dict:
    """Пакетга _review ва _held қўшади. _held'даги элементлар жойланмайди."""
    held, report = [], {}
    llm_res = {}
    try:
        llm_res = llm_check(pkg)
    except Exception as e:  # LLM текшируви ишламаса — эҳтиёткорлик: тиббий матнлар қоидавий фильтрдан ўтади
        log.error("LLM compliance хатоси: %s", e)
    for path in ITEMS:
        item = get_item(pkg, path)
        if item is None:
            continue
        issues = rule_check(_texts(item))
        r = llm_res.get(path, {}) if isinstance(llm_res, dict) else {}
        risk = int(r.get("risk", 0) or 0)
        if risk > SAFETY["max_risk_score"]:
            issues += [f"LLM риск {risk}: {i}" for i in r.get("issues", [])] or [f"LLM риск {risk}"]
        report[path] = {"issues": issues, "risk": risk, "fix": r.get("fix")}
        if issues:
            held.append(path)
    pkg["_review"] = report
    pkg["_held"] = held
    if held:
        write_json(DATA / "held" / f"{pkg['date']}.json", {p: {"item": get_item(pkg, p), **report[p]} for p in held})
        log.warning("Ушлаб қолинди: %s", held)
    return pkg


def disclaimer(lang: str = "uz") -> str:
    return SAFETY["required_disclaimer_ru" if lang == "ru" else "required_disclaimer_uz"]
