"""Instagram AI ва Facebook AI — Meta Graph API (расмий).
Талаб: Instagram Professional (Business/Creator) аккаунт Facebook саҳифага боғланган,
Meta App ва узоқ муддатли Page Access Token (instagram_content_publish, instagram_manage_comments,
instagram_manage_insights, pages_manage_posts, pages_read_engagement, pages_manage_engagement, read_insights)."""
from __future__ import annotations

import time

from ..core import ApiError, dry_run, env, http, log

V = lambda: env("META_GRAPH_VERSION", "v23.0")  # noqa: E731
G = lambda path: f"https://graph.facebook.com/{V()}/{path}"  # noqa: E731


def _tok() -> str:
    """Саҳифа токени. META_PAGE_TOKEN бўлмаса — муддатсиз User токенидан (META_USER_TOKEN) олинади."""
    import os
    t = env("META_PAGE_TOKEN")
    if not t and env("META_USER_TOKEN"):
        d = http("GET", G(page_id()), params={"fields": "access_token", "access_token": env("META_USER_TOKEN")})
        t = d.get("access_token")
        if t:
            print(f"::add-mask::{t}")
            os.environ["META_PAGE_TOKEN"] = t
    if not t:
        raise ApiError("META_PAGE_TOKEN / META_USER_TOKEN йўқ")
    return t


def ig_id() -> str:
    v = env("IG_USER_ID") or ("DRY_IG" if dry_run() else None)
    if not v:
        raise ApiError("IG_USER_ID йўқ")
    return v


def page_id() -> str:
    v = env("FB_PAGE_ID") or ("DRY_FB" if dry_run() else None)
    if not v:
        raise ApiError("FB_PAGE_ID йўқ")
    return v


def _post(path, **params):
    if dry_run():
        log.info("[DRY] POST %s %s", path, {k: str(v)[:50] for k, v in params.items()})
        return {"id": "dry"}
    return http("POST", G(path), data={**params, "access_token": _tok()})


def _get(path, **params):
    return http("GET", G(path), params={**params, "access_token": _tok()})


# ---------------- Instagram ----------------

def _wait_container(cid: str, timeout: int = 900):
    if dry_run():
        return
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = _get(cid, fields="status_code,status").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise ApiError(f"IG контейнер {cid}: {st}")
        time.sleep(10)
    raise ApiError(f"IG контейнер {cid} тайёр бўлмади")


def _publish(cid: str) -> str:
    _wait_container(cid)
    return _post(f"{ig_id()}/media_publish", creation_id=cid)["id"]


def ig_image(url: str, caption: str) -> str:
    return _publish(_post(f"{ig_id()}/media", image_url=url, caption=caption)["id"])


