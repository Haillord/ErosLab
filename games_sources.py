"""Public discovery sources for the ErosLab Games post pool."""

import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup


STEAM_UPCOMING = "https://store.steampowered.com/explore/upcoming/"
STEAM_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
GEMATSU_FEED = "https://www.gematsu.com/feed"
UNREAL_FEED = "https://forums.unrealengine.com/c/community/showcase/154.rss"
SMILEGATE_NEWS = "https://newsroom.smilegate.com/bbs/board.php?bo_table=eng"
GOOD_SMILE_STORE = "https://www.goodsmile.com/en"
BLUESKY_FEED = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"

ANNOUNCEMENT = re.compile(
    r"\b(announc\w*|reveal\w*|trailer|demo|beta|playtest|launch\w*|release\w*|"
    r"gameplay|showcase|update|expansion)\b", re.IGNORECASE,
)
GAME_MERCH = re.compile(
    r"\b(genshin|honkai|nikke|nier|persona|zelda|diablo|warcraft|baldur|atelier|"
    r"ahri|arcane|caitlyn|valorant|elden ring|street fighter|stellar blade|wuthering waves|"
    r"blue archive|arknights|cyberpunk|2b|nangong yu|aoko aozaki|silence suzuka|"
    r"nendoroid (?:david|lucy|rebecca))\b", re.IGNORECASE,
)
STEAM_APP = re.compile(r"^/app/(\d+)(?:/([^/]+))?")
MEDIA_DOMAINS = (
    "steamstatic.com", "akamaihd.net", "gematsu.com", "unrealengine.com",
    "epicgames.com", "goodsmile.com", "goodsmile.info", "smilegate.com",
    "ytimg.com", "bsky.app", "d3kjluh73b9h9o.cloudfront.net",
)


def _host_is(url, domains):
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and parts.username is None and any(
        host == domain or host.endswith(f".{domain}") for domain in domains
    )


def _document(session, url):
    response = session.get(url, timeout=8)
    response.raise_for_status()
    return response


def _plain(html):
    return BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)


def _dated(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    return date if date.tzinfo else date.replace(tzinfo=timezone.utc)


def _fresh(date, days):
    now = datetime.now(timezone.utc)
    return date is not None and now - timedelta(days=days) <= date <= now + timedelta(hours=2)


def _item(url, title, description="", images=(), tags=(), trailer=None, video=None):
    allowed_images = dict.fromkeys(
        image for image in images if image and _host_is(image, MEDIA_DOMAINS)
    )
    return {
        "url": url, "title": title, "description": description,
        "images": [[image] for image in list(allowed_images)[:4]],
        "video": video, "trailer": trailer, "tags": list(tags),
        "external": True, "is_visual_novel": False,
    }


def _page_item(session, url, title="", description="", tags=()):
    page = BeautifulSoup(_document(session, url).content, "html.parser")
    meta = {node.get("property"): node.get("content") for node in page.select("meta[property][content]")}
    heading = page.select_one(".apphub_AppName, h1")
    title = title or (heading.get_text(" ", strip=True) if heading else "") or meta.get("og:title", "")
    description_node = page.select_one('meta[name="description"]')
    description = description or _plain(
        meta.get("og:description") or (description_node.get("content") if description_node else "")
    )
    image = urljoin(url, meta.get("og:image") or "")
    return _item(url, title, description, [image] if meta.get("og:image") else [], tags)


def _rss_items(session, feed_url, hosts, tags, match=None, days=3):
    root = ElementTree.fromstring(_document(session, feed_url).content)
    for entry in root.findall("./channel/item") + root.findall("./{*}entry"):
        title = _plain(entry.findtext("{*}title"))
        url = entry.findtext("{*}link") or ""
        if not url.strip():
            url = next((node.get("href", "") for node in entry.findall("{*}link")
                        if node.get("rel", "alternate") == "alternate"), "")
        url = url.strip()
        if not title or not _host_is(url, hosts) or (match and not match.search(title)):
            continue
        published = entry.findtext("{*}pubDate") or entry.findtext("{*}published") or ""
        if not _fresh(_dated(published), days):
            continue
        html = entry.findtext("{*}description") or entry.findtext("{*}content") or ""
        body = BeautifulSoup(html, "html.parser")
        images = [node.get("url") for node in entry.findall(".//{*}thumbnail")]
        images.extend(urljoin(url, node["src"]) for node in body.select("img[src]"))
        trailer = None
        video = None
        for node in body.select("video[src], source[src], iframe[src], a[href]"):
            media_url = urljoin(url, node.get("src") or node.get("href") or "")
            if not video and _host_is(media_url, MEDIA_DOMAINS) and urlsplit(media_url).path.lower().endswith(".mp4"):
                video = media_url
            if not trailer and _host_is(media_url, ("youtube.com", "youtube-nocookie.com", "youtu.be", "vimeo.com")):
                parts = urlsplit(media_url)
                if parts.path.startswith(("/embed/", "/shorts/")) or parts.path == "/watch" or parts.hostname == "youtu.be":
                    trailer = media_url
        yield _item(url, title, body.get_text(" ", strip=True), images, tags, trailer, video)


def steam_items(session, history):
    app_ids = []
    for url in reversed(history):
        if _host_is(url, ("steampowered.com",)) and (app := STEAM_APP.match(urlsplit(url).path)):
            if app[1] not in app_ids:
                app_ids.append(app[1])
        if len(app_ids) == 3:
            break
    for app_id in app_ids:
        try:
            response = session.get(STEAM_NEWS, params={"appid": app_id, "count": 3,
                                   "maxlength": 900, "feeds": "steam_community_announcements"}, timeout=5)
        except requests.RequestException:
            continue
        if response.status_code == 429:
            break
        if not response.ok:
            continue
        for news in response.json().get("appnews", {}).get("newsitems", []):
            url, title, posted = news.get("url", ""), news.get("title", ""), news.get("date")
            if (title and isinstance(posted, int) and _host_is(url, ("steampowered.com", "steamcommunity.com"))
                    and _fresh(datetime.fromtimestamp(posted, timezone.utc), 3)):
                yield _item(url, title, _plain(news.get("contents")), tags=("steam",))

    page = BeautifulSoup(_document(session, STEAM_UPCOMING).content, "html.parser")
    seen = set(history)
    for link in page.select('a[href*="/app/"]'):
        href = urljoin(STEAM_UPCOMING, link["href"])
        app = STEAM_APP.match(urlsplit(href).path)
        if not app or not _host_is(href, ("steampowered.com",)):
            continue
        url = f"https://store.steampowered.com/app/{app[1]}/"
        if url in seen:
            continue
        seen.add(url)
        image = link.select_one("img[src]")
        title = (app[2] or "").replace("_", " ")
        if title:
            images = [urljoin(url, image["src"])] if image else []
            yield _item(url, title, f"{title} входит в список ближайших релизов Steam.", images, ("steam",))


def publisher_items(session):
    page = BeautifulSoup(_document(session, SMILEGATE_NEWS).content, "html.parser")
    for heading in page.select('h2 a[href*="/eng/"], h3 a[href*="/eng/"]'):
        url = urljoin(SMILEGATE_NEWS, heading["href"])
        match = re.fullmatch(r"/eng/(\d{10})/?", urlsplit(url).path)
        title = heading.get_text(" ", strip=True)
        if match and title and _host_is(url, ("smilegate.com",)):
            if _fresh(datetime.fromtimestamp(int(match[1]), timezone.utc), 7):
                yield _page_item(session, url, title, tags=("gaming-news",))


def merch_items(session):
    page = BeautifulSoup(_document(session, GOOD_SMILE_STORE).content, "html.parser")
    seen = set()
    for link in page.select('a[href*="/en/product/"]'):
        url = urljoin(GOOD_SMILE_STORE, link["href"])
        title = link.get_text(" ", strip=True)
        match = re.match(r"/en/product/(\d+)(?:/|$)", urlsplit(url).path)
        if not match or match[1] in seen or not GAME_MERCH.search(title) or not _host_is(url, ("goodsmile.com",)):
            continue
        seen.add(match[1])
        yield _page_item(session, f"https://www.goodsmile.com/en/product/{match[1]}", tags=("figures",))


def youtube_items(session):
    channels = (os.environ.get("GAMES_YOUTUBE_CHANNELS") or "UC-2Y8dQb0S6DtpxNgAKoJKA").split(",")
    for channel in channels[:5]:
        if not re.fullmatch(r"UC[\w-]{22}", channel.strip(), re.ASCII):
            continue
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel.strip()}"
        yield from _rss_items(session, url, ("youtube.com",), ("trailer",), ANNOUNCEMENT)


