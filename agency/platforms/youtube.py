"""YouTube AI — YouTube Data API v3 (расмий). OAuth refresh token орқали.
Эслатма: Google аудитидан ўтмаган лойиҳада юкланган видео автоматик «private» бўлади —
YT_PRIVACY=public аудитдан кейин ишлайди (Google Cloud → OAuth consent screen → Verification)."""
from __future__ import annotations

import json
from pathlib import Path

import requests

from ..core import ApiError, dry_run, env, http, log

_token_cache: dict = {}


def _access_token() -> str:
    if "t" in _token_cache:
        return _token_cache["t"]
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        if not env(k):
            raise ApiError(f"{k} йўқ")
    r = http("POST", "https://oauth2.googleapis.com/token", data={
        "client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
        "refresh_token": env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
    _token_cache["t"] = r["access_token"]
    return r["access_token"]


def _h():
    return {"Authorization": f"Bearer {_access_token()}"}


def _yt_safe(t: str) -> str:
    """YouTube сарлавҳа/тавсиф/тегларда < ва > белгиларини қабул қилмайди."""
    return str(t).replace("<", "‹").replace(">", "›")


def upload(path: Path, title: str, description: str, tags: list[str], shorts: bool = True) -> str:
    title, description, tags = _yt_safe(title), _yt_safe(description), [_yt_safe(t) for t in tags]
    title = title if (not shorts or "#shorts" in title.lower()) else (title[:88] + " #Shorts")
    meta = {
        "snippet": {"title": title[:100], "description": description[:4900], "tags": tags[:30],
                    "categoryId": "26", "defaultLanguage": "uz", "defaultAudioLanguage": "uz"},
        "status": {"privacyStatus": env("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": False},
    }
    if dry_run():
        log.info("[DRY] YouTube upload %s «%s»", path.name, title)
        return "dry"
    init = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={**_h(), "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(path.stat().st_size)},
        data=json.dumps(meta), timeout=60)
    if init.status_code >= 400:
        raise ApiError(f"YouTube init {init.status_code}: {init.text[:400]}")
    r = requests.put(init.headers["Location"], data=path.read_bytes(),
                     headers={**_h(), "Content-Type": "video/mp4"}, timeout=900)
    if r.status_code >= 400:
        raise ApiError(f"YouTube upload {r.status_code}: {r.text[:400]}")
    return r.json()["id"]


def channel_stats() -> dict:
    d = http("GET", "https://www.googleapis.com/youtube/v3/channels",
             params={"part": "statistics", "mine": "true"}, headers=_h())
    return d["items"][0]["statistics"] if d.get("items") else {}


def recent_videos(limit: int = 20) -> list[dict]:
    ch = http("GET", "https://www.googleapis.com/youtube/v3/channels",
              params={"part": "contentDetails", "mine": "true"}, headers=_h())
    uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = http("GET", "https://www.googleapis.com/youtube/v3/playlistItems",
              params={"part": "contentDetails", "playlistId": uploads, "maxResults": limit}, headers=_h())
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    if not ids:
        return []
    v = http("GET", "https://www.googleapis.com/youtube/v3/videos",
             params={"part": "snippet,statistics", "id": ",".join(ids)}, headers=_h())
    return v.get("items", [])


def comment_threads(video_id: str) -> list[dict]:
    d = http("GET", "https://www.googleapis.com/youtube/v3/commentThreads",
             params={"part": "snippet", "videoId": video_id, "maxResults": 50, "order": "time"}, headers=_h())
    return d.get("items", [])


def reply(parent_id: str, text: str):
    if dry_run():
        return {"id": "dry"}
    return http("POST", "https://www.googleapis.com/youtube/v3/comments", params={"part": "snippet"},
                headers=_h(), json={"snippet": {"parentId": parent_id, "textOriginal": text}})


def set_public(video_id: str) -> dict:
    """Видеони «public» қилишга уриниш. Аудитдан ўтмаган лойиҳада YouTube буни рад этиши мумкин."""
    v = http("GET", "https://www.googleapis.com/youtube/v3/videos",
             params={"part": "status", "id": video_id}, headers=_h())
    items = v.get("items", [])
    if not items:
        return {"id": video_id, "error": "not found"}
    status = items[0]["status"]
    before = status.get("privacyStatus")
    r = requests.put("https://www.googleapis.com/youtube/v3/videos?part=status",
                     headers={**_h(), "Content-Type": "application/json"},
                     json={"id": video_id, "status": {**{k: status[k] for k in ("embeddable", "license", "publicStatsViewable",
                                                                                "selfDeclaredMadeForKids") if k in status},
                                                       "privacyStatus": "public"}}, timeout=60)
    return {"id": video_id, "before": before, "http": r.status_code,
            "after": (r.json().get("status", {}) if r.ok else r.text[:300]).get("privacyStatus") if r.ok else r.text[:400]}
