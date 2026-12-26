"""Video Creator агенти: Reels / Shorts / TikTok (9:16, H.264, 30fps) — ffmpeg.

Икки режим:
  1) assets/inbox/ папкасида сиз ёзган хом видео бўлса — уни 9:16 га кесиб, бренд сарлавҳаси билан монтаж қилади
     (ҳафтада 1 марта 30–40 дақиқа ёзиб, бўлак-бўлак қилиб ташлаб қўйсангиз бўлди).
  2) Хом видео бўлмаса — бренд слайдларидан ҳаракатли видео (Ken Burns + ўтишлар) тайёрлайди.
Фон мусиқаси: assets/music/*.mp3 (лицензияси бор мусиқа қўйинг), бўлмаса — жимжит аудио йўлак.
"""
from __future__ import annotations

import random
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from . import design
from .core import BRAND, DATA, ROOT, log, read_json, write_json

FPS = 30
INBOX = ROOT / "assets" / "inbox"
MUSIC = ROOT / "assets" / "music"


def _run(cmd: list[str]):
    log.info("ffmpeg: %s", " ".join(cmd[:6]) + " …")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg хато: " + r.stderr[-1500:])


def _music() -> Path | None:
    tracks = sorted(MUSIC.glob("*.mp3")) if MUSIC.exists() else []
    return random.choice(tracks) if tracks else None


def _audio_args(duration: float) -> list[str]:
    m = _music()
    if m:
        return ["-stream_loop", "-1", "-i", str(m)]
    return ["-f", "lavfi", "-t", f"{duration:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _segments(slides: list[dict], hook: str | None, work: Path, base: str) -> list[tuple]:
    """Ҳар бир кадр учун (тўлиқ расм, фақат фон) жуфтлиги. Биринчи ва охирги кадр — шифокор сурати билан."""
    seq = ([{"title": hook, "text": ""}] if hook and (not slides or slides[0]["title"] != hook) else []) + slides
    n = len(seq)
    segs, first_photo = [], None
    for i, s in enumerate(seq):
        cta = "Консультацияга ёзилинг" if i == n - 1 else None
        f_full, f_bg = work / f"f{i:02d}.jpg", work / f"b{i:02d}.jpg"
        if i in (0, n - 1):
            ph = design.pick_photo(f"{base}-{i}", design.VERTICAL, exclude=first_photo)
            first_photo = first_photo or ph
            if ph:
                design.photo_card(s["title"], s.get("text", ""), design.VERTICAL, f_full, ph, cta=cta)
                design.photo_card("", "", design.VERTICAL, f_bg, ph)
                segs.append((f_full, f_bg))
                continue
        kw = dict(index=None if i == 0 else f"{i}/{n - 1}", variant="dark")
        design.card(s["title"], s.get("text", ""), design.VERTICAL, f_full, cta=cta, **kw)
        design.card("", "", design.VERTICAL, f_bg, **kw)
        ph = design.pick_photo(f"{base}-bg-{i}", design.VERTICAL)
        if ph:  # бордо фон остида шифокор суратининг юмшоқ, хира изи — премиум текстура
            from PIL import ImageFilter, ImageOps
            photo = ImageOps.fit(Image.open(ph).convert("RGB"), design.VERTICAL).filter(ImageFilter.GaussianBlur(18))
            base_bg = Image.open(f_bg).convert("RGB")
            from PIL import ImageEnhance
            photo = ImageEnhance.Brightness(ImageEnhance.Color(photo).enhance(0.5)).enhance(0.55)
            tex = Image.blend(base_bg, photo, 0.16)
            full = Image.open(f_full).convert("RGB")
            layer = _text_layer(full, base_bg)
            tex_full = tex.convert("RGBA")
            tex_full.alpha_composite(layer)
            tex.save(f_bg, quality=92)
            tex_full.convert("RGB").save(f_full, quality=92)
        segs.append((f_full, f_bg))
    # брендли якуний карта
    end_full, end_bg = work / "end.jpg", work / "end_bg.jpg"
    doc = BRAND["doctor"]
    design.card(doc["name_uz"], f"{doc['title_uz']}\nОбуна бўлинг · {doc['handle']}", design.VERTICAL, end_full,
                variant="dark", cta="Сақланг ва улашинг")
    design.card("", "", design.VERTICAL, end_bg, variant="dark")
    segs.append((end_full, end_bg))
    return segs


def _text_layer(full: Image.Image, bg: Image.Image) -> Image.Image:
    """Фондан фарқ қилган пикселлар (матн, тугма, ЭКГ) — алоҳида шаффоф қатлам."""
    from PIL import ImageChops, ImageFilter
    diff = ImageChops.difference(full, bg).convert("L").point(lambda v: 255 if v > 10 else 0)
    mask = diff.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1))
    layer = full.convert("RGBA")
    layer.putalpha(mask)
    return layer


