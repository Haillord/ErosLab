"""Public discovery sources for the ErosLab Games post pool."""

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup


STEAM_SEXUAL_CONTENT_TAG = "12095"
STEAM_HENTAI_TAG = "9130"
STEAM_VISUAL_NOVEL_TAG = "3799"
STEAM_UPCOMING = (
    "https://store.steampowered.com/search/?filter=comingsoon&category1=998"
    f"&tags={STEAM_SEXUAL_CONTENT_TAG}&ignore_preferences=1&l=english"
)
STEAM_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
STEAM_APP_DETAILS = "https://store.steampowered.com/api/appdetails"
STEAM_CDN_HOSTS = ("steamstatic.com", "akamaihd.net")
GEMATSU_FEED = "https://www.gematsu.com/feed"
UNREAL_FEED = "https://forums.unrealengine.com/c/community/showcase/154.rss"
MODDB_FEEDS = ("https://rss.moddb.com/headlines/feed/rss.xml", "https://rss.moddb.com/news/feed/rss.xml")
NEXUS_GRAPHQL = "https://api.nexusmods.com/v2/graphql"
NEXUS_MODS_QUERY = """
query RecentAdultMods($filter: ModsFilter) {
  mods(filter: $filter, count: 30, sort: [
    { endorsements: { direction: DESC } },
    { downloads: { direction: DESC } }
  ]) {
    nodes {
      adultContent createdAt modId name summary pictureUrl thumbnailUrl endorsements
      game { domainName name }
      modCategory { name }
    }
  }
}
"""
ORZGK_PRODUCTS = "https://www.orzgk.com/wp-json/wc/store/v1/products"
# OrzGK's published OStatus taxonomy: open pre-order and the adult product features.
ORZGK_PREORDER = 10029
ORZGK_ADULT_FEATURES = (10128, 10125, 10269)
SMILEGATE_NEWS = "https://newsroom.smilegate.com/bbs/board.php?bo_table=eng"
GOOD_SMILE_STORE = "https://www.goodsmile.com/en"
BLUESKY_FEED = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"

ANNOUNCEMENT = re.compile(
    r"\b(announc\w*|reveal\w*|trailer|demo|beta|playtest|launch\w*|release\w*|"
    r"gameplay|showcase|update|expansion)\b", re.IGNORECASE,
)
MOD_MILESTONE = re.compile(
    r"\b(out now|now available|release[sd]?|launch(?:es|ed)?|announc(?:ed|ement)|"
    r"trailer|demo|public beta|major update)\b", re.IGNORECASE,
)
MOD_FEATURE = re.compile(
    r"\b(total conversion|standalone|fan[- ]?(?:made|remake|game)|overhaul|"
    r"remake|remaster|expansion|(?:new|full|original) (?:campaign|chapter|story|"
    r"missions?|locations?|levels?))\b", re.IGNORECASE,
)
MOD_MINOR = re.compile(r"\b(hot[- ]?fix|minor update|bugfix|trainer|save editor)\b", re.IGNORECASE)
CHANNEL_TOPIC = re.compile(
    r"🔞|(?<!\w)(?:18\s*\+|(?:nsfw|hentai|eroge|erotic|lewd\w*|"
    r"adult[- ]only|adult[- ]content|sexual[- ]content|nudity|fan[- ]?service|"
    r"bikini|swimsuit|lingerie|boudoir|bunny[- ](?:ver|outfit|suit)|"
    r"(?:breast|bust|butt|body jiggle) physics|"
    r"эротик\w*|хентай\w*|фан[- ]?сервис\w*|купальник\w*|бикини)\b)",
    re.IGNORECASE,
)
NEGATED_TOPIC = re.compile(
    r"\b(?:no|without|does not contain|doesn’t contain|doesn't contain|free of)\s+"
    r"(?:any\s+)?(?:nsfw(?:\s+content)?|sexual content|adult content|nudity)\b", re.IGNORECASE,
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
    "ytimg.com", "bsky.app", "moddb.com", "itch.io", "itch.zone", "d3kjluh73b9h9o.cloudfront.net",
    "nexusmods.com", "orzgk.com",
)
ARTICLE_VIDEO_HOSTS = (
    "steampowered.com", "steamcommunity.com", "gematsu.com", "unrealengine.com",
    "goodsmile.com", "smilegate.com", "moddb.com",
)
logger = logging.getLogger(__name__)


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


