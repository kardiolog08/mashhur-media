"""TikTok AI — TikTok Content Posting API (Direct Post, расмий).
Талаб: developers.tiktok.com да App, «Content Posting API» маҳсулоти, video.publish scope.
Аудитдан олдин фақат SELF_ONLY (шахсий) жойлаш мумкин — TIKTOK_PRIVACY=SELF_ONLY қолдиринг.
Аудитдан кейин: TIKTOK_PRIVACY=PUBLIC_TO_EVERYONE."""
from __future__ import annotations

import math
import subprocess
import time
from pathlib import Path

import requests

from ..core import ApiError, dry_run, env, http, log

API = "https://open.tiktokapis.com/v2"
CHUNK = 10_000_000


def _access_token() -> str:
    for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"):
        if not env(k):
            raise ApiError(f"{k} йўқ")
    r = http("POST", f"{API}/oauth/token/", headers={"Content-Type": "application/x-www-form-urlencoded"}, data={
        "client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"),
        "grant_type": "refresh_token", "refresh_token": env("TIKTOK_REFRESH_TOKEN")})
    if "access_token" not in r:
        raise ApiError(f"TikTok token: {r}")
    new_rt = r.get("refresh_token")
    if new_rt and new_rt != env("TIKTOK_REFRESH_TOKEN") and env("GH_SECRETS_TOKEN"):
        # refresh token янгиланса — GitHub Secret'ни автоматик янгилаймиз
        _save_secret("TIKTOK_REFRESH_TOKEN", new_rt)
    return r["access_token"]


REDIRECT_URI = "https://kardiolog08.github.io/mashhur-media/tiktok-callback.html"
SCOPES = "user.info.basic,user.info.stats,video.publish,video.upload,video.list"


def _save_secret(name: str, value: str) -> None:
    """GitHub Secret'га ёзиш (GH_SECRETS_TOKEN — Secrets: Read and write ҳуқуқли PAT). Қиймат логга чиқмайди."""
    import os
    r = subprocess.run(["gh", "secret", "set", name, "--repo", os.environ.get("GITHUB_REPOSITORY", ""), "--body", value],
                       env={"GH_TOKEN": env("GH_SECRETS_TOKEN"), "PATH": "/usr/bin:/usr/local/bin:/bin",
                            "HOME": os.environ.get("HOME", "/tmp")}, capture_output=True, text=True)
    if r.returncode != 0:
        raise ApiError(f"{name} сақланмади: {r.stderr[-300:]}")


def exchange_code(code_b64: str) -> dict:
    """tiktok-callback.html берган (base64) кодни refresh token'га алмаштириб, GitHub Secret'га сақлайди."""
    import base64
    if not env("GH_SECRETS_TOKEN"):
        raise ApiError("GH_SECRETS_TOKEN йўқ — аввал уни GitHub Secrets'га қўшинг")
    code = base64.urlsafe_b64decode(code_b64 + "=" * (-len(code_b64) % 4)).decode()
    r = http("POST", f"{API}/oauth/token/", headers={"Content-Type": "application/x-www-form-urlencoded"}, data={
        "client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"), "code": code,
        "grant_type": "authorization_code", "redirect_uri": REDIRECT_URI})
    if "refresh_token" not in r:
        raise ApiError(f"TikTok code exchange: { {k: v for k, v in r.items() if 'token' not in k} }")
    _save_secret("TIKTOK_REFRESH_TOKEN", r["refresh_token"])
    info = {"scope": r.get("scope"), "refresh_expires_in_days": int(r.get("refresh_expires_in", 0)) // 86400}
    log.info("TikTok уланди ✅ %s", info)
    return info


def upload(path: Path, caption: str) -> str:
    """Direct Post; ilova tasdiqlanmagan bo'lsa (ochiq akkauntga ruxsat yo'q) — qoralama (inbox) sifatida yuboradi."""
    if dry_run():
        log.info("[DRY] TikTok upload %s", path.name)
        return "dry"
    if env("TIKTOK_MODE", "auto") != "inbox":
        try:
            return _direct_post(path, caption)
        except ApiError as e:
            if "unaudited_client" not in str(e):
                raise
            log.warning("TikTok: ilova tasdiqlanmagan — video qoralama (inbox) sifatida yuboriladi")
    return _inbox_upload(path)


def _chunks(size: int):
    chunk = size if size < CHUNK else CHUNK
    n = max(1, math.floor(size / chunk))
    return chunk, n


def _put_chunks(url: str, path: Path, size: int, chunk: int, n: int):
    raw = path.read_bytes()
    for i in range(n):
        start = i * chunk
        end = size - 1 if i == n - 1 else start + chunk - 1
        r = requests.put(url, data=raw[start:end + 1], timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(end - start + 1),
            "Content-Range": f"bytes {start}-{end}/{size}"})
        if r.status_code >= 400:
            raise ApiError(f"TikTok chunk {i}: {r.status_code} {r.text[:300]}")


def _inbox_upload(path: Path) -> str:
    """Upload to TikTok (video.upload): video egasining TikTok ilovasiga qoralama bo'lib tushadi, u «Post» bosadi."""
    tok = _access_token()
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"}
    size = path.stat().st_size
    chunk, n = _chunks(size)
    data = http("POST", f"{API}/post/publish/inbox/video/init/", headers=h, json={
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": n}})["data"]
    _put_chunks(data["upload_url"], path, size, chunk, n)
    return "inbox:" + data["publish_id"]


def _direct_post(path: Path, caption: str) -> str:
    tok = _access_token()
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"}
    size = path.stat().st_size
    chunk = size if size < CHUNK else CHUNK
    n = max(1, math.floor(size / chunk))
    init = http("POST", f"{API}/post/publish/video/init/", headers=h, json={
        "post_info": {"title": caption[:2200], "privacy_level": env("TIKTOK_PRIVACY", "SELF_ONLY"),
                      "disable_duet": False, "disable_comment": False, "disable_stitch": False,
                      "is_aigc": False, "brand_content_toggle": False, "brand_organic_toggle": True},
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": n}})
    data = init["data"]
    url, pid = data["upload_url"], data["publish_id"]
    raw = path.read_bytes()
    for i in range(n):
        start = i * chunk
        end = size - 1 if i == n - 1 else start + chunk - 1
        r = requests.put(url, data=raw[start:end + 1], timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(end - start + 1),
            "Content-Range": f"bytes {start}-{end}/{size}"})
        if r.status_code >= 400:
            raise ApiError(f"TikTok chunk {i}: {r.status_code} {r.text[:300]}")
    # статус
    for _ in range(40):
        st = http("POST", f"{API}/post/publish/status/fetch/", headers=h, json={"publish_id": pid})["data"]
        if st.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            return pid
        if st.get("status") == "FAILED":
            raise ApiError(f"TikTok FAILED: {st.get('fail_reason')}")
        time.sleep(15)
    return pid


def user_stats() -> dict:
    tok = _access_token()
    d = http("GET", f"{API}/user/info/", headers={"Authorization": f"Bearer {tok}"},
             params={"fields": "follower_count,likes_count,video_count"})
    return d.get("data", {}).get("user", {})


def recent_videos() -> list[dict]:
    tok = _access_token()
    d = http("POST", f"{API}/video/list/", headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
             params={"fields": "id,title,create_time,view_count,like_count,comment_count,share_count"},
             json={"max_count": 20})
    return d.get("data", {}).get("videos", [])