def from_slides(slides: list[dict], out: Path, sec_per_slide: float = 3.5, hook: str | None = None) -> Path:
    """Премиум motion-видео: фон секин зум (Ken Burns), матн пастдан силлиқ чиқади, юқорида олтин прогресс чизиғи,
    кадрлар орасида юмшоқ ўтиш, охирида брендли карта, оригинал фон мусиқаси."""
    W, H = design.VERTICAL
    work = out.parent / (out.stem + "_frames")
    work.mkdir(parents=True, exist_ok=True)
    segs = _segments(slides, hook, work, str(out))
    durs = [sec_per_slide] * (len(segs) - 1) + [2.2]
    total = sum(durs)
    xf = 0.45
    gold = BRAND["style"]["colors"]["accent"]
    prepared = []
    for (ff, fb) in segs:
        full, bg = Image.open(ff).convert("RGB"), Image.open(fb).convert("RGB")
        big = bg.resize((int(W * 1.07), int(H * 1.07)), Image.LANCZOS)
        prepared.append((big, _text_layer(full, bg)))

    def frame(si: int, t: float, gt: float) -> Image.Image:
        big, txt = prepared[si]
        z = 1.0 + 0.06 * (t / durs[si]) if si % 2 == 0 else 1.06 - 0.06 * (t / durs[si])
        cw, ch = int(W * 1.07 / z), int(H * 1.07 / z)
        x0, y0 = (big.width - cw) // 2, (big.height - ch) // 2
        img = big.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR).convert("RGBA")
        k = _ease((t - 0.15) / 0.7)
        if k > 0:
            layer = txt if k >= 1 else Image.eval(txt.getchannel("A"), lambda a: int(a * k))
            if k < 1:
                tl = txt.copy()
                tl.putalpha(layer)
                layer = tl
            img.alpha_composite(layer, (0, int(70 * (1 - k))))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, int(W * gt / total), 7], fill=gold)
        return img.convert("RGB")

    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           *_audio_args(total),
           "-filter_complex", f"[1:a]atrim=0:{total:.2f},afade=t=in:d=0.8,afade=t=out:st={max(total - 1.8, 0):.2f}:d=1.8,"
                              f"volume=1.0[a]",
           "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    log.info("motion-видео: %d кадр, %.1f с", len(segs), total)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    gt = 0.0
    for si, d_ in enumerate(durs):
        nfr = int(round(d_ * FPS))
        for f in range(nfr):
            t = f / FPS
            img = frame(si, t, gt + t)
            if si + 1 < len(durs) and t > d_ - xf:  # юмшоқ ўтиш
                a = (t - (d_ - xf)) / xf
                img = Image.blend(img, frame(si + 1, 0.0, gt + t), _ease(a))
            proc.stdin.write(img.tobytes())
        gt += d_
    proc.stdin.close()
    err = proc.stderr.read().decode()[-1500:]
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg хато: " + err)
    shutil.rmtree(work, ignore_errors=True)
    return out