def fits_channel(item):
    source_text = " ".join((item["title"], item["description"][:1500], *item["tags"]))
    return bool(CHANNEL_TOPIC.search(NEGATED_TOPIC.sub("", source_text)))


def video_links(page, url, *, asset_hosts=MEDIA_DOMAINS, extra_urls=()):
    mp4 = stream = trailer = None
    links = list(extra_urls)
    for node in page.select(
        'video[src], source[src], iframe[src], a[href], [data-video_embed], [data-mp4-source], '
        'meta[property^="og:video"], meta[name="twitter:player:stream"]'
    ):
        href = (node.get("data-mp4-source") or node.get("src") or node.get("content")
                or node.get("data-video_embed") or node.get("href"))
        if href:
            links.append(href)
    for link in links:
        candidate = urljoin(url, link)
        parts = urlsplit(candidate)
        path = parts.path.lower()
        if _host_is(candidate, asset_hosts):
            if not mp4 and path.endswith(".mp4"):
                mp4 = candidate
            elif not stream and path.endswith(".m3u8"):
                stream = candidate
        if not trailer and _host_is(candidate, ("youtube.com", "youtube-nocookie.com", "youtu.be", "vimeo.com")):
            if (path.startswith(("/embed/", "/shorts/", "/video/")) or path == "/watch"
                    or parts.hostname == "youtu.be" or (_host_is(candidate, ("vimeo.com",)) and path.strip("/").isdigit())):
                trailer = candidate
    return mp4 or stream, trailer


def article_video_links(session, url):
    if not _host_is(url, ARTICLE_VIDEO_HOSTS):
        return None, None
    page = BeautifulSoup(_document(session, url).content, "html.parser")
    return video_links(page, url)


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
    video, trailer = video_links(page, url)
    return _item(url, title, description, [image] if meta.get("og:image") else [], tags, trailer, video)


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
        feed_enclosures = [node.get("url") for node in entry.findall("{*}enclosure") + entry.findall(".//{*}content")]
        video, trailer = video_links(body, url, extra_urls=(link for link in feed_enclosures if link))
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
    for link in page.select('a.search_result_row[href*="/app/"]'):
        href = urljoin(STEAM_UPCOMING, link["href"])
        app = STEAM_APP.match(urlsplit(href).path)
        tag_ids = set(re.findall(r"\d+", link.get("data-ds-tagids", "")))
        if not app or not _host_is(href, ("steampowered.com",)):
            continue
        if STEAM_SEXUAL_CONTENT_TAG in tag_ids:
            steam_tag = "Sexual Content"
        elif STEAM_HENTAI_TAG in tag_ids:
            steam_tag = "Hentai"
        else:
            continue
        url = f"https://store.steampowered.com/app/{app[1]}/"
        if url in seen:
            continue
        seen.add(url)
        title_node = link.select_one(".title")
        title = title_node.get_text(" ", strip=True) if title_node else (app[2] or "").replace("_", " ")
        if title:
            game = _item(url, title, tags=("steam", steam_tag.lower().replace(" ", "-")))
            game["is_visual_novel"] = STEAM_VISUAL_NOVEL_TAG in tag_ids
            game["steam_app_id"] = app[1]
            yield game


def steam_app_media(session, app_id):
    response = session.get(STEAM_APP_DETAILS, params={"appids": app_id, "l": "english"}, timeout=10)
    response.raise_for_status()
    app = response.json().get(app_id, {})
    data = (app.get("data") or {}) if app.get("success") else {}
    screenshots = dict.fromkeys(
        shot["path_full"] for shot in (data.get("screenshots") or ())
        if shot.get("path_full") and _host_is(shot["path_full"], STEAM_CDN_HOSTS)
    )
    cover = data.get("header_image") or ""
    movies = sorted(data.get("movies") or (), key=lambda movie: not movie.get("highlight"))
    direct_videos = []
    streams = []
    for movie in movies[:2]:
        mp4 = movie.get("mp4") or {}
        for quality in ("max", "480"):
            candidate = mp4.get(quality) or ""
            if _host_is(candidate, STEAM_CDN_HOSTS) and urlsplit(candidate).path.endswith(".mp4"):
                direct_videos.append(candidate)
        hls = movie.get("hls_h264") or ""
        if _host_is(hls, STEAM_CDN_HOSTS) and urlsplit(hls).path.endswith(".m3u8"):
            streams.append(hls)
    description = (
        _plain(data.get("short_description"))
        or _plain(data.get("about_the_game"))
        or _plain(data.get("detailed_description"))
    )
    return {
        "screenshots": [[url] for url in list(screenshots)[:6]],
        "cover": [[cover]] if _host_is(cover, STEAM_CDN_HOSTS) else [],
        "direct_videos": list(dict.fromkeys(direct_videos)),
        "streams": streams,
        "description": description,
    }


