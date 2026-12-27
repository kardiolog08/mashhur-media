"""CLI:  python -m agency <буйруқ>

  plan [--date YYYY-MM-DD]        кунлик контентни тайёрлаш
  publish [--slot HH:MM]          слотдаги контентни жойлаш
  community                       изоҳ/хабарларга жавоб
  analytics                       кунлик метрикалар
  report [--days 7|30]            ҳисобот + стратегияни янгилаш
  check                           калитлар ва уланишларни текшириш
  custom --name <папка>           data/custom/<папка> даги тайёр постни жойлаш
"""
import argparse
import os
import sys

from .core import env, log


def check():
    groups = {
        "Telegram": ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL_ID", "TELEGRAM_OWNER_CHAT_ID"],
        "Медиа хостинг": ["MEDIA_REPO", "MEDIA_REPO_TOKEN"],
        "Instagram + Facebook": ["META_PAGE_TOKEN", "IG_USER_ID", "FB_PAGE_ID"],
        "YouTube": ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"],
        "TikTok": ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"],
    }
    from .team import library_days_left
    days = library_days_left()
    llm_on = bool(env("ANTHROPIC_API_KEY"))
    print(f"{'✅' if days >= 7 or llm_on else '⚠️'} Контент кутубхонаси — {days} кунлик тайёр контент"
          + (" (+ AI калит бор)" if llm_on else " (AI калитсиз режим)"))
    ok_all = True
    for g, keys in groups.items():
        miss = [k for k in keys if not env(k)]
        print(f"{'✅' if not miss else '❌'} {g}" + (f" — йўқ: {', '.join(miss)}" if miss else ""))
        ok_all &= not miss
    return 0 if ok_all else 1


def _resolve_meta():
    """Фақат META_USER_TOKEN берилган бўлса, саҳифа токенини олдиндан оламиз: режалаштирувчи ва
    community/analytics META_PAGE_TOKEN борлигига қараб ишлайди, акс ҳолда Instagram/Facebook жим ўтказиб юборилади."""
    if env("META_PAGE_TOKEN") or not env("META_USER_TOKEN"):
        return
    from .platforms import meta
    try:
        meta._tok()
    except Exception as e:  # noqa: BLE001 — бошқа тармоқлар ишлайверсин
        log.error("Meta токени ишламади, Instagram/Facebook ўтказиб юборилади: %s", type(e).__name__)


def main(argv=None):
    p = argparse.ArgumentParser(prog="agency")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan"); a.add_argument("--date")
    a = sub.add_parser("publish"); a.add_argument("--slot"); a.add_argument("--date")
    sub.add_parser("community")
    a = sub.add_parser("debate"); a.add_argument("--force", action="store_true")
    sub.add_parser("community-test")
    a = sub.add_parser("repost"); a.add_argument("--name")
    sub.add_parser("analytics")
    a = sub.add_parser("report"); a.add_argument("--days", type=int, default=7)
    sub.add_parser("check")
    a = sub.add_parser("custom"); a.add_argument("--name", required=True)
    a.add_argument("--redo", default="", help="масалан: instagram,facebook,youtube — ўчириб қайта жойлаш")
    a = sub.add_parser("tiktok-auth"); a.add_argument("--code", required=True)
    a = sub.add_parser("send-owner"); a.add_argument("--file"); a.add_argument("--text", default="")
    a.add_argument("--msg", help="reminders/<name>.txt матни эгасига юборилади")
    a = sub.add_parser("youtube-public"); a.add_argument("--ids", required=True)
    a = sub.add_parser("telegram-setup"); a.add_argument("--channel", required=True)
    args = p.parse_args(argv)
    _resolve_meta()

    if args.cmd == "check":
        return check()
    if args.cmd == "send-owner":
        from pathlib import Path
        from .platforms import telegram
        if args.file:
            telegram.send_document(telegram.owner(), Path(args.file), args.text)
        if args.msg:
            from .core import ROOT
            telegram.send_message(telegram.owner(), (ROOT / "reminders" / f"{args.msg}.txt").read_text(encoding="utf-8"))
        return 0
    if args.cmd == "youtube-public":
        from .platforms.youtube import set_public
        for vid in args.ids.split(","):
            log.info("YouTube public: %s", set_public(vid.strip()))
        return 0
    if args.cmd == "telegram-setup":
        from .platforms.telegram import setup
        r = setup(args.channel)
        return 0 if r.get("TELEGRAM_CHANNEL_ID") and r.get("TELEGRAM_OWNER_CHAT_ID") else 1
    if args.cmd == "tiktok-auth":
        from .platforms.tiktok import exchange_code
        exchange_code(args.code)
        return 0
    if args.cmd == "plan":
        from .orchestrator import plan
        plan(args.date)
    elif args.cmd == "publish":
        from .orchestrator import publish
        res = publish(args.slot, args.date)
        if any(str(v).startswith("error") for v in res.values()):
            log.error("Баъзи элементлар жойланмади: %s", res)
    elif args.cmd == "custom":
        from .custom import run
        res = run(args.name, [x for x in args.redo.split(",") if x] or None)
        if any(k.endswith("_error") for k in res):
            log.error("Баъзи тармоқларга жойланмади: %s", res)
    elif args.cmd == "repost":
        from .repost import run as repost_run
        res = repost_run(args.name)
        if any(k.endswith("_error") for k in res):
            log.error("Repost: baʼzi tarmoqlarga chiqmadi: %s", res)
    elif args.cmd == "community-test":
        from .community import selftest
        selftest()
    elif args.cmd == "debate":
        from .debate import run as debate_run
        log.info("Munozara: %s", debate_run(args.force))
    elif args.cmd == "community":
        from .community import run
        run()
    elif args.cmd == "analytics":
        from .analytics import collect
        collect()
    elif args.cmd == "report":
        from .analytics import report
        report(args.days)
    return 0


if __name__ == "__main__":
    sys.exit(main())