def _banner(text: str, path: Path) -> Path:
    W = 1080
    img = Image.new("RGBA", (W, 330), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 60, W - 40, 300], radius=36, fill=BRAND["style"]["colors"]["primary"] + "E6")
    f, lines = design._fit(d, text, BRAND["style"]["font_title"], 64, 36, W - 160, 3)
    y = 180 - len(lines) * f.size * 0.6
    for line in lines:
        d.text((W // 2, y), line, font=f, fill=BRAND["style"]["colors"]["light"], anchor="ma")
        y += f.size * 1.2
    img.save(path)
    return path


def next_raw_clip() -> Path | None:
    used_file = DATA / "used_clips.json"
    used = set(read_json(used_file, []))
    if not INBOX.exists():
        return None
    for p in sorted(INBOX.glob("*")):
        if p.suffix.lower() in (".mp4", ".mov", ".m4v") and p.name not in used:
            used.add(p.name)
            write_json(used_file, sorted(used))
            return p
    return None


def from_raw(clip: Path, out: Path, title: str, max_sec: int = 59) -> Path:
    banner = _banner(title, out.with_suffix(".banner.png"))
    vf = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30[b];"
          "[b][1:v]overlay=0:120:enable='lte(t,6)',format=yuv420p[v]")
    _run(["ffmpeg", "-y", "-i", str(clip), "-i", str(banner), "-t", str(max_sec),
          "-filter_complex", vf, "-map", "[v]", "-map", "0:a?",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "128k",
          "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-movflags", "+faststart", str(out)])
    banner.unlink(missing_ok=True)
    return out


VOICE = ROOT / "assets" / "voice"
VOICE_INBOX = DATA / "voice"          # Telegram ботга юборилган овозлар (workflow data/ ни сақлайди)
VOICE_EXT = (".mp3", ".m4a", ".ogg", ".oga", ".opus", ".wav", ".aac")


def voice_for(date: str) -> Path | None:
    """assets/voice/ ёки data/voice/ даги YYYY-MM-DD.<ext> — шифокорнинг шу кунги овози."""
    for d in (VOICE, VOICE_INBOX):
        if d.exists():
            for p in sorted(d.glob(f"{date}*")):
                if p.suffix.lower() in VOICE_EXT:
                    return p
    return None


def _duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def _ass_time(t: float) -> str:
    h, rem = divmod(max(t, 0), 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{sec:05.2f}"


def _subtitles(script: str, total: float, path: Path) -> Path | None:
    """Матнни гапларга бўлиб, узунлигига мутаносиб вақт билан .ass субтитр яратади (тахминий синхрон)."""
    import re as _re
    parts = [x.strip() for x in _re.split(r"(?<=[.!?…])\s+", design._clean(script)) if x.strip()]
    chunks = []
    for p in parts:  # узун гапларни 2 қаторли бўлакларга
        words, cur = p.split(), ""
        for w in words:
            if len(cur) + len(w) > 70:
                chunks.append(cur.strip()); cur = ""
            cur += " " + w
        if cur.strip():
            chunks.append(cur.strip())
    if not chunks:
        return None
    lead, tail = 0.3, 0.4
    usable = max(total - lead - tail, 1)
    weights = [max(len(c), 8) for c in chunks]
    W = sum(weights)
    c = BRAND["style"]["colors"]
    bgr = lambda h: "&H00" + h[5:7] + h[3:5] + h[1:3]  # noqa: E731
    lines = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV",
             f"Style: Sub,DejaVu Sans,52,{bgr('#FFFFFF')},{bgr(c['dark'])},&H80000000,1,3,6,0,2,80,80,300",
             "", "[Events]", "Format: Layer, Start, End, Style, Text"]
    t = lead
    for ch, w in zip(chunks, weights):
        d = usable * w / W
        txt = ch.replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(t + d)},Sub,{txt}")
        t += d
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def with_voice(silent: Path, voice: Path, script: str, out: Path) -> Path:
    """Слайд видеосига шифокор овози + (бўлса) жуда паст фон мусиқа + субтитр."""
    total = _duration(voice) + 0.6
    subs = _subtitles(script, total, out.with_suffix(".ass")) if script else None
    vf = f"subtitles={subs}" if subs else "null"
    m = _music()
    inputs = ["-i", str(silent), "-i", str(voice)] + (["-stream_loop", "-1", "-i", str(m)] if m else [])
    clean = "highpass=f=80,lowpass=f=12000,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5"  # шовқинни камайтириш
    amix = (f"[1:a]{clean},apad[v];[2:a]volume=0.22[m];[v][m]amix=inputs=2:duration=first:normalize=0[a]"
            if m else f"[1:a]{clean},apad[a]")
    _run(["ffmpeg", "-y", *inputs, "-filter_complex", f"[0:v]{vf}[vv];{amix}", "-map", "[vv]", "-map", "[a]",
          "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)])
    if subs:
        subs.unlink(missing_ok=True)
    return out


def qa(path: Path) -> list[str]:
    """Жойлашдан олдин сифат текшируви: формат, давомийлик, ўлчам ва — энг муҳими — овоз/мусиқа борлиги."""
    import json as _json
    import re as _re
    issues = []
    if not path.exists() or path.stat().st_size < 200_000:
        return ["файл йўқ ёки жуда кичик"]
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                         "-of", "json", str(path)], capture_output=True, text=True)
    j = _json.loads(pr.stdout or "{}")
    streams = j.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v or (v.get("width"), v.get("height")) != (1080, 1920):
        issues.append(f"видео ўлчами нотўғри: {v and (v.get('width'), v.get('height'))}")
    dur = float(j.get("format", {}).get("duration", 0))
    if not 10 <= dur <= 90:
        issues.append(f"давомийлик {dur:.1f} с (10–90 бўлиши керак)")
    if not any(s.get("codec_type") == "audio" for s in streams):
        issues.append("аудио йўлак йўқ")
    else:
        vd = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "highpass=f=150,volumedetect",
                             "-f", "null", "-"], capture_output=True, text=True).stderr
        m = _re.search(r"mean_volume: (-?[\d.]+) dB", vd)
        mean = float(m.group(1)) if m else -99
        if mean < -30:  # телефон динамигида эшитиладиган полосада
            issues.append(f"мусиқа/овоз эшитилмайди (телефон полосасида {mean:.0f} dB)")
    return issues