def ig_carousel(urls: list[str], caption: str) -> str:
    children = [_post(f"{ig_id()}/media", image_url=u, is_carousel_item="true")["id"] for u in urls[:10]]
    for c in children:
        _wait_container(c)
    cid = _post(f"{ig_id()}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
    return _publish(cid)


def ig_reel(video_url: str, caption: str, cover_url: str | None = None) -> str:
    p = dict(media_type="REELS", video_url=video_url, caption=caption, share_to_feed="true")
    if cover_url:
        p["cover_url"] = cover_url
    return _publish(_post(f"{ig_id()}/media", **p)["id"])


def ig_story(image_url: str) -> str:
    return _publish(_post(f"{ig_id()}/media", media_type="STORIES", image_url=image_url)["id"])


def ig_recent_media(limit: int = 25) -> list[dict]:
    return _get(f"{ig_id()}/media", fields="id,caption,media_type,media_product_type,timestamp,permalink",
                limit=limit).get("data", [])


def ig_media_insights(mid: str) -> dict:
    out = {}
    for m in ("reach", "views", "likes", "comments", "shares", "saved", "total_interactions"):
        try:
            d = _get(f"{mid}/insights", metric=m).get("data", [])
            if d:
                out[m] = d[0]["values"][0]["value"]
        except ApiError:
            pass  # айрим метрикалар айрим тур учун йўқ
    return out


def ig_account_insights(since: int, until: int) -> dict:
    out = {}
    for m in ("reach", "views", "profile_views", "accounts_engaged", "total_interactions", "website_clicks"):
        try:
            d = _get(f"{ig_id()}/insights", metric=m, period="day", metric_type="total_value",
                     since=since, until=until).get("data", [])
            if d:
                out[m] = d[0].get("total_value", {}).get("value")
        except ApiError:
            pass
    try:
        out["followers"] = _get(ig_id(), fields="followers_count")["followers_count"]
    except ApiError:
        pass
    return out


def ig_comments(mid: str) -> list[dict]:
    return _get(f"{mid}/comments", fields="id,text,username,timestamp", limit=50).get("data", [])


def ig_reply(comment_id: str, text: str):
    return _post(f"{comment_id}/replies", message=text)


# ---------------- Facebook Page ----------------

def fb_photo(url: str, message: str) -> str:
    r = _post(f"{page_id()}/photos", url=url, message=message, published="true")
    return r.get("post_id") or r["id"]


def fb_story(url: str) -> str:
    """Facebook саҳифа story (расм)."""
    pid = _post(f"{page_id()}/photos", url=url, published="false")["id"]
    r = _post(f"{page_id()}/photo_stories", photo_id=pid)
    return r.get("post_id") or r.get("id") or pid


def fb_album(urls: list[str], message: str) -> str:
    """Бир нечта расмли Facebook пост (карусел ўрнига)."""
    import json as _json
    ids = [_post(f"{page_id()}/photos", url=u, published="false")["id"] for u in urls[:10]]
    attached = _json.dumps([{"media_fbid": i} for i in ids])
    return _post(f"{page_id()}/feed", message=message, attached_media=attached)["id"]


def fb_video(file_url: str, description: str, title: str = "") -> str:
    return _post(f"{page_id()}/videos", file_url=file_url, description=description, title=title)["id"]


def fb_recent_posts(limit: int = 20) -> list[dict]:
    return _get(f"{page_id()}/posts", fields="id,message,created_time,permalink_url", limit=limit).get("data", [])


def fb_post_stats(pid: str) -> dict:
    try:
        d = _get(pid, fields="shares,reactions.summary(total_count),comments.summary(total_count)")
        return {"shares": d.get("shares", {}).get("count", 0),
                "reactions": d.get("reactions", {}).get("summary", {}).get("total_count", 0),
                "comments": d.get("comments", {}).get("summary", {}).get("total_count", 0)}
    except ApiError:
        return {}


def fb_page_stats() -> dict:
    try:
        return _get(page_id(), fields="followers_count,fan_count")
    except ApiError:
        return {}


def fb_comments(pid: str) -> list[dict]:
    return _get(f"{pid}/comments", fields="id,message,from,created_time", limit=50).get("data", [])


def fb_reply(comment_id: str, text: str):
    return _post(f"{comment_id}/comments", message=text)


# ---------------- Direct (Messenger / Instagram DM) ----------------
# Талаб: токенда pages_messaging ва instagram_manage_messages рухсатлари. Жавоб фақат 24 соат ичида (RESPONSE).

def conversations(platform: str, limit: int = 20) -> list[dict]:
    """platform: messenger | instagram. Ҳар суҳбатдан охирги хабарлар."""
    return _get(f"{page_id()}/conversations", platform=platform, limit=limit,
                fields="id,updated_time,messages.limit(3){id,message,from,created_time}").get("data", [])


def send_dm(recipient_id: str, text: str):
    import json as _j
    return _post(f"{page_id()}/messages", recipient=_j.dumps({"id": recipient_id}),
                 message=_j.dumps({"text": text}), messaging_type="RESPONSE")
