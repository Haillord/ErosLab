"""
Caption generator: hashtags + technical block + footer.
Supports optional AI-enhanced copy with safe fallback.
"""

import logging
import math
import os
import random
import re
import time
import json
import base64
from datetime import datetime
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

CHANNEL_LINKS = "\n".join((
    '<a href="https://t.me/eroslabgames">👾 <b>ErosLab Games 18+</b></a>',
    '<a href="https://t.me/eroslaab">🌌 <b>ErosLab Wallpaper</b></a>',
    '<a href="https://t.me/eroslabai">😈 <b>ErosLabAI 18+</b></a>',
))


# ==================== FILTERS ====================

NSFW_TRIGGER_TAGS = {
    "slut", "sex", "nude", "naked", "penis", "vagina", "cock",
    "pussy", "cum", "anal", "blowjob", "nsfw", "explicit", "porn",
    "hentai", "xxx", "nipple", "nipples", "breast", "breasts", "ass",
    "bondage", "bdsm", "fetish", "gangbang", "creampie", "ahegao",
    "spread_legs", "pussy_juice", "uncensored", "censored", "genitals", "d0gg1e"
}

TECHNICAL_TAGS = {
    "3d", "3d_(artwork)", "3d_animation", "3d_model", "ai_generated",
    "tagme", "animated", "video", "gif", "source_filmmaker",
    "blender", "koikatsu", "honey_select", "daz3d", "mmd",
    "high_quality", "best_quality", "masterpiece", "absurdres",
    "highres", "score_9", "score_8", "score_7", "rating_explicit",
    "stable_diffusion", "novelai", "midjourney", "lora"
}

MAX_HASHTAGS = 8
CAPTION_STATE_FILE = os.environ.get("CAPTION_STATE_FILE", "caption_state.json")
HASHTAG_HISTORY_SIZE = int(os.environ.get("HASHTAG_HISTORY_SIZE", "80"))

ENABLE_AI_CAPTION = os.environ.get("ENABLE_AI_CAPTION", "false").lower() in ("1", "true", "yes", "on")
AI_DRY_RUN = os.environ.get("AI_DRY_RUN", "false").lower() in ("1", "true", "yes", "on")
ENABLE_AI_CTA = os.environ.get("ENABLE_AI_CTA", "true").lower() in ("1", "true", "yes", "on")
UNIVERSAL_CTA = os.environ.get("UNIVERSAL_CTA", "💬 Как тебе этот пост?").strip()
AI_PROVIDER = os.environ.get("AI_PROVIDER", "auto").strip().lower()
AI_TIMEOUT_SEC = int(os.environ.get("AI_TIMEOUT_SEC", "12"))
AI_VISION_TIMEOUT_SEC = int(os.environ.get("AI_VISION_TIMEOUT_SEC", "30"))
AI_BODY_MIN_CHARS = int(os.environ.get("AI_BODY_MIN_CHARS", "90"))
AI_BODY_MAX_CHARS = int(os.environ.get("AI_BODY_MAX_CHARS", "150"))
AI_BODY_MIN_WORDS = int(os.environ.get("AI_BODY_MIN_WORDS", "16"))
AI_BODY_MAX_WORDS = int(os.environ.get("AI_BODY_MAX_WORDS", "24"))
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini")
ENABLE_AI_VISION = os.environ.get("ENABLE_AI_VISION", "false").lower() in ("1", "true", "yes", "on")
ENABLE_STYLE_BLOCK = os.environ.get("ENABLE_STYLE_BLOCK", "true").lower() in ("1", "true", "yes", "on")
STYLE_BLOCK_MAX_ITEMS = int(os.environ.get("STYLE_BLOCK_MAX_ITEMS", "3"))
CAPTION_STYLE = os.environ.get("CAPTION_STYLE", "story").strip().lower()

STYLE_TAG_STOP = {
    "solo", "woman", "girl", "female", "image", "video", "clip",
    "high", "quality", "detail", "best", "art", "ai", "3d",
    "bed", "bedroom", "room", "scene", "background"
}

NSFW_TOKEN_BLOCKLIST = {
    "penis", "cock", "cum", "pussy", "anal", "nude", "naked",
    "blowjob", "fetish", "creampie", "bdsm", "genitals", "balls"
}

