"""Graphic Designer агенти: бренд услубидаги пост, карусел, Stories ва видео кадрлари (Pillow)."""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .core import BRAND, ROOT

S = BRAND["style"]
C = S["colors"]
POST = (1080, 1350)
VERTICAL = (1080, 1920)


def _font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]+")


def _clean(t: str) -> str:
    """Эмоджиларни олиб ташлаш (шрифтда йўқ — квадрат бўлиб чиқади)."""
    return re.sub(r"\s{2,}", " ", _EMOJI.sub("", str(t or ""))).strip()


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for w in words:
            test = (cur + " " + w).strip()
            if draw.textlength(test, font=font) <= width:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def _fit(draw, text, font_path, max_size, min_size, width, max_lines):
    size = max_size
    while size >= min_size:
        f = _font(font_path, size)
        lines = _wrap(draw, text, f, width)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=f) <= width for ln in lines):
            return f, lines
        size -= 4
    f = _font(font_path, min_size)
    return f, _wrap(draw, text, f, width)[:max_lines]


def _ecg(draw, x0, y, w, color, thick=5):
    """Бренд белгиси — ЭКГ чизиғи."""
    pts, seg = [], w / 10
    shape = [0, 0, 0, -0.15, 0, 0.25, -1.0, 0.6, 0, 0, 0]
    for i, k in enumerate(shape):
        pts.append((x0 + i * seg, y + k * 60))
    draw.line(pts, fill=color, width=thick, joint="curve")


