"""«Стикер» услубидаги видео (Reels / Shorts / TikTok, 1080×1920).

Намуна: шифокор сурати фондан қирқиб олинган, атрофида оқ «стикер» чегара; орқадаги фон ҳар слайдда
алмашади; юқорида сариқ ва оқ ёрлиқлар (слайд сарлавҳаси/матни); пастда овоз билан бирга сўзма-сўз
чиқадиган оқ қатор ва катта сариқ калит сўз.

Фон манбаи (тартиб бўйича):
  1) GEMINI_API_KEY бўлса — слайд мавзусига мос иллюстрация (data/bg_cache/ да сақланади, қайта пул сарфланмайди);
  2) assets/backgrounds/*.jpg — клиника суратларидан тайёрланган хира фонлар ёки ўзингиз қўйган расмлар.
Шифокор суратлари: assets/cutouts/*.png (фонсиз). Янги сурат assets/photos/ га қўшилса ва rembg ўрнатилган
бўлса — автоматик қирқилади.
"""
from __future__ import annotations

import base64
import hashlib
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .core import DATA, ROOT, env, http, log

W, H = 1080, 1920
FPS = 30
FONT = ROOT / "assets" / "fonts" / "Montserrat.ttf"
CUTOUTS = ROOT / "assets" / "cutouts"
PHOTOS = ROOT / "assets" / "photos"
BACKGROUNDS = ROOT / "assets" / "backgrounds"
BG_CACHE = DATA / "bg_cache"

YELLOW = (255, 214, 0)
INK = (20, 20, 22)
WHITE = (255, 255, 255)

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]+")


def _clean(t: str) -> str:
    return re.sub(r"\s{2,}", " ", _EMOJI.sub("", str(t or ""))).strip()


def _font(size: int, weight: str = "ExtraBold"):
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:  # noqa: BLE001
        pass
    return f


def _ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


# ---------------------------------------------------------------- шифокор сурати (cutout)

def _ensure_cutouts() -> list[Path]:
    CUTOUTS.mkdir(parents=True, exist_ok=True)
    have = {p.stem for p in CUTOUTS.glob("*.png")}
    new = [p for p in sorted(PHOTOS.glob("*")) if p.suffix.lower() in (".jpg", ".jpeg", ".png")
           and p.stem.split("_2026")[0] not in have and p.stem not in have]
    if new:
        try:
            from rembg import new_session, remove
            s = new_session("isnet-general-use")
            for p in new:
                remove(Image.open(p).convert("RGB"), session=s, post_process_mask=True).save(CUTOUTS / f"{p.stem}.png")
                log.info("cutout: %s", p.name)
        except Exception as e:  # noqa: BLE001
            log.warning("Янги суратлар қирқилмади (rembg йўқ?): %s", e)
    return sorted(CUTOUTS.glob("*.png"))


def _sticker(cut: Image.Image, target_h: int, max_w: int) -> Image.Image:
    """Фонсиз суратга оқ чегара ва юмшоқ соя қўшади."""
    cut = cut.crop(cut.getbbox())
    k = min(target_h / cut.height, max_w / cut.width)
    cut = cut.resize((int(cut.width * k), int(cut.height * k)), Image.LANCZOS)
    pad = 30
    a = Image.new("L", (cut.width + 2 * pad, cut.height + 2 * pad), 0)
    a.paste(cut.getchannel("A"), (pad, pad))
    a = a.point(lambda v: 255 if v > 90 else 0)
    border = a.filter(ImageFilter.MaxFilter(17)).filter(ImageFilter.GaussianBlur(1.2))
    shadow = border.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.45))
    out = Image.new("RGBA", a.size, (0, 0, 0, 0))
    out.paste((0, 0, 0, 255), (6, 10), shadow)
    out.paste((255, 255, 255, 255), (0, 0), border)
    out.alpha_composite(cut, (pad, pad))
    return out


# ---------------------------------------------------------------- фон