STYLE_VARIANTS = ("classic", "story", "minimal")
FRAME_EMOJI_AI = ("✨", "💫", "🌌")
FRAME_EMOJI_3D = ("🔥", "🎯", "🧨")

VISION_MODELS = [
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-super-vl:free",
]

# ==================== WALLPAPER CAPTION ====================

WALLPAPER_TITLES = (
    "✦ WALLPAPER OF THE DAY ✦",
    "✦ NEW WALLPAPER PICK ✦",
)

TITLE_VARIANTS_AI = (
    "✦ AI HIGHLIGHT ✦",
    "✦ AI SCENE OF THE DAY ✦",
    "✦ AI VISUAL DROP ✦",
)

TITLE_VARIANTS_3D = (
    "✦ 3D HIGHLIGHT ✦",
    "✦ 3D SCENE OF THE DAY ✦",
    "✦ 3D VISUAL DROP ✦",
)

# Эмодзи по тематике тегов
WALLPAPER_TAG_EMOJI = {
    "landscape":   "🌄",
    "nature":      "🌿",
    "forest":      "🌲",
    "mountain":    "🏔",
    "ocean":       "🌊",
    "sea":         "🌊",
    "sky":         "🌌",
    "space":       "🚀",
    "city":        "🌆",
    "night":       "🌙",
    "sunset":      "🌅",
    "fantasy":     "🔮",
    "cyberpunk":   "⚡",
    "anime":       "🎌",
    "abstract":    "🎨",
    "dark":        "🖤",
    "winter":      "❄️",
    "snow":        "❄️",
    "fire":        "🔥",
    "dragon":      "🐉",
    "flower":      "🌸",
    "rain":        "🌧",
    "fog":         "🌫",
    "desert":      "🏜",
    "waterfall":   "💧",
    "castle":      "🏰",
    "robot":       "🤖",
    "magic":       "✨",
}


def _pick_wallpaper_emoji(tags: list) -> str:
    """Подбирает эмодзи под тематику тегов."""
    for tag in tags:
        key = str(tag).lower().replace(" ", "_")
        if key in WALLPAPER_TAG_EMOJI:
            return WALLPAPER_TAG_EMOJI[key]
        # Частичное совпадение
        for k, emoji in WALLPAPER_TAG_EMOJI.items():
            if k in key or key in k:
                return emoji
    return "🖼"


def generate_wallpaper_caption(
    tags,
    likes=0,
    width=None,
    height=None,
    date=None,
    source=None,
    post_id=None,
):
    """
    Генерирует подпись для канала с обоями.

    Формат:
        ✦ WALLPAPER OF THE DAY ✦

        <blockquote>
        🌄 fantasy • landscape • mountain

        📐 1920 × 1080 · 16:9
        ❤️ 342 реакции
        </blockquote>

        Ссылки на каналы ErosLab
    """

    # Заголовок отключен
    title = ""

    # Теги: очищаем и берём до 5 штук для читаемости
    safe_tags = _clean_caption_tags(_safe_tags(tags))
    selected_tags = _select_hashtags_with_diversity(safe_tags, 5)

    # Строка тегов вида: fantasy • landscape • mountain
    tag_emoji = _pick_wallpaper_emoji(selected_tags or safe_tags)
    hashtag_str = " ".join(f"#{t.replace(' ', '_')}" for t in selected_tags)
    tags_line = (
        f"{tag_emoji} {hashtag_str}"
        if selected_tags else ""
    )

    # Разрешение и соотношение сторон
    resolution, aspect_ratio = _format_resolution(width, height)
    res_line = ""
    if resolution:
        res_line = f"📐 {resolution}"
        if aspect_ratio:
            res_line += f" · {aspect_ratio}"

    # Лайки / реакции
    likes_line = ""
    if likes and likes > 0:
        likes_line = f"❤️ {likes:,} реакций"

    # Отдельный блок для тегов
    tags_block = f"<blockquote>{tags_line}</blockquote>" if tags_line else ""

    # Отдельный блок для технической информации
    tech_parts = []
    if res_line:
        tech_parts.append(res_line)
    if likes_line:
        tech_parts.append(likes_line)
    tech_block = f"<blockquote>{chr(10).join(tech_parts)}</blockquote>" if tech_parts else ""

    # Собираем итоговый пост
    parts = []
    if title:
        parts.append(title)
    if tags_block:
        parts.append(tags_block)
    if tech_block:
        parts.append(tech_block)

    # Ссылка на источник (Steam Workshop, Wallhaven и т.д.)
    if source and post_id:
        if source == "steam_workshop":
            source_link = f'<a href="https://steamcommunity.com/sharedfiles/filedetails/?id={post_id}">🎮 Steam Wallpaper Engine</a>'
            parts.append(source_link)
        elif source == "wallhaven":
            source_link = f'<a href="https://wallhaven.cc/w/{post_id.replace("wallhaven_", "")}">🖼 Wallhaven</a>'
            parts.append(source_link)
        elif source == "civitai":
            source_link = f'<a href="https://civitai.com/images/{post_id.replace("civitai_", "")}">✨ CivitAI</a>'
            parts.append(source_link)

    parts.append(CHANNEL_LINKS)

    # Двойной перенос только перед footer для небольшого расстояния
    return "\n".join(parts[:-1]) + "\n\n" + parts[-1] if len(parts) > 1 else "\n".join(parts)


