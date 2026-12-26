# v2 пакет тузилмаси (`"version": 2`)

```json
{
  "version": 2, "topic_id": "...", "theme_uz": "...", "cta_service": "consult|challenge|inpatient",
  "video": {
    "hook": "биринчи 2–3 сония (≤8 сўз)",
    "script_uz": "шифокор ўқийдиган матн, 100–160 сўз (45–75 сония): hook → муаммо → илмий тушунтириш → оддий мисол → амалий хулоса → CTA",
    "slides": [{"title": "≤6 сўз", "text": "≤12 сўз"}]   // 5–8 та, сценарий кетма-кетлигида
  },
  "youtube":   {"title": "≤90 белги, савол шаклида, #Shorts шарт эмас", "description": "...", "tags": ["10–15"]},
  "instagram": {"caption_uz": "...", "caption_ru": "...", "hashtags": ["≤8"]},
  "tiktok":    {"caption": "≤150 белги, хэштеглар билан"},
  "facebook":  {"video_description": "45–60 ёш оилалар учун, улашишга ундаш"},
  "telegram":  {"video_caption": "HTML (<b>,<i>), ≤700 белги (манбалар автоматик қўшилади)"},
  "carousel":  null | {"slides": [5–10], "caption_uz": "...", "caption_ru": "...", "hashtags": [...],
                        "facebook_text": "...", "telegram_text": "HTML ≤900"},
  "sources": [{"claim": "қайси факт", "source": "гайдлайн/тадқиқот номи", "year": 2024, "type": "guideline|RCT|meta-analysis|WHO fact sheet"}],
  "youtube.weekly_longform_plan": "душанба: youtube ичида weekly_longform_plan: [{title, why, outline, thumbnail_text, shooting_notes}]"
}
```
Овоз: `assets/voice/YYYY-MM-DD.m4a` (ёки .mp3/.ogg/.wav). Бўлса — видео овоз узунлигига мосланади ва субтитр қўшилади.

## 2026-12-10 дан: кунига 3 пост + 3 story
```json
  "morning_post": {"title": "≤8 сўз", "text": "≤20 сўз", "caption_uz": "...", "caption_ru": "...", "hashtags": ["≤8"],
                   "facebook_text": "...", "telegram_text": "HTML ≤900"},          // 08:00 — IG, FB, Telegram
  "carousel": {...},                                                                 // 13:00 — ҲАР КУНИ
  "stories": [{"title": "≤6 сўз", "text": "≤14 сўз", "cta": "≤5 сўз"}, {...}, {...}] // 08/13/19 — IG + FB
```