def _ai_background(title: str, text: str) -> Path | None:
    key = env("GEMINI_API_KEY")
    if not key or env("BG_AI", "1") == "0":
        return None
    prompt = (f"Vertical 9:16 semi-realistic digital illustration, warm natural light, detailed and calm, "
              f"an empty interior scene in Uzbekistan that visually supports this topic of a cardiologist's "
              f"short video: «{_clean(title)}» — {_clean(text)}. The lower middle of the frame stays fairly "
              f"open because a person will be placed there. No people, no faces, no text, no letters, no logos.")
    h = hashlib.sha1(prompt.encode()).hexdigest()[:16]
    BG_CACHE.mkdir(parents=True, exist_ok=True)
    cached = BG_CACHE / f"{h}.jpg"
    if cached.exists():
        return cached
    model = env("BG_IMAGE_MODEL", "gemini-2.5-flash-image")
    try:
        d = http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                 retries=1, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                 json={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "9:16"}}},
                 timeout=120)
        for p in d["candidates"][0]["content"]["parts"]:
            if "inlineData" in p:
                raw = cached.with_suffix(".tmp")
                raw.write_bytes(base64.b64decode(p["inlineData"]["data"]))
                Image.open(raw).convert("RGB").save(cached, quality=90)
                raw.unlink(missing_ok=True)
                return cached
        log.warning("AI фон: расм қайтмади")
    except Exception as e:  # noqa: BLE001
        log.warning("AI фон ишламади (%s) — тайёр фонлар ишлатилади", str(e)[:200])
    return None


def _fit_cover(img: Image.Image, size=(W, H)) -> Image.Image:
    k = max(size[0] / img.width, size[1] / img.height)
    img = img.resize((int(img.width * k + 0.5), int(img.height * k + 0.5)), Image.LANCZOS)
    x, y = (img.width - size[0]) // 2, (img.height - size[1]) // 2
    return img.crop((x, y, x + size[0], y + size[1]))


# ---------------------------------------------------------------- ёрлиқлар ва субтитр