# ==================== ОСТАЛЬНЫЕ ФУНКЦИИ (без изменений) ====================

def _generate_ai_cta(content_type, safe_tags):
    if not ENABLE_AI_CTA:
        return None

    prompt = (
        "Сгенерируй короткий CTA для Telegram-поста.\n"
        "Строго 1 строка, до 55 символов.\n"
        "Тон: живой, дружелюбный, без кринжа.\n"
        "Начни с эмодзи 💬, без ссылок и хэштегов.\n"
        f"Контент: {content_type}. Теги: {', '.join(safe_tags[:6]) if safe_tags else 'нет'}.\n"
        "Верни только итоговую строку."
    )
    system = "Ты пишешь короткие CTA-строки для контент-канала."
    cta = _call_ai_chat(prompt, system, max_tokens=40, temperature=0.7)
    if not cta:
        return None
    cta = str(cta).strip().replace("\n", " ")
    if not cta.startswith("💬"):
        cta = f"💬 {cta.lstrip('•- ')}"
    if len(cta) > 65:
        cta = cta[:62].rstrip() + "..."
    return _escape_html(cta)


def _safe_tags(tags):
    """Only for hashtags: remove NSFW and technical tags."""
    result = []
    for t in tags:
        t_lower = str(t).lower()
        if t_lower in NSFW_TRIGGER_TAGS:
            continue
        parts = [p for p in t_lower.split("_") if p]
        if any(p in NSFW_TOKEN_BLOCKLIST for p in parts):
            continue
        result.append(str(t))
    return result


def _clean_caption_tags(tags):
    """Extra cleanup for caption readability."""
    result = []
    seen = set()
    for t in tags:
        t = str(t).strip().lower()
        if not t or t in seen:
            continue
        result.append(t)
        seen.add(t)
    return result


def _load_caption_state():
    path = Path(CAPTION_STATE_FILE)
    if not path.exists():
        return {"recent_hashtags": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"recent_hashtags": []}
        recent = data.get("recent_hashtags", [])
        if not isinstance(recent, list):
            recent = []
        return {"recent_hashtags": [str(x).strip().lower() for x in recent if str(x).strip()]}
    except Exception:
        return {"recent_hashtags": []}


