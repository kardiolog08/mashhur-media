"""Telegram AI — Bot API (расмий). Бот каналда админ бўлиши керак.
Шунингдек, сизга (OWNER) ва сотувчилар гуруҳига (SALES) хизмат хабарлари шу бот орқали келади."""
from __future__ import annotations

import json
from pathlib import Path

from ..core import ApiError, dry_run, env, http, log


def _url(method: str) -> str:
    tok = env("TELEGRAM_BOT_TOKEN")
    if not tok:
        raise ApiError("TELEGRAM_BOT_TOKEN йўқ")
    return f"https://api.telegram.org/bot{tok}/{method}"


def channel() -> str | None:
    return env("TELEGRAM_CHANNEL_ID")     # масалан @mashhurkardiolog ёки -100...


def owner() -> str | None:
    """Эгасининг chat id. Secret бўлмаса — ботга биринчи ёзганда (TELEGRAM_OWNER_USERNAME) аниқланиб, state'га ёзилади."""
    v = env("TELEGRAM_OWNER_CHAT_ID")
    if v:
        return v
    try:
        from ..core import state
        return state().get("tg_owner") or None
    except Exception:  # noqa: BLE001
        return None


def sales() -> str | None:
    return env("TELEGRAM_SALES_CHAT_ID") or owner()


def _call(method: str, data: dict | None = None, files: dict | None = None) -> dict:
    if dry_run():
        log.info("[DRY] telegram.%s → %s", method, {k: str(v)[:60] for k, v in (data or {}).items()})
        return {"message_id": 0, "dry": True}
    res = http("POST", _url(method), data=data, files=files)
    if not res.get("ok"):
        raise ApiError(f"Telegram {method}: {res}")
    return res["result"]


def send_message(chat: str, text: str, html: bool = True) -> dict:
    return _call("sendMessage", {"chat_id": chat, "text": text[:4096], "parse_mode": "HTML" if html else "",
                                 "disable_web_page_preview": "true"})


def send_photo(chat: str, path: Path, caption: str = "", html: bool = True) -> dict:
    if len(caption) > 1024:  # Telegram caption чеклови — расм + алоҳида матн
        r = _call("sendPhoto", {"chat_id": chat}, {"photo": open(path, "rb")} if not dry_run() else None)
        send_message(chat, caption, html)
        return r
    return _call("sendPhoto", {"chat_id": chat, "caption": caption, "parse_mode": "HTML" if html else ""},
                 {"photo": open(path, "rb")} if not dry_run() else None)


def send_video(chat: str, path: Path, caption: str = "") -> dict:
    return _call("sendVideo", {"chat_id": chat, "caption": caption[:1024], "parse_mode": "HTML", "supports_streaming": "true"},
                 {"video": open(path, "rb")} if not dry_run() else None)


def send_media_group(chat: str, paths: list[Path], caption: str = "") -> dict:
    media = [{"type": "photo", "media": f"attach://f{i}", **({"caption": caption[:1024]} if i == 0 else {})}
             for i, _ in enumerate(paths)]
    files = None if dry_run() else {f"f{i}": open(p, "rb") for i, p in enumerate(paths)}
    return _call("sendMediaGroup", {"chat_id": chat, "media": json.dumps(media, ensure_ascii=False)}, files)


def send_document(chat: str, path: Path, caption: str = "") -> dict:
    return _call("sendDocument", {"chat_id": chat, "caption": caption[:1024]},
                 {"document": open(path, "rb")} if not dry_run() else None)


def send_quiz(chat: str, question: str, options: list[str], correct: int | None, explanation: str = "") -> dict:
    data = {"chat_id": chat, "question": question[:300], "options": json.dumps([o[:100] for o in options[:10]], ensure_ascii=False),
            "is_anonymous": "true"}
    if correct is not None:
        data.update(type="quiz", correct_option_id=str(correct), explanation=explanation[:200])
    return _call("sendPoll", data)


def get_updates(offset: int | None) -> list[dict]:
    if dry_run():
        return []
    return http("GET", _url("getUpdates"), params={"offset": offset, "timeout": 0,
                                                    "allowed_updates": json.dumps(["message", "channel_post"])}).get("result", [])


def download_file(file_id: str, dest: Path) -> Path:
    """Ботга юборилган файлни (овоз, аудио) юклаб олиш (Bot API: 20 MB гача)."""
    import requests
    info = _call("getFile", {"file_id": file_id})
    tok = env("TELEGRAM_BOT_TOKEN")
    r = requests.get(f"https://api.telegram.org/file/bot{tok}/{info['file_path']}", timeout=120)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return dest


def member_count() -> int | None:
    try:
        return _call("getChatMemberCount", {"chat_id": channel()})
    except Exception as e:
        log.warning("Telegram member count: %s", e)
        return None


def notify_owner(text: str):
    if owner() and env("TELEGRAM_BOT_TOKEN"):
        try:
            send_message(owner(), text)
        except Exception as e:
            log.error("Owner'га хабар юборилмади: %s", e)


def setup(channel_name: str) -> dict:
    """Бир марталик созлаш: бот, канал админлиги, эгасининг chat id — ва secret'ларни GitHub'га сақлаш.
    Каналга ҳеч нарса жойламайди; эгасига битта синов хабар юборади."""
    from .tiktok import _save_secret
    report: dict = {}
    me = _call("getMe")
    report["bot"] = "@" + me["username"]
    ch = _call("getChat", {"chat_id": channel_name})
    report["channel"] = ch.get("title")
    member = _call("getChatMember", {"chat_id": channel_name, "user_id": me["id"]})
    can_post = member.get("status") == "administrator" and member.get("can_post_messages", False)
    report["bot_is_admin_can_post"] = can_post
    if not can_post:
        log.error("Бот %s каналида админ эмас ёки «Публикация сообщений» ҳуқуқи йўқ", channel_name)
    else:
        _save_secret("TELEGRAM_CHANNEL_ID", channel_name)
        report["TELEGRAM_CHANNEL_ID"] = "saved"
    owner_id = None
    for u in reversed(_call("getUpdates", {"limit": 100})):
        msg = u.get("message") or {}
        if (msg.get("chat") or {}).get("type") == "private":
            owner_id = str(msg["chat"]["id"])
            break
    if owner_id:
        _save_secret("TELEGRAM_OWNER_CHAT_ID", owner_id)
        report["TELEGRAM_OWNER_CHAT_ID"] = "saved"
        send_message(owner_id, "✅ <b>Mashhur Agency</b> уланди. Ҳисоботлар, огоҳлантиришлар ва TikTok матнлари шу ерга келади.")
    else:
        log.error("Ботга ҳали ҳеч ким /start ёзмаган — эгаси ботни очиб Start босиши керак")
    log.info("Telegram созлаш: %s", report)
    return report
