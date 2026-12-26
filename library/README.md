# Контент кутубхонаси

Ҳар бир файл `YYYY-MM-DD.json` — шу куннинг тайёр контент пакети. Тизим ҳар куни 06:00 да шу куннинг файлини олади,
хавфсизлик фильтридан ўтказади, дизайн/видео ясайди ва слотларга жойлайди. API калит керак эмас.

Файл тугаса, тизим ҳеч нарса жойламайди (намунани такрорламайди). Янги ой учун Claude'га «write next month» деб ёзинг.

## Тузилма (сана, topic_id ва барча майдонлар мажбурий; душанба кунлари `youtube.weekly_longform_plan` ҳам)

```json
{
  "topic_id": "hypertension",           // config/brand.yaml → topics.id
  "theme_uz": "...", "angle": "...", "cta_service": "consult|challenge|inpatient",
  "instagram": {
    "reels":  {"hook": "...", "slides": [{"title": "...", "text": "..."}], "caption_uz": "...", "caption_ru": "...", "hashtags": ["..."]},
    "post":   {"type": "carousel", "slides": [...6–8], "caption_uz": "...", "caption_ru": "...", "hashtags": ["..."]},
    "stories":[{"title": "...", "text": "...", "cta": "..."}, {"title": "...", "text": "...", "cta": "..."}]
  },
  "youtube": {"shorts": {"hook": "...", "slides": [...4–6], "title": "≤90", "description": "...", "tags": ["..."]},
              "weekly_longform_plan": [{"title": "...", "why": "...", "outline": ["..."], "thumbnail_text": "...", "shooting_notes": "..."}]},
  "tiktok":  {"hook": "...", "slides": [...3–5], "caption": "≤150 белги, хэштеглар билан"},
  "facebook":{"post": {"text": "...", "image": {"title": "...", "text": "..."}}, "video_description": "..."},
  "telegram":{"useful_post": {"text": "HTML (<b>, <i>), 600–1000 белги", "image": {"title": "...", "text": "..."}},
              "interactive": {"question": "≤250", "options": ["2–4 та, ҳар бири ≤90"], "correct": 0, "explanation": "≤190"}}
}
```

Текшириш: `python -m pytest -q tests` (ҳар бир файл схема ва тиббий хавфсизлик фильтридан ўтиши шарт).