def hls_renditions(session, url, asset_hosts=MEDIA_DOMAINS):
    lines = [line.strip() for line in _document(session, url).text.splitlines() if line.strip()]
    audio = {}
    variants = []
    for line, following in zip(lines, lines[1:] + [""]):
        if line.startswith("#EXT-X-MEDIA:TYPE=AUDIO"):
            group = re.search(r'GROUP-ID="([^"]+)"', line)
            path = re.search(r'URI="([^"]+)"', line)
            if group and path:
                audio_url = urljoin(url, path[1])
                if _host_is(audio_url, asset_hosts):
                    audio.setdefault(group[1], audio_url)
        if not line.startswith("#EXT-X-STREAM-INF:") or not following or following.startswith("#"):
            continue
        resolution = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
        group = re.search(r'AUDIO="([^"]+)"', line)
        video_url = urljoin(url, following)
        if _host_is(video_url, asset_hosts):
            quality = min(map(int, resolution.groups())) if resolution else 0
            variants.append((quality, video_url, group[1] if group else None))
    # Prefer 720p, then 480p if the first rendition is too large for Telegram.
    preferred = sorted((variant for variant in variants if 480 <= variant[0] <= 720), reverse=True)
    if not preferred:
        preferred = sorted(variants, key=lambda variant: abs(variant[0] - 720))
    if not variants and any(line.startswith("#EXTINF:") for line in lines):
        return [(0, url, None)]
    return [(quality, video_url, audio.get(group)) for quality, video_url, group in preferred[:2]]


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


def orzgk_items(session, history):
    cutoff = datetime.now(timezone.utc) - timedelta(days=14)
    seen = set(history)
    for feature in ORZGK_ADULT_FEATURES:
        try:
            response = session.get(ORZGK_PRODUCTS, params={
                "after": cutoff.strftime("%Y-%m-%dT%H:%M:%S"),
                "date_column": "date_gmt",
                "order": "desc",
                "orderby": "date",
                "per_page": 40,
                "_unstable_tax_ostatus": f"{ORZGK_PREORDER},{feature}",
                "_unstable_tax_ostatus_operator": "and",
            }, timeout=10)
            response.raise_for_status()
            products = response.json()
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 429:
                raise
            logger.warning("Skipping OrzGK product group: %s", error)
            continue
        except (requests.RequestException, ValueError) as error:
            logger.warning("Skipping unavailable OrzGK product group: %s", type(error).__name__)
            continue

        for product in products:
            title = _plain(product.get("name"))
            url = product.get("permalink") or ""
            if not title or not _host_is(url, ("orzgk.com",)) or not product.get("is_in_stock"):
                continue
            path = urlsplit(url).path.rstrip("/")
            if not re.fullmatch(r"/product/[^/]+", path):
                continue
            url = f"https://www.orzgk.com{path}/"
            if url in seen:
                continue
            categories = product.get("categories") or ()
            if not any(
                urlsplit(category.get("link") or "").path.startswith("/product-category/from/video-game/")
                or GAME_MERCH.search(_plain(category.get("name")))
                or re.fullmatch(r"pok[eé]mon|five nights at freddy.s|fnaf", _plain(category.get("name")), re.IGNORECASE)
                for category in categories
            ):
                continue
            detail = " ".join(_plain(product.get(field)) for field in ("short_description", "description")).strip()
            description = f"Открыт предзаказ на {title}. {detail}"
            item = _item(url, title, description, [image.get("src") for image in product.get("images") or ()],
                         ("figures", "pre-order", "adult-content"))
            if item["images"]:
                seen.add(url)
                yield item


def moddb_items(session, history):
    seen = set(history)
    for feed_url in MODDB_FEEDS:
        try:
            for item in _rss_items(session, feed_url, ("moddb.com",), ("mods",), days=7):
                url = item["url"]
                title = item["title"]
                if url in seen or not re.match(r"^/mods/[^/]+(?:/|$)", urlsplit(url).path):
                    continue
                if MOD_MINOR.search(title) or not (
                    MOD_MILESTONE.search(title) or MOD_FEATURE.search(f"{title} {item['description']}")
                ):
                    continue
                seen.add(url)
                item["source_label"] = "ModDB"
                yield item
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 429:
                raise
        except (requests.RequestException, ElementTree.ParseError):
            continue