def _cta(d, text: str, x: int, bottom: int, max_w: int, fill, color, size: int = 40) -> None:
    """CTA тугмаси: матн сиғмаса — шрифт кичраяди, кейин 2 қаторга бўлинади. bottom — тугманинг пастки чегараси."""
    f, lines = _fit(d, text, S["font_body"], size, 26, max_w - 80, 2)
    lh = int(f.size * 1.3)
    h = max(86, len(lines) * lh + 40)
    tw = max(d.textlength(ln, font=f) for ln in lines)
    top = bottom - h
    d.rounded_rectangle([x, top, x + tw + 80, bottom], radius=min(43, h // 2), fill=fill)
    y = top + (h - len(lines) * lh) // 2 + lh // 2
    for ln in lines:
        d.text((x + 40, y), ln, font=f, fill=color, anchor="lm")
        y += lh


def card(title: str, text: str = "", size=POST, out: Path | None = None, *, index: str | None = None,
         variant: str = "light", cta: str | None = None) -> Path:
    W, H = size
    bg, fg, accent = (C["light"], C["dark"], C["primary"]) if variant == "light" else (C["primary"], C["light"], C["accent"])
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    m = int(W * 0.09)

    # рамка ва олтин чизиқ
    d.rectangle([m // 2, m // 2, W - m // 2, H - m // 2], outline=C["accent"], width=3)
    top = int(H * 0.14) if size == VERTICAL else int(H * 0.10)
    _ecg(d, m, top, W * 0.32, accent)
    if index:
        fi = _font(S["font_body"], 34)
        d.text((W - m, top - 10), index, font=fi, fill=C["accent"], anchor="ra")

    # портрет (ихтиёрий) — фақат вертикал муқовада
    portrait = ROOT / S.get("portrait", "")
    y = top + 110
    if size == VERTICAL and portrait.is_file() and index in (None, "1"):
        p = Image.open(portrait).convert("RGB")
        p = ImageOps.fit(p, (int(W * 0.5), int(W * 0.5)))
        mask = Image.new("L", p.size, 0)
        ImageDraw.Draw(mask).ellipse([0, 0, *p.size], fill=255)
        img.paste(p, ((W - p.size[0]) // 2, y), mask)
        y += p.size[1] + 60

    # сарлавҳа + матн: аввал ўлчаймиз, кейин вертикал марказлаймиз
    title, text = _clean(title), _clean(text)
    ft, tl = _fit(d, title, S["font_title"], 112 if size == VERTICAL else 96, 52, W - 2 * m, 5)
    fb, bl = (_fit(d, text, S["font_body"], 64 if size == VERTICAL else 56, 34, W - 2 * m, 8) if text else (None, []))
    th = len(tl) * int(ft.size * 1.18)
    bh = (len(bl) * int(fb.size * 1.4) + 80) if bl else 0
    area_top, area_bot = y, H - int(H * (0.26 if cta else 0.16))
    y = max(area_top, area_top + ((area_bot - area_top) - (th + bh)) // 2)
    for line in tl:
        d.text((m, y), line, font=ft, fill=fg)
        y += int(ft.size * 1.18)
    if bl:
        y += 30
        d.line([(m, y), (m + 140, y)], fill=C["accent"], width=4)
        y += 50
        for line in bl:
            d.text((m, y), line, font=fb, fill=fg)
            y += int(fb.size * 1.4)

    # CTA тугмаси
    if cta:
        _cta(d, _clean(cta), m, H - int(H * 0.22) + 90, W - 2 * m, accent, bg, 40)

    # футер: исм + handle
    ff, fs = _font(S["font_title"], 36), _font(S["font_body"], 30)
    doc = BRAND["doctor"]
    fy = H - int(H * 0.115)
    d.text((m, fy), doc["name_uz"], font=ff, fill=fg)
    d.text((m, fy + 48), doc["title_uz"], font=fs, fill=fg)
    d.text((W - m, fy + 48), doc["handle"], font=fs, fill=C["accent"], anchor="ra")

    logo = ROOT / S.get("logo", "")
    if logo.is_file():
        lg = Image.open(logo).convert("RGBA")
        lg.thumbnail((140, 140))
        img.paste(lg, (W - m - lg.size[0], top - 40), lg)

    out = out or Path("card.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92, optimize=True)  # Instagram фақат JPEG қабул қилади
    return out


# ---------- Шифокор суратлари (assets/photos) ----------

PHOTOS = ROOT / "assets" / "photos"


def _photos() -> list[Path]:
    return sorted(p for p in PHOTOS.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")) if PHOTOS.exists() else []


def pick_photo(seed: str, size, exclude: Path | None = None) -> Path | None:
    """Сана+элемент бўйича барқарор, лекин ҳар хил сурат; вертикал формат учун аввал вертикал суратлар."""
    import hashlib
    ph = _photos()
    if not ph:
        return None
    want_tall = size[1] > size[0]
    pref = [p for p in ph if (Image.open(p).size[1] > Image.open(p).size[0]) == want_tall] or ph
    if exclude and len(pref) > 1:
        pref = [p for p in pref if p != exclude]
    return pref[int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(pref)]


def photo_card(title: str, text: str, size, out: Path, photo: Path, *, cta: str | None = None) -> Path:
    """Тўлиқ экранли сурат + пастда бордо градиент устида сарлавҳа. Метамаълумот (GPS ва ҳ.к.) сақланмайди."""
    W, H = size
    src = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    img = ImageOps.fit(src, size, method=Image.LANCZOS, centering=(0.5, 0.3))
    # пастки қисм — қорайтирувчи градиент (матн ўқилиши учун)
    grad = Image.new("L", (1, H), 0)
    start = int(H * (0.45 if H > W else 0.40))
    for yy in range(H):
        grad.putpixel((0, yy), 0 if yy < start else min(245, int(245 * ((yy - start) / (H - start)) ** 0.6)))
    shade = Image.new("RGB", size, C["dark"])
    img = Image.composite(shade, img, grad.resize(size))
    d = ImageDraw.Draw(img)
    vert = H > W
    m = int(W * (0.10 if vert else 0.08))  # видеода zoom четларни кесади — кенгроқ чегара
    d.rectangle([m // 2, m // 2, W - m // 2, H - m // 2], outline=C["accent"], width=3)

    title, text = _clean(title), _clean(text)
    ft, tl = _fit(d, title, S["font_title"], 88 if vert else 64, 44, W - 2 * m, 3)
    fb, bl = (_fit(d, text, S["font_body"], 48 if vert else 38, 30, W - 2 * m, 3) if text else (None, []))
    foot_y = H - int(H * (0.105 if vert else 0.12))
    cta_h = 160 if cta else 0
    block = len(tl) * int(ft.size * 1.15) + ((len(bl) * int(fb.size * 1.35) + 60) if bl else 0)
    y = foot_y - 40 - cta_h - block
    _ecg(d, m, y - 70, W * 0.28, C["accent"], 4)
    for line in tl:
        d.text((m, y), line, font=ft, fill=C["light"])
        y += int(ft.size * 1.15)
    if bl:
        y += 22
        d.line([(m, y), (m + 120, y)], fill=C["accent"], width=4)
        y += 38
        for line in bl:
            d.text((m, y), line, font=fb, fill=C["light"])
            y += int(fb.size * 1.35)
    if cta:
        _cta(d, _clean(cta), m, foot_y - 40, W - 2 * m, C["primary"], C["light"], 38)
    doc = BRAND["doctor"]
    ff, fs = _font(S["font_title"], 34), _font(S["font_body"], 28)
    d.text((m, foot_y), doc["name_uz"], font=ff, fill=C["light"])
    d.text((m, foot_y + 44), doc["title_uz"], font=fs, fill=C["light"])
    d.text((W - m, foot_y + 44), doc["handle"], font=fs, fill=C["accent"], anchor="ra")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92, optimize=True)  # янги файл — EXIF/GPS ёзилмайди
    return out


def cover(title: str, text: str, size, out: Path, *, cta: str | None = None, **card_kw) -> Path:
    """Сурат бўлса — суратли муқова, бўлмаса — оддий бренд картаси."""
    ph = pick_photo(str(out), size)
    if ph:
        return photo_card(title, text, size, out, ph, cta=cta)
    return card(title, text, size, out, cta=cta, **card_kw)


def carousel(slides: list[dict], folder: Path) -> list[Path]:
    n = len(slides)
    out = []
    for i, s in enumerate(slides):
        f = folder / f"slide_{i + 1:02d}.jpg"
        if i == 0:
            out.append(cover(s["title"], s.get("text", ""), POST, f, index=f"1/{n}", variant="dark"))
        else:
            out.append(card(s["title"], s.get("text", ""), POST, f, index=f"{i + 1}/{n}",
                            variant="dark" if i == n - 1 else "light"))
    return out


def story(s: dict, out: Path) -> Path:
    return cover(s["title"], s.get("text", ""), VERTICAL, out, cta=s.get("cta"), variant="dark")


def single(s: dict, out: Path, size=POST) -> Path:
    return cover(s["title"], s.get("text", ""), size, out, variant="dark")