def _wrap(d, text, f, width):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _chip(text: str, fill, size: int = 50, max_w: int = 960) -> Image.Image:
    text = _clean(text).upper()
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    while True:
        f = _font(size)
        lines = _wrap(d, text, f, max_w - 64)
        if len(lines) <= 2 or size <= 34:
            break
        size -= 4
    lines = lines[:2]
    lh = int(size * 1.18)
    tw = max(d.textlength(ln, font=f) for ln in lines)
    w, h = int(tw + 64), lh * len(lines) + 34
    img = Image.new("RGBA", (w + 16, h + 16), (0, 0, 0, 0))
    dd = ImageDraw.Draw(img)
    dd.rounded_rectangle([6, 10, w + 6, h + 10], radius=18, fill=(0, 0, 0, 110))
    dd.rounded_rectangle([0, 0, w, h], radius=18, fill=fill, outline=INK, width=5)
    y = 17 + lh // 2
    for ln in lines:
        dd.text((w // 2, y), ln, font=f, fill=INK, anchor="mm")
        y += lh
    return img


def _outlined(text: str, size: int, fill, stroke: int, max_w: int = 1000) -> Image.Image:
    text = _clean(text).upper()
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    f = _font(size, "Black")
    while d.textlength(text, font=f) > max_w and size > 40:
        size -= 6
        f = _font(size, "Black")
    tw = int(d.textlength(text, font=f))
    img = Image.new("RGBA", (tw + 4 * stroke + 20, int(size * 1.5) + 4 * stroke), (0, 0, 0, 0))
    dd = ImageDraw.Draw(img)
    dd.text((img.width // 2 + 4, img.height // 2 + 6), text, font=f, fill=(0, 0, 0, 160), anchor="mm",
            stroke_width=stroke, stroke_fill=(0, 0, 0, 160))
    dd.text((img.width // 2, img.height // 2), text, font=f, fill=fill, anchor="mm",
            stroke_width=stroke, stroke_fill=INK)
    return img


# ---------------------------------------------------------------- вақт: овоздаги сўзлар

def _speech_spans(audio: Path, total: float) -> list[tuple[float, float]]:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(audio), "-af", "silencedetect=n=-32dB:d=0.28",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r)]
    spans, t = [], 0.0
    for s, e in zip(starts, ends + [total] * (len(starts) - len(ends))):
        if s - t > 0.05:
            spans.append((t, s))
        t = e
    if total - t > 0.05:
        spans.append((t, total))
    return spans or [(0.0, total)]


def word_times(script: str, audio: Path | None, total: float) -> list[tuple[str, float, float]]:
    """Ҳар бир сўз учун (сўз, бошланиш, тугаш). Овоздаги жимлик жойлари ҳисобга олинади: сўзлар фақат
    гапирилаётган вақтга, ҳарфлар сонига мутаносиб тақсимланади — оддий тенг бўлишдан анча аниқ."""
    words = []
    for w in _clean(script).split():  # ёлғиз тире/белгиларни олдинги сўзга қўшамиз
        if not re.search(r"\w", w) and words:
            words[-1] += " " + w if w not in "—–-" else ""
        elif re.search(r"\w", w):
            words.append(w)
    if not words:
        return []
    spans = _speech_spans(audio, total) if audio else [(0.3, total - 0.3)]
    speech = sum(b - a for a, b in spans)
    weights = [len(w) + 2 + (6 if w[-1] in ".!?…" else 2 if w[-1] in ",;:—" else 0) for w in words]
    scale = speech / sum(weights)

    def real(st: float) -> float:
        for a, b in spans:
            if st <= b - a:
                return a + st
            st -= b - a
        return spans[-1][1]

    out, acc = [], 0.0
    for w, k in zip(words, weights):
        a = real(acc)
        acc += k * scale
        out.append((w, a, real(acc - 1e-6)))
    return out


def _groups(words, prefer: set[str] | None = None):
    """Субтитр бўлаклари: 2–4 сўз, гап охирида узилади. Ҳар бўлакдан энг узун сўз — сариқ калит сўз."""
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 4 or w[0][-1] in ".!?…,:;" and len(cur) >= 2 or w[0][-1] in ".!?…":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    res = []
    for g in groups:
        def score(i):
            w = re.sub(r"[^\w\-–]", "", g[i][0]).lower()
            return (bool(re.search(r"\d", w)) * 20 + (w in (prefer or set())) * 10 + len(w))
        key = max(range(len(g)), key=score)
        res.append((g, key))
    return res


# ---------------------------------------------------------------- асосий рендер

def render(slides: list[dict], out: Path, voice: Path | None = None, script: str = "", music: Path | None = None,
           hook: str | None = None, sec_per_slide: float = 3.5) -> Path:
    seq = ([{"title": hook, "text": ""}] if hook and (not slides or _clean(slides[0]["title"]) != _clean(hook)) else []) \
        + list(slides)
    n = len(seq)
    if voice:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice)],
                           capture_output=True, text=True)
        total = float(r.stdout.strip() or 0) + 0.6
    else:
        total = n * sec_per_slide
    if not script:
        script = " ".join(f"{_clean(s['title'])}. {_clean(s.get('text', ''))}" for s in seq)
    words = word_times(script, voice, total)
    prefer = {re.sub(r"[^\w\-–]", "", w).lower() for s in seq
              for w in _clean(f"{s['title']} {s.get('text', '')}").split() if len(w) > 3}
    groups = _groups(words, prefer)

    # слайд чегаралари — гап бошланишига яқинлаштирилган
    starts = [0.0]
    sent_starts = [w[1] for i, w in enumerate(words) if i == 0 or words[i - 1][0][-1] in ".!?…"]
    for i in range(1, n):
        ideal = total * i / n
        near = min(sent_starts, key=lambda t: abs(t - ideal)) if sent_starts else ideal
        starts.append(near if abs(near - ideal) < total / n * 0.45 and near > starts[-1] + 1.5 else ideal)
    ends = starts[1:] + [total]

    # ресурслар
    rnd = random.Random(str(out))
    cuts = _ensure_cutouts()
    bgs = sorted(p for p in BACKGROUNDS.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    rnd.shuffle(cuts)
    rnd.shuffle(bgs)
    prepared = []
    for i, s in enumerate(seq):
        bg_path = _ai_background(s["title"], s.get("text", "")) or (bgs[i % len(bgs)] if bgs else None)
        bg = _fit_cover(Image.open(bg_path).convert("RGB"), (int(W * 1.08), int(H * 1.08))) if bg_path \
            else Image.new("RGB", (int(W * 1.08), int(H * 1.08)), (225, 228, 230))
        person = None
        if cuts:
            c = Image.open(cuts[i % len(cuts)]).convert("RGBA")
            person = _sticker(c, int(H * 0.62), int(W * 1.12))
        chips = [_chip(s["title"], YELLOW, 62)]
        if _clean(s.get("text", "")) and len(_clean(s["text"])) <= 60:
            chips.append(_chip(s["text"], WHITE, 46))
        prepared.append((bg, person, chips))

    cap_cache: dict = {}

    def caption_layers(gi: int, t: float):
        g, key = groups[gi]
        shown = [w for w in g if w[1] <= t] or g[:1]
        small_txt = " ".join(w[0] for w in shown)
        k = ("s", gi, len(shown))
        if k not in cap_cache:
            cap_cache[k] = _outlined(small_txt, 46, WHITE, 5, 980)
        big = None
        if g[key][1] <= t and len(re.sub(r"\W", "", g[key][0])) >= 4:
            kb = ("b", gi)
            if kb not in cap_cache:
                cap_cache[kb] = _outlined(re.sub(r"[^\w\-–']", "", g[key][0]) or g[key][0], 104, YELLOW, 9, 1020)
            big = (cap_cache[kb], t - g[key][1])
        return cap_cache[k], big

    def frame(t: float) -> Image.Image:
        si = max(i for i in range(n) if starts[i] <= t + 1e-6)
        lt, dur = t - starts[si], ends[si] - starts[si]
        bg, person, chips = prepared[si]
        z = 1.0 + 0.06 * (lt / dur) if si % 2 == 0 else 1.06 - 0.06 * (lt / dur)
        cw, ch = int(bg.width / 1.08 / z * 1.0), int(bg.height / 1.08 / z)
        cw, ch = min(cw, bg.width), min(ch, bg.height)
        x0, y0 = (bg.width - cw) // 2, (bg.height - ch) // 2
        img = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR).convert("RGBA")
        # шифокор — «сакраб» чиқади ва секин нафас олгандек
        if person is not None:
            k = _ease_out_back(lt / 0.45)
            sc = max(0.05, 0.82 + 0.18 * k) * (1 + 0.012 * __import__("math").sin(lt * 2.2))
            pw, ph = int(person.width * sc), int(person.height * sc)
            p = person.resize((pw, ph), Image.BILINEAR)
            img.alpha_composite(p, ((W - pw) // 2, H - ph + 40))
        # ёрлиқлар
        y = 150
        for j, c in enumerate(chips):
            k = _ease_out_back((lt - 0.08 - 0.18 * j) / 0.4)
            if k > 0.02:
                cc = c.resize((max(1, int(c.width * k)), max(1, int(c.height * k))), Image.BILINEAR) if k < 0.999 else c
                img.alpha_composite(cc, ((W - cc.width) // 2, y + (c.height - cc.height) // 2))
            y += c.height + 14
        # субтитр
        gi = None
        for i, (g, _) in enumerate(groups):
            if g[0][1] <= t <= (groups[i + 1][0][0][1] if i + 1 < len(groups) else total):
                gi = i
        if gi is not None and t < total - 0.3:
            small, big = caption_layers(gi, t)
            img.alpha_composite(small, ((W - small.width) // 2, 1390 - small.height // 2))
            if big:
                b, age = big
                k = min(1.0, age / 0.18)
                if k < 1:
                    bb = b.copy()
                    bb.putalpha(bb.getchannel("A").point(lambda v: int(v * k)))
                    b = bb
                img.alpha_composite(b, ((W - b.width) // 2, 1500 - b.height // 2))
        return img.convert("RGB")

    # аудио
    inputs, amap = [], []
    if voice:
        inputs += ["-i", str(voice)]
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
    if voice and music:
        af = ("[1:a]highpass=f=80,lowpass=f=12000,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5,apad[v];"
              "[2:a]volume=0.20[m];[v][m]amix=inputs=2:duration=first:normalize=0[a]")
    elif voice:
        af = "[1:a]highpass=f=80,lowpass=f=12000,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5,apad[a]"
    elif music:
        af = f"[1:a]afade=t=in:d=0.8,afade=t=out:st={max(total - 1.8, 0):.2f}:d=1.8[a]"
    else:
        inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        af = "[1:a]anull[a]"
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           *inputs, "-filter_complex", af, "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    log.info("стикер-видео: %d слайд, %.1f с", n, total)
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    for f in range(int(round(total * FPS))):
        proc.stdin.write(frame(f / FPS).tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode()[-1500:]
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg хато: " + err)
    return out
