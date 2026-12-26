"""WhatsApp AI — WhatsApp Business Cloud API (расмий).

МУҲИМ ЧЕКЛОВ: WhatsApp API Status (ҳикоялар) жойлашни ҚЎЛЛАБ-ҚУВВАТЛАМАЙДИ.
Шунинг учун тизим ҳар куни 2 та Status визуалини сизга Telegram'да юборади — телефондан 10 сонияда жойлайсиз.

API орқали тўлиқ автомат:
  - мижоз ёзганидан кейин 24 соат ичида жавоб (send_text);
  - розилик берган мижозларга тасдиқланган шаблон хабарлар (send_template) — масалан, челленж эслатмалари.
"""
from __future__ import annotations

from ..core import ApiError, dry_run, env, http, log


def _url():
    pid = env("WA_PHONE_NUMBER_ID")
    if not (pid and env("WA_TOKEN")):
        raise ApiError("WA_PHONE_NUMBER_ID / WA_TOKEN йўқ")
    return f"https://graph.facebook.com/{env('META_GRAPH_VERSION', 'v23.0')}/{pid}/messages"


def _send(payload: dict) -> dict:
    if dry_run():
        log.info("[DRY] WhatsApp → %s", payload.get("to"))
        return {"dry": True}
    return http("POST", _url(), headers={"Authorization": f"Bearer {env('WA_TOKEN')}"},
                json={"messaging_product": "whatsapp", **payload})


def send_text(to: str, text: str) -> dict:
    return _send({"to": to, "type": "text", "text": {"body": text[:4096], "preview_url": False}})


def send_template(to: str, name: str, lang: str = "uz", params: list[str] | None = None) -> dict:
    comp = [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}] if params else []
    return _send({"to": to, "type": "template",
                  "template": {"name": name, "language": {"code": lang}, "components": comp}})