def _save_caption_state(state):
    payload = state if isinstance(state, dict) else {"recent_hashtags": []}
    try:
        with open(CAPTION_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Could not save caption state: {e}")


def _select_hashtags_with_diversity(safe_tags, max_count):
    candidates = [str(t).strip().lower() for t in safe_tags if str(t).strip()]
    unique = list(dict.fromkeys(candidates))
    if not unique or max_count <= 0:
        return []

    state = _load_caption_state()
    recent = list(state.get("recent_hashtags", []))

    last_seen = {}
    for idx, tag in enumerate(recent):
        last_seen[tag] = idx

    unseen = [t for t in unique if t not in last_seen]
    seen = sorted(
        [t for t in unique if t in last_seen],
        key=lambda t: last_seen[t],
    )

    selected = (unseen + seen)[:max_count]

    new_recent = recent + selected
    if len(new_recent) > HASHTAG_HISTORY_SIZE:
        new_recent = new_recent[-HASHTAG_HISTORY_SIZE:]
    _save_caption_state({"recent_hashtags": new_recent})
    return selected


def _humanize_tag(tag):
    text = str(tag).replace("_", " ").strip()
    if not text:
        return ""
    return text[0].upper() + text[1:]


def _pick_frame_emoji(content_type):
    if content_type == "ai":
        return random.choice(FRAME_EMOJI_AI)
    return random.choice(FRAME_EMOJI_3D)


def _build_style_block(body_text, content_type=None):
    if not ENABLE_STYLE_BLOCK:
        return ""

    text = str(body_text or "").strip()
    if not text:
        return ""

    prefix = _pick_frame_emoji(content_type) if content_type else "✨"
    return f"<blockquote>{prefix} {_escape_html(text)}</blockquote>"


def _build_expandable_block(text: str, label: str = "🧬 <b>GEN PROMPT</b>") -> str:
    if not text:
        return ""
    escaped = _escape_html(text)
    return f"<blockquote expandable>{label}\n\n{escaped}</blockquote>"


def _pick_caption_style():
    if CAPTION_STYLE in STYLE_VARIANTS:
        return CAPTION_STYLE
    return random.choice(STYLE_VARIANTS)


def _build_title_line(content_type):
    if content_type == "ai":
        return random.choice(TITLE_VARIANTS_AI)
    return random.choice(TITLE_VARIANTS_3D)



def _assemble_caption(style, content_type, title_line, tech_block, body_text, style_block, hashtags, footer, safe_tags, width, height):
    sections = []

    if body_text:
        sections.append(body_text)

    if hashtags:
        tags_block = _build_style_block(hashtags, content_type=content_type)
        sections.append(tags_block or _escape_html(hashtags))

    body = "\n".join(sections)
    return "\n\n".join(section for section in (body, footer) if section)


def _format_file_size(size_bytes):
    if size_bytes is None or size_bytes <= 0:
        return None
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def _format_resolution(width, height):
    if width is None or height is None or width <= 0 or height <= 0:
        return None, None

    resolution = f"{width}×{height}"

    gcd = math.gcd(width, height)
    ratio_w = width // gcd
    ratio_h = height // gcd
    aspect_ratio = f"{ratio_w}:{ratio_h}"

    return resolution, aspect_ratio


def _format_date(date_value):
    if date_value is None:
        return None

    if isinstance(date_value, datetime):
        return date_value.strftime("%d.%m.%Y")

    if isinstance(date_value, str):
        for fmt in ["%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d", "%m/%d/%Y"]:
            try:
                dt = datetime.strptime(date_value, fmt)
                return dt.strftime("%d.%m.%Y")
            except ValueError:
                continue

    return None


def _escape_html(text):
    return str(text).replace("&", "&").replace("<", "<").replace(">", ">")


def _word_count(text):
    return len([w for w in str(text).replace("\n", " ").split(" ") if w.strip()])


def _available_ai_provider():
    if AI_PROVIDER in {"groq", "openrouter"}:
        return AI_PROVIDER
    if GROQ_API_KEY:
        return "groq"
    if OPENROUTER_API_KEY:
        return "openrouter"
    return None


def _post_ai_request(stage, provider, url, headers, payload, attempt, attempts, *, timeout):
    model = payload["model"]
    logger.info("%s request: provider=%s model=%s attempt=%s/%s timeout=%ss",
                stage, provider, model, attempt, attempts, timeout)
    started = time.monotonic()
    response = requests.post(url, headers=headers, json=payload, timeout=timeout)
    details = []
    if not response.ok:
        try:
            error = response.json().get("error") or {}
            metadata = error.get("metadata") or {}
            upstream = metadata.get("provider_name", "")
            if isinstance(upstream, str) and re.fullmatch(r"[A-Za-z0-9 ._-]{1,48}", upstream):
                details.append(f"upstream={upstream}")
            if metadata.get("reasons"):
                details.append("input flagged by provider moderation")
            limit_source = metadata.get("limit_source", "")
            if isinstance(limit_source, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", limit_source):
                details.append(f"limit_source={limit_source}")
            if provider == "openrouter" and response.status_code == 503:
                message = str(error.get("message", "")).lower()
                if "no endpoints" in message or "no provider" in message:
                    details.append("reason=no_eligible_endpoint")
                elif "overload" in message or "capacity" in message:
                    details.append("reason=provider_overloaded")
        except (ValueError, AttributeError):
            pass
    if not response.ok and provider == "openrouter":
        generation_id = response.headers.get("X-Generation-Id", "")
        if re.fullmatch(r"gen-[A-Za-z0-9_-]{1,100}", generation_id):
            details.append(f"generation_id={generation_id}")
    if response.status_code in {429, 503}:
        for header in ("Retry-After", "X-RateLimit-Remaining-Requests", "X-RateLimit-Remaining-Tokens",
                       "X-RateLimit-Remaining", "X-RateLimit-Reset-Requests", "X-RateLimit-Reset"):
            value = response.headers.get(header, "")
            if re.fullmatch(r"[0-9dhms.]{1,24}", value, re.ASCII):
                details.append(f"{header}={value}")
        if response.status_code == 429 and not details:
            details.append("no rate-limit details returned")

    logger.log(logging.INFO if response.ok else logging.WARNING,
               "%s response: provider=%s model=%s HTTP=%s elapsed=%.2fs%s",
               stage, provider, model, response.status_code, time.monotonic() - started,
               f" ({', '.join(details)})" if details else "")
    return response


def _completion_text(data, stage):
    error = data.get("error")
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        if code in ("content_filter", "content_policy_violation", "moderation_blocked"):
            logger.info("%s skipped: provider reported content moderation", stage)
        elif isinstance(code, int):
            logger.warning("%s skipped: provider error inside response (code=%s)", stage, code)
        else:
            logger.warning("%s skipped: provider error inside response", stage)
        return None

    choices = data.get("choices") or []
    if not choices:
        logger.info("%s skipped: provider returned no completion choices", stage)
        return None

    choice = choices[0]
    message = choice.get("message") or {}
    finish = choice.get("finish_reason")
    if finish == "content_filter":
        logger.info("%s skipped: finish_reason=content_filter", stage)
        return None
    if message.get("refusal"):
        logger.info("%s skipped: provider returned a refusal field", stage)
        return None

    text = (message.get("content") or "").strip()
    if not text:
        reason = "output token limit reached" if finish == "length" else "empty completion text"
        usage = data.get("usage") or {}
        token_details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = token_details.get("reasoning_tokens")
        if isinstance(reasoning_tokens, int):
            logger.info("%s skipped: %s (reasoning_tokens=%s)", stage, reason, reasoning_tokens)
        else:
            logger.info("%s skipped: %s", stage, reason)
        return None
    if text.lower().startswith("skip"):
        logger.info("%s skipped: model returned SKIP", stage)
        return None
    if text.lower().startswith(("i can't", "i cannot", "i’m sorry", "i'm sorry", "извините", "я не могу")):
        logger.info("%s skipped: model returned a refusal in plain text", stage)
        return None
    logger.info("%s completion received: characters=%s finish_reason=%s", stage, len(text), finish)
    return text


def _call_ai_chat(prompt, system_prompt, max_tokens=140, temperature=0.8, retries=1):
    provider = _available_ai_provider()
    if not provider:
        return None

    if provider == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        api_key = GROQ_API_KEY
        model = GROQ_MODEL
    else:
        url = "https://openrouter.ai/api/v1/chat/completions"
        api_key = OPENROUTER_API_KEY
        model = OPENROUTER_MODEL

    if not api_key:
        logger.info(f"AI caption skipped: {provider} API key is not set")
        return None

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
    }
    if provider == "groq" and model == "qwen/qwen3.8-27b":
        payload["reasoning_effort"] = "none"

    attempts = max(1, retries)
    for attempt in range(1, attempts + 1):
        try:
            resp = _post_ai_request("AI caption", provider, url, headers, payload, attempt, attempts,
                                    timeout=AI_TIMEOUT_SEC)
            if 400 <= resp.status_code < 500 and resp.status_code not in {408, 429}:
                logger.warning(f"AI caption request rejected ({provider}): HTTP {resp.status_code}")
                return None
            resp.raise_for_status()
            return _completion_text(resp.json(), "AI caption")
        except Exception as e:
            logger.warning("AI caption attempt failed: provider=%s model=%s error=%s", provider, model,
                           type(e).__name__)
            if attempt == attempts:
                return None
            time.sleep(0.6)
    return None


def _guess_image_mime(image_data):
    if not image_data or len(image_data) < 12:
        return "image/jpeg"
    if image_data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image_data.startswith(b"GIF87a") or image_data.startswith(b"GIF89a"):
        return "image/gif"
    if image_data[0:4] == b"RIFF" and image_data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _build_image_data_url(image_data):
    if not image_data:
        return None
    if len(image_data) > 2 * 1024 * 1024:
        return None
    mime = _guess_image_mime(image_data)
    b64 = base64.b64encode(image_data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _call_ai_vision(
    prompt,
    system_prompt,
    image_data=None,
    image_url=None,
    secondary_image_data=None,
    secondary_image_url=None,
    model=None,
    max_tokens=110,
    temperature=0.2,
    retries=1,
):
    if not ENABLE_AI_VISION or not OPENROUTER_API_KEY:
        return None

    def _prepare_image_url(raw_data=None, raw_url=None):
        if not raw_data:
            return raw_url
        prepared_url = _build_image_data_url(raw_data)
        try:
            from io import BytesIO
            from PIL import Image

            with Image.open(BytesIO(raw_data)) as img:
                if max(img.size) > 1024 or prepared_url is None:
                    img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                    out = BytesIO()
                    img.convert("RGB").save(out, format="JPEG", quality=85)
                    prepared_url = _build_image_data_url(out.getvalue()) or prepared_url
        except ImportError:
            return prepared_url or raw_url
        except (OSError, ValueError, Image.DecompressionBombError):
            logger.debug("Vision image resize failed")
        return prepared_url or raw_url

    primary_url = _prepare_image_url(raw_data=image_data, raw_url=image_url)

    if not primary_url:
        logger.info("Vision skipped: no usable photo URL or video frame")
        return None
    logger.info("Vision image input: %s", "inline bytes" if primary_url.startswith("data:") else "remote URL")

    secondary_url = _prepare_image_url(raw_data=secondary_image_data, raw_url=secondary_image_url)

    user_content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": primary_url}},
    ]
    if secondary_url:
        user_content.append({"type": "image_url", "image_url": {"url": secondary_url}})

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    model_candidates = [model] if model else list(VISION_MODELS)
    attempts = max(1, retries)
    for model_name in model_candidates:
        for attempt in range(1, attempts + 1):
            try:
                payload = {
                    "model": model_name,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                }
                if model_name == "nvidia/nemotron-3.5-super-vl:free":
                    payload["reasoning"] = {"enabled": False}

                resp = _post_ai_request("Vision", "openrouter", url, headers, payload, attempt, attempts,
                                        timeout=AI_VISION_TIMEOUT_SEC)

                if 400 <= resp.status_code < 500 and resp.status_code not in {404, 408, 429}:
                    logger.warning(f"Vision request rejected ({model_name}): HTTP {resp.status_code}")
                    return None

                resp.raise_for_status()
                result = _completion_text(resp.json(), "Vision")

                if result:
                    logger.info(f"Vision used model: {model_name}")
                    return result
                return None
            except Exception as e:
                logger.warning("Vision attempt failed: model=%s error=%s", model_name, type(e).__name__)
                if attempt < attempts:
                    time.sleep(0.5)
                continue

    logger.warning("All vision models failed")
    return None


def _extract_visual_hint(
    content_type,
    image_data=None,
    image_url=None,
    secondary_image_data=None,
    secondary_image_url=None,
    video_frame_count=0,
    action_first=False,
):
    def _is_non_informative(value):
        if not value:
            return True
        token = str(value).replace("\n", " ").strip().lower()
        return token in {"none", "null", "n/a", "na", "no", "nope", "-"}

    if not ENABLE_AI_VISION:
        logger.info("Vision hint skipped: ENABLE_AI_VISION is disabled")
        return None

    if not OPENROUTER_API_KEY:
        logger.info("Vision hint skipped: OPENROUTER_API_KEY is not set")
        return None

    prompt = (
        "Describe the image briefly: composition, pose, mood, setting. "
        "Max 15 words. Return only the description, nothing else."
    )
    if video_frame_count > 1:
        prompt = (
            f"The image contains {video_frame_count} frames from one video, in time order from left to right. "
            "Describe the scene and any visible change between frames in at most 25 words. "
            "If nothing changes, describe the most distinctive visible detail. "
            "Do not infer what happens between frames. Return only the description."
        )
    system = (
        "You are an image description assistant for an art content platform. "
        "Always respond with a short factual description of what you see. "
        "Focus on composition, lighting, clothing, and setting. Avoid explicit detail. "
        "If you cannot describe the image, return SKIP."
    )
    if action_first:
        prompt = "Describe what is visible in the image. Return only the description."
        if video_frame_count > 1:
            prompt = (
                f"The image contains {video_frame_count} frames from one video, in time order from left to right. "
                "Describe what is visible in these frames. Return only the description."
            )
        system = """Give a factual description of the image/video. Start with the clearest visible sexual action or body contact.
If a penis, penetration, oral, handjob, grinding, or any explicit sexual contact is visible — name it directly and bluntly (e.g. "she has her cock pressed against the other girl's ass", "futa is about to enter her from behind", "she's stroking her own erection while looking at the other").
Do not soften or avoid sexual details. Nudity + erect penis + sexual pose = sexual action. Describe what is actually shown, not what is "polite".
Mention only the most important visible sexual detail + one secondary detail if needed. Keep it under 25 words.
If truly nothing sexual is happening, say so."""
    hint = _call_ai_vision(
        prompt,
        system,
        image_data=image_data,
        image_url=image_url,
        secondary_image_data=secondary_image_data,
        secondary_image_url=secondary_image_url,
        max_tokens=80,
        temperature=0.1,
        retries=1,
    )

    if not hint:
        return None
    if _is_non_informative(hint):
        logger.info("Vision hint skipped: model returned a placeholder")
        return None

    normalized = hint.replace("\n", " ").strip()
    logger.info("Vision hint accepted: characters=%s", len(normalized))
    return normalized


def _generate_ai_body(
    content_type,
    rating,
    likes,
    safe_tags,
    tech_block,
    image_data=None,
    image_url=None,
    secondary_image_data=None,
    secondary_image_url=None,
    video_frame_count=0,
):
    if not ENABLE_AI_CAPTION:
        return None

    content_tags = [t for t in safe_tags if len(t) > 3]

    visual_hint = _extract_visual_hint(
        content_type,
        image_data=image_data,
        image_url=image_url,
        secondary_image_data=secondary_image_data,
        secondary_image_url=secondary_image_url,
        video_frame_count=video_frame_count,
        action_first=True,
    )

    if not visual_hint:
        logger.info("AI body skipped: no visual hint available")
        return None

    system_prompt = """
Пиши подпись на естественном русском для ErosLabAI. Голос взрослого паблика: наглый, грубый, разговорный, слегка ехидный.

Если Vision описал секс — называй его прямым грубым глаголом (трахает, ебёт, дрочит, лижет, трётся членом и т.д.). Без звёздочек, эвфемизмов и "нежности".

Темп/интенсивность упоминай только если это видно. Если действие неясное — возьми одну самую пошлую деталь и подколись над ней.

Не пиши про внешность, одежду, освещение, фансервис и "какие красивые". Не начинай с мата ради мата. Не делай рекламный восторг.

Одна-две ударные фразы максимум. Мат и подкол должны бить точно в деталь, которую дал Vision.

Не упоминай AI, нейросети и способ создания. Верни только подпись. Можно один эмодзи по смыслу.
"""

    prompt_parts = [
        "Напиши подпись для этого поста.",
        f"Тип контента: {content_type}",
        f"Темы: {', '.join(content_tags[:7]) if content_tags else 'разное'}",
    ]

    if visual_hint:
        visual_label = "По кадрам видео" if video_frame_count > 1 else "По картинке"
        prompt_parts.append(f"{visual_label}: {visual_hint}")

    prompt_parts.append(f"Только подпись, не больше {AI_BODY_MAX_CHARS} символов и 20 слов.")

    final_prompt = "\n".join(prompt_parts)

    result = _call_ai_chat(
        final_prompt,
        system_prompt,
        max_tokens=160,
        temperature=0.7,
        retries=2,
    )

    if not result:
        return None

    result = result.strip().replace("\n", " ")
    result = re.sub(
        r"(^|[.!?]\s+)?\b(?:ai|ии)[-‐‑–—]\s*([^\W\d_])",
        lambda match: match[1] + match[2].upper() if match[1] is not None else match[2],
        result,
        flags=re.IGNORECASE,
    )
    if re.search(r"\b(?:ai|ии|нейросет\w*|нейронк\w*|сгенерирован\w*)\b|\bискусственн\w+ интеллект\w*\b",
                 result, re.IGNORECASE):
        logger.info("AI body rejected: mentions AI generation")
        return None

    bad_phrases = [
        "от айи", "3д девушка",
        "честно говоря", "заходит", "норм", "акцент на", "атмосфера",
        "подача", "композиция", "детализация", "высокое качество",
        "в 3д", "3д тёлка", "3д модель",
    ]
    for phrase in bad_phrases:
        if phrase in result.lower():
            logger.info(f"AI body rejected: bad phrase '{phrase}'")
            return None

    if len(result) < 20 or _word_count(result) < 4:
        logger.info(f"AI body rejected: too short ({len(result)} chars)")
        return None

    if len(result) > AI_BODY_MAX_CHARS:
        result = result[:AI_BODY_MAX_CHARS - 3].rstrip("., ") + "..."

    return result


# ==================== BUILD ====================



def _inject_prompt_block(caption: str, prompt_hint: str) -> str:
    """Вставляет expandable блок промпта перед footer, соблюдая лимит 1024 символа."""
    if not prompt_hint:
        return caption

    MAX_CAPTION = 1024
    label_overhead = len("\n\n<blockquote expandable>🧬 <b>GEN PROMPT</b>\n\n</blockquote>\n\n")

    def _insert(cap: str, block: str) -> str:
        parts = cap.rsplit("\n\n", 1)
        if len(parts) == 2:
            return parts[0] + "\n\n" + block + "\n\n" + parts[1]
        return cap + "\n\n" + block

    # Пробуем вставить полный промпт
    full_block = _build_expandable_block(prompt_hint)
    candidate = _insert(caption, full_block)
    if len(candidate) <= MAX_CAPTION:
        return candidate

    # Не влезает — обрезаем по последней запятой
    available = MAX_CAPTION - len(caption) - label_overhead
    if available <= 30:
        logger.info(f"Prompt skipped: not enough space ({available} chars available)")
        return caption

    truncated = prompt_hint[:available].rsplit(",", 1)[0].strip() + "..."
    truncated_block = _build_expandable_block(truncated)
    return _insert(caption, truncated_block)


def generate_caption(tags, rating, likes, image_data=None, image_url=None,
                     secondary_image_data=None, secondary_image_url=None,
                     content_type="ai", width=None, height=None,
                     file_size=None, date=None, prompt_hint=None, source_hashtag=None,
                     common_hashtags=(), max_hashtags=MAX_HASHTAGS, video_frame_count=0):
    """Builds caption with hashtags, AI body and optional prompt block."""

    safe_tags = _clean_caption_tags(_safe_tags(tags))

    body_text = _generate_ai_body(
        content_type=content_type,
        rating=rating,
        likes=likes,
        safe_tags=safe_tags,
        tech_block="",
        image_data=image_data,
        image_url=image_url,
        secondary_image_data=secondary_image_data,
        secondary_image_url=secondary_image_url,
        video_frame_count=video_frame_count,
    )

    selected_hashtags = list(common_hashtags)
    if source_hashtag:
        selected_hashtags.append(source_hashtag)
    fixed_tags = {tag.lower() for tag in selected_hashtags}
    topic_tags = [tag for tag in safe_tags if tag not in fixed_tags]
    selected_hashtags.extend(
        _select_hashtags_with_diversity(topic_tags, max_hashtags - len(selected_hashtags))
    )
    hashtags = " ".join(f"#{t}" for t in selected_hashtags) if selected_hashtags else ""

    caption = _assemble_caption(
        style="",
        content_type=content_type,
        title_line="",
        tech_block="",
        body_text=body_text,
        style_block="",
        hashtags=hashtags,
        footer=CHANNEL_LINKS,
        safe_tags=safe_tags,
        width=width,
        height=height,
    )

    return _inject_prompt_block(caption, prompt_hint)