def make(spec: dict, out: Path, pace: float = 3.5, raw: Path | None = None,
         voice: Path | None = None, script: str = "") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    if raw:
        return from_raw(raw, out, spec.get("hook") or spec["slides"][0]["title"])
    if BRAND["style"].get("video_style", "sticker") == "sticker":
        # Стикер услуби: фонсиз шифокор сурати, ҳар слайдда янги фон, сариқ ёрлиқлар ва сўзма-сўз субтитр
        from . import sticker
        try:
            return sticker.render(spec["slides"], out, voice=voice, script=script if voice else "",
                                  music=_music(), hook=spec.get("hook"), sec_per_slide=pace)
        except Exception as e:  # noqa: BLE001 — эски услубга қайтамиз, видео барибир чиқади
            log.error("Стикер-видео ишламади (%s) — классик услубда тайёрланади", e)
    if voice:
        n = len(spec["slides"]) + (1 if spec.get("hook") and spec["slides"][0]["title"] != spec.get("hook") else 0)
        dur = _duration(voice) + 0.6
        per = max(2.5, (dur + (n - 1) * 0.5) / max(n, 1))  # слайдлар овоз узунлигига тенг тақсимланади
        silent = from_slides(spec["slides"], out.with_name(out.stem + "_silent.mp4"), per, spec.get("hook"))
        res = with_voice(silent, voice, script, out)
        silent.unlink(missing_ok=True)
        return res
    return from_slides(spec["slides"], out, pace, spec.get("hook"))
