"""Медиа хостинг: Instagram/Facebook API медиани оммавий URL орқали олади.
Бепул ечим — алоҳида PUBLIC репо (масалан mashhur-media) + GitHub Pages.
Барча кунлик файллар БИТТА commit билан юкланади (Git Data API), кейин Pages тайёр бўлишини кутамиз.
Эслатма: бу ерга фақат жойланадиган тайёр контент тушади (у барибир оммавий бўлади), бемор маълумоти — ҳеч қачон.
"""
from __future__ import annotations

import base64
import time
from pathlib import Path

import requests

from .core import ApiError, dry_run, env, http, log

API = "https://api.github.com"


def _cfg():
    repo, token = env("MEDIA_REPO"), env("MEDIA_REPO_TOKEN")
    if not (repo and token):
        raise ApiError("MEDIA_REPO / MEDIA_REPO_TOKEN созланмаган")
    return repo, {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}


def public_url(rel: str) -> str:
    repo = env("MEDIA_REPO", "owner/mashhur-media")
    owner, name = repo.split("/")
    base = env("MEDIA_BASE_URL", f"https://{owner}.github.io/{name}")
    return f"{base.rstrip('/')}/{rel}"


def upload(files: dict[str, Path], message: str) -> dict[str, str]:
    """files: {relative_path_in_repo: local_path} → {relative_path: public_url}"""
    urls = {rel: public_url(rel) for rel in files}
    if dry_run():
        return urls
    repo, h = _cfg()
    branch = env("MEDIA_BRANCH", "main")
    ref = http("GET", f"{API}/repos/{repo}/git/ref/heads/{branch}", headers=h)
    base_sha = ref["object"]["sha"]
    base_tree = http("GET", f"{API}/repos/{repo}/git/commits/{base_sha}", headers=h)["tree"]["sha"]
    tree = []
    for rel, path in files.items():
        blob = http("POST", f"{API}/repos/{repo}/git/blobs", headers=h,
                    json={"content": base64.b64encode(Path(path).read_bytes()).decode(), "encoding": "base64"})
        tree.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    new_tree = http("POST", f"{API}/repos/{repo}/git/trees", headers=h, json={"base_tree": base_tree, "tree": tree})
    commit = http("POST", f"{API}/repos/{repo}/git/commits", headers=h,
                  json={"message": message, "tree": new_tree["sha"], "parents": [base_sha]})
    http("PATCH", f"{API}/repos/{repo}/git/refs/heads/{branch}", headers=h, json={"sha": commit["sha"]})
    try:  # GITHUB_TOKEN билан қилинган commit Pages'ни ўзи қайта қурмаслиги мумкин — сўраймиз
        http("POST", f"{API}/repos/{repo}/pages/builds", headers=h, retries=1)
    except Exception as e:  # noqa: BLE001
        log.warning("pages build сўрови: %s", str(e)[:150])
    wait_live(list(urls.values()))
    return urls


def wait_live(urls: list[str], timeout: int = 600):
    """GitHub Pages янгиланишини кутиш (одатда 30–120 сония)."""
    pending, t0 = set(urls), time.time()
    while pending and time.time() - t0 < timeout:
        for u in list(pending):
            try:
                if requests.head(u, timeout=20, allow_redirects=True).status_code == 200:
                    pending.discard(u)
            except requests.RequestException:
                pass
        if pending:
            time.sleep(15)
    if pending:
        raise ApiError(f"Pages'да медиа {timeout}с ичида чиқмади: {list(pending)[:3]}")
    log.info("Медиа онлайн: %d файл", len(urls))