def nexus_mod_items(session, history):
    headers = {"Application-Name": "ErosLab Games", "Application-Version": "1.0"}
    seen = set(history)
    for days in (7, 30):
        earliest = datetime.now(timezone.utc) - timedelta(days=days)
        filters = {
            "adultContent": [{"value": True, "op": "EQUALS"}],
            "createdAt": [{"value": str(int(earliest.timestamp())), "op": "GTE"}],
            "endorsements": [{"value": 5, "op": "GTE"}],
        }
        response = session.post(
            NEXUS_GRAPHQL, headers=headers,
            json={"query": NEXUS_MODS_QUERY, "variables": {"filter": filters}},
            timeout=10, allow_redirects=False,
        )
        response.raise_for_status()
        if response.status_code != 200:
            logger.warning("Skipping Nexus Mods: unexpected HTTP %s", response.status_code)
            return
        result = response.json()
        if result.get("errors"):
            logger.warning("Skipping Nexus Mods: API rejected the adult mod search")
            return
        nodes = ((result.get("data") or {}).get("mods") or {}).get("nodes") or []
        for mod in nodes:
            game = mod["game"]
            domain, mod_id = game["domainName"], mod["modId"]
            name, category = _plain(mod["name"]), (mod.get("modCategory") or {}).get("name", "")
            if (
                mod.get("adultContent") is not True or not _fresh(_dated(mod["createdAt"]), days)
                or mod["endorsements"] < 5 or not name
                or not re.fullmatch(r"[a-z0-9-]+", domain)
                or MOD_MINOR.search(name)
                or re.fullmatch(r"utilities|modders resources|translations|patches|bug fixes", category, re.IGNORECASE)
            ):
                continue
            url = f"https://www.nexusmods.com/{domain}/mods/{mod_id}"
            if url in seen:
                continue
            item = _item(url, f"{name} · {game['name']}", _plain(mod.get("summary")),
                         [mod.get("pictureUrl") or mod.get("thumbnailUrl")], ("mods", "nexus-mods", "adult-content"))
            if item["images"]:
                seen.add(url)
                item["source_label"] = "Nexus Mods"
                yield item


def youtube_items(session):
    channels = (os.environ.get("GAMES_YOUTUBE_CHANNELS") or "UC-2Y8dQb0S6DtpxNgAKoJKA").split(",")
    for channel in channels[:5]:
        if not re.fullmatch(r"UC[\w-]{22}", channel.strip(), re.ASCII):
            continue
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel.strip()}"
        for item in _rss_items(session, url, ("youtube.com",), ("trailer",), ANNOUNCEMENT):
            item["source_label"] = "YouTube"
            yield item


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
            embed = post.get("embed") or {}
            embed = embed.get("media", embed)
            images = [image.get("thumb") for image in embed.get("images", [])]
            playlist = embed.get("playlist") or ""
            video = playlist if _host_is(playlist, ("video.bsky.app",)) else None
            if video:
                images.append(embed.get("thumbnail"))
            if images or video:
                url = f"https://bsky.app/profile/{handle}/post/{uri.rsplit('/', 1)[-1]}"
                detail = " ".join(re.sub(r"https?://\S+|#\w+", "", text).split())
                title = f"Косплей от {author.get('displayName') or handle}"
                if detail:
                    title = f"{title} · {detail[:60]}"
                yield _item(url, title, text, images, ("cosplay",), video=video)


def external_game_sources(session, history):
    return {
        "steam": lambda: steam_items(session, history),
        "publisher": lambda: publisher_items(session),
        "gematsu": lambda: _rss_items(session, GEMATSU_FEED, ("gematsu.com",), ("gaming-news",), ANNOUNCEMENT),
        "unreal": lambda: _rss_items(session, UNREAL_FEED, ("unrealengine.com",), ("unreal-engine",), days=7),
        "moddb": lambda: moddb_items(session, history),
        "nexus": lambda: nexus_mod_items(session, history),
        "merch": lambda: merch_items(session),
        "orzgk": lambda: orzgk_items(session, history),
        "youtube": lambda: youtube_items(session),
        "cosplay": lambda: cosplay_items(session),
    }