def cosplay_items(session):
    accounts = (os.environ.get("GAMES_COSPLAY_ACCOUNTS") or "shinox.bsky.social,valnikacosplay.bsky.social").split(",")
    for account in accounts[:5]:
        response = session.get(BLUESKY_FEED, params={"actor": account.strip(), "limit": 10,
                               "filter": "posts_with_media"}, timeout=7)
        response.raise_for_status()
        for entry in response.json().get("feed", []):
            post = entry.get("post", {})
            author = post.get("author", {})
            record = post.get("record", {})
            text = record.get("text", "")
            timestamp = record.get("createdAt", "")
            uri = post.get("uri", "")
            handle = author.get("handle", "")
            if (entry.get("reason") or handle != account.strip() or not text
                    or not _fresh(_dated(timestamp), 30)
                    or not re.search(r"\b(cosplay|cosplayer|costume|photoshoot)\b", text, re.IGNORECASE)
                    or not re.fullmatch(r"at://[^/]+/app\.bsky\.feed\.post/[a-zA-Z0-9._~-]+", uri)):
                continue
            images = post.get("embed", {}).get("images", [])
            if images:
                url = f"https://bsky.app/profile/{handle}/post/{uri.rsplit('/', 1)[-1]}"
                detail = " ".join(re.sub(r"https?://\S+|#\w+", "", text).split())
                title = f"Косплей от {author.get('displayName') or handle}"
                if detail:
                    title = f"{title} · {detail[:60]}"
                yield _item(url, title, text,
                            [image.get("thumb") for image in images], ("cosplay",))


def external_game_sources(session, history):
    return {
        "steam": lambda: steam_items(session, history),
        "publisher": lambda: publisher_items(session),
        "gematsu": lambda: _rss_items(session, GEMATSU_FEED, ("gematsu.com",), ("gaming-news",), ANNOUNCEMENT),
        "unreal": lambda: _rss_items(session, UNREAL_FEED, ("unrealengine.com",), ("unreal-engine",), days=7),
        "merch": lambda: merch_items(session),
        "youtube": lambda: youtube_items(session),
        "cosplay": lambda: cosplay_items(session),
    }
