"""Эга тасдиқлаган тайёр постни (data/custom/<номи>/) барча тармоқларга жойлаш.

Папкада: image.jpg (ёки карусел учун slide_1.jpg … slide_10.jpg), video.mp4 (ихтиёрий), post.json {title, caption, tags, platforms}.
Жойланганлар data/custom/<номи>/done.json ва data/published.jsonl га ёзилади (қайта жойланмайди).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import DATA, log

TZ = timezone(timedelta(hours=5))


def _append(item: str, pid: str):
    with open(DATA / "published.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": datetime.now(TZ).strftime("%Y-%m-%d"), "item": item, "id": pid,
                            "topic": "custom", "slot": "custom", "at": datetime.now(TZ).isoformat()},
                           ensure_ascii=False) + "\n")


def _delete_old(done: dict, keys: list[str]):
    """Олдинги жойланганларни ўчиради (қайта жойлашдан олдин)."""
    import requests
    from .core import dry_run
    from .platforms import meta, youtube
    for k in keys:
        pid = done.get(k)
        if not pid or pid in ("dry", "ok") or str(pid).startswith("inbox:"):
            continue
        try:
            if dry_run():
                log.info("[DRY] delete %s %s", k, pid)
            elif k in ("instagram", "facebook"):
                r = requests.delete(meta.G(pid), params={"access_token": meta._tok()}, timeout=60)
                if r.status_code >= 400:
                    raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
            elif k == "youtube":
                r = requests.delete("https://www.googleapis.com/youtube/v3/videos", params={"id": pid},
                                    headers=youtube._h(), timeout=60)
                if r.status_code >= 400:
                    raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
            log.info("🗑 %s %s ўчирилди", k, pid)
            done.setdefault("deleted", []).append(f"{k}:{pid}")
            done.pop(k, None)
        except Exception as e:  # noqa: BLE001
            log.error("❌ delete %s %s: %s", k, pid, e)
            done[k + "_delete_error"] = str(e)[:300]


def run(name: str, redo: list[str] | None = None) -> dict:
    folder = DATA / "custom" / name
    spec = json.loads((folder / "post.json").read_text(encoding="utf-8"))
    done_f = folder / "done.json"
    done = json.loads(done_f.read_text()) if done_f.exists() else {}
    img, vid = folder / "image.jpg", folder / "video.mp4"
    slides = sorted(folder.glob("slide_*.jpg"), key=lambda p: int(p.stem.split("_")[1]))[:10]
    cap, title, tags = spec["caption"], spec.get("title", ""), spec.get("tags", [])
    plats = spec.get("platforms", ["instagram", "facebook", "telegram", "youtube", "tiktok"])
    if redo:
        _delete_old(done, redo)
        for k in list(done):
            if k.endswith("_error") and k.split("_")[0] in redo and not k.endswith("_delete_error"):
                done.pop(k)
        done_f.write_text(json.dumps(done, ensure_ascii=False, indent=1))

    urls = {}
    if {"instagram", "instagram2", "facebook"} & set(plats):
        from . import media_host
        files = {f"custom/{name}/{p.name}": p for p in (slides or [img])}
        urls = media_host.upload(files, f"custom: {name}")

    def step(key, fn):
        if key not in plats or done.get(key):
            return
        try:
            done[key] = str(fn())
            _append(f"{key}.custom", done[key])
            log.info("✅ %s: %s", key, done[key])
        except Exception as e:  # noqa: BLE001
            log.error("❌ %s: %s", key, e)
            done[key + "_error"] = str(e)[:300]
        done_f.write_text(json.dumps(done, ensure_ascii=False, indent=1))

    from .platforms import meta, telegram, youtube, tiktok
    img_url = urls.get(f"custom/{name}/image.jpg")
    slide_urls = [urls[f"custom/{name}/{p.name}"] for p in slides if f"custom/{name}/{p.name}" in urls]

    def ig_post():
        return meta.ig_carousel(slide_urls, cap[:2200]) if len(slides) > 1 else meta.ig_image(img_url, cap[:2200])

    step("instagram", ig_post)
    step("facebook", lambda: meta.fb_album(slide_urls, cap) if len(slides) > 1 else meta.fb_photo(img_url, cap))

    def ig2():
        """Ikkinchi Instagram (Mashhur kardiolog): IG_USER_ID_2 + META_PAGE_TOKEN_2 secret'lari bilan."""
        import os
        uid, tok = os.environ.get("IG_USER_ID_2"), os.environ.get("META_PAGE_TOKEN_2")
        if not uid:
            raise RuntimeError("IG_USER_ID_2 йўқ — иккинчи Instagram уланмаган")
        old = {k: os.environ.get(k) for k in ("IG_USER_ID", "META_PAGE_TOKEN")}
        os.environ["IG_USER_ID"] = uid
        if tok:
            os.environ["META_PAGE_TOKEN"] = tok
        try:
            return ig_post()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    step("instagram2", ig2)

    def tg():
        ch = telegram.channel()
        if len(slides) > 1:
            telegram.send_media_group(ch, slides)
        else:
            telegram.send_photo(ch, img, "", html=False)
        telegram.send_message(ch, cap, html=False)
        return "ok"
    step("telegram", tg)
    if vid.exists():
        step("youtube", lambda: youtube.upload(vid, title, cap, tags, shorts=True))
        step("tiktok", lambda: tiktok.upload(vid, cap[:2200]))

    try:
        telegram.send_message(telegram.owner(), "Махсус пост «%s» натижаси:\n%s" % (
            name, "\n".join(f"{k}: {v}" for k, v in done.items())), html=False)
    except Exception as e:  # noqa: BLE001
        log.warning("owner notify: %s", e)
    return done
