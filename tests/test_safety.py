from agency import safety


def test_forbidden_claims_held():
    assert safety.rule_check("Гипертонияни 100% кафолат билан даволаймиз")
    assert safety.rule_check("Лучший кардиолог Ташкента")
    assert safety.rule_check("Принимайте 5 мг утром")


def test_clean_text_passes():
    assert not safety.rule_check("Уйда босимни 2 марта, 1 дақиқа оралиқ билан ўлчанг. Маълумот танишув учун.")


def test_package_review_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(safety, "DATA", tmp_path)  # тест реал data/ папкасига ёзмасин
    from agency.sample import SAMPLE_PACKAGE
    import copy
    pkg = copy.deepcopy(SAMPLE_PACKAGE); pkg["date"] = "2000-01-01"
    pkg["tiktok"]["caption"] = "Бу дори босимни бутунлай тузалтиради, 100%!"
    out = safety.review(pkg)
    assert "tiktok" in out["_held"]
    assert "instagram.reels" not in out["_held"]


def test_clinic_phones_allowed_other_phones_held():
    assert not safety.rule_check("Ёзилиш: +998 97 492 00 88")
    assert not safety.rule_check("Ёзилиш: +998884270088")
    assert safety.rule_check("Қўнғироқ: +998 90 123 45 67")


def test_offline_replies():
    from agency import team
    assert team.offline_reply("Кўкрагимда кучли оғриқ бор")["urgent"]
    r = team.offline_reply("Қабулга қандай ёзилсам бўлади?")
    assert r["lead"] and "88 427 00 88" in r["reply"]
    assert "Запись" in team.offline_reply("Сколько стоит консультация?")["reply"]
    assert team.offline_reply("Зўр видео экан")["reply"] == ""
    assert not safety.rule_check(team.offline_reply("нарх қанча?")["reply"])


def test_library_files_valid():
    import json, pathlib
    from agency import safety as s
    lib = pathlib.Path(__file__).resolve().parent.parent / "library"
    for f in sorted(lib.glob("*.json")):
        pkg = json.loads(f.read_text(encoding="utf-8"))
        if pkg.get("version") == 2:
            _check_v2(f.name, pkg)
            continue
        for k in ("instagram", "youtube", "tiktok", "facebook", "telegram"):
            assert k in pkg, f"{f.name}: {k} йўқ"
        for path in s.ITEMS:
            item = s.get_item(pkg, path)
            if item is not None:
                assert not s.rule_check(s._texts(item)), f"{f.name} {path}: {s.rule_check(s._texts(item))}"


def _check_v2(name, v):
    from agency import safety as s, team
    for k in ("video", "youtube", "instagram", "tiktok", "facebook", "telegram", "sources"):
        assert k in v, f"{name}: {k} йўқ"
    vid = v["video"]
    words = len(vid["script_uz"].split())
    assert 80 <= words <= 190, f"{name}: script {words} сўз"
    assert 5 <= len(vid["slides"]) <= 8, f"{name}: slides {len(vid['slides'])}"
    assert len(v["youtube"]["title"]) <= 100, f"{name}: yt title"
    assert len(v["tiktok"]["caption"]) <= 150, f"{name}: tiktok caption {len(v['tiktok']['caption'])}"
    assert v["sources"] and all(x.get("source") for x in v["sources"]), f"{name}: sources"
    assert v.get("carousel"), f"{name}: carousel йўқ (ҳар куни керак)"
    assert 5 <= len(v["carousel"]["slides"]) <= 10, f"{name}: carousel slides"
    mp = v.get("morning_post")
    assert mp and mp.get("title") and mp.get("caption_uz"), f"{name}: morning_post"
    assert len(mp["title"].split()) <= 8, f"{name}: morning_post title узун"
    st = v.get("stories") or []
    assert len(st) == 3 and all(x.get("title") for x in st), f"{name}: 3 та story керак"
    body = {k: x for k, x in v.items() if k != "sources"}
    issues = s.rule_check(s._texts(body))
    assert not issues, f"{name}: {issues}"
    pkg = team.from_v2(v)
    assert pkg["instagram"]["reels"]["slides"]
