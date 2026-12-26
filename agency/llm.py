"""LLM қатлами — Anthropic Claude API (расмий REST). Калит бўлмаса — офлайн намуна режими."""
from __future__ import annotations

import json
import re

from .core import ApiError, env, http, log

API_URL = "https://api.anthropic.com/v1/messages"


def available() -> bool:
    return bool(env("ANTHROPIC_API_KEY"))


def chat(system: str, user: str, max_tokens: int = 4000, temperature: float = 0.7) -> str:
    if not available():
        raise ApiError("ANTHROPIC_API_KEY йўқ")
    model = env("LLM_MODEL", "claude-sonnet-5-5")
    data = http(
        "POST",
        API_URL,
        headers={
            "x-api-key": env("ANTHROPIC_API_KEY"),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=300,
    )
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def chat_json(system: str, user: str, max_tokens: int = 8000, temperature: float = 0.7):
    """JSON қайтаришни талаб қилади ва ишончли ажратиб олади."""
    sys = system + "\n\nЖавобни ФАҚАТ битта яроқли JSON объект кўринишида қайтар, изоҳсиз, ```сиз."
    for attempt in range(2):
        txt = chat(sys, user, max_tokens=max_tokens, temperature=temperature)
        m = re.search(r"\{.*\}", txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError as e:
                log.warning("JSON хато (%s), қайта сўраймиз", e)
        user = user + "\n\nОлдинги жавобинг яроқли JSON эмас эди. Фақат JSON қайтар."
    raise ApiError("LLM яроқли JSON қайтармади")


# ---------- Бепул модель: GitHub Models (GITHUB_TOKEN, models: read) ----------
# Фақат изоҳ/хабар жавоблари учун. Пул тўланмайди; кунлик лимит тугаса — қоидавий жавобга қайтилади.
FREE_URL = "https://models.github.ai/inference/chat/completions"
FREE_MODELS = ("openai/gpt-4.1-mini", "openai/gpt-4o-mini")


GEMINI_MODELS = ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.5-flash")


def free_available() -> bool:
    return env("FREE_LLM", "1") != "0" and bool(env("GEMINI_API_KEY") or env("MODELS_TOKEN") or env("GITHUB_TOKEN"))


def _gemini(system: str, user: str, max_tokens: int, temperature: float) -> str:
    import time as _t
    last = None
    for i, model in enumerate(GEMINI_MODELS):
        if i:
            _t.sleep(8)  # бепул тариф дақиқалик лимити
        try:
            d = http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                     retries=2, headers={"x-goog-api-key": env("GEMINI_API_KEY"), "Content-Type": "application/json"},
                     json={"systemInstruction": {"parts": [{"text": system}]},
                           "contents": [{"role": "user", "parts": [{"text": user}]}],
                           "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens,
                                                "responseMimeType": "application/json"}},
                     timeout=60)
            parts = d["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("gemini %s: %s", model, str(e)[:200])
    raise ApiError(f"Gemini ишламади: {last}")


def free_chat(system: str, user: str, max_tokens: int = 600, temperature: float = 0.6) -> str:
    if env("GEMINI_API_KEY"):
        return _gemini(system, user, max_tokens, temperature)
    last = None
    for model in FREE_MODELS:
        try:
            d = http("POST", FREE_URL, retries=1,
                     headers={"Authorization": f"Bearer {env('MODELS_TOKEN') or env('GITHUB_TOKEN')}", "Content-Type": "application/json"},
                     json={"model": model, "max_tokens": max_tokens, "temperature": temperature,
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                     timeout=60)
            if "choices" not in d:
                raise ApiError(f"javob: {str(d)[:300]}")
            return d["choices"][0]["message"]["content"] or ""
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("free LLM %s: %s", model, str(e)[:200])
    raise ApiError(f"free LLM ишламади: {last}")


def free_chat_json(system: str, user: str, **kw):
    txt = free_chat(system + "\n\nЖавобни ФАҚАТ битта яроқли JSON объект кўринишида қайтар, ```сиз.", user, **kw)
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ApiError("free LLM JSON қайтармади")
    return json.loads(m.group(0))
