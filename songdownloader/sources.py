"""Explicit public single-item URL dispatch; no redirects or authentication."""
import re
from urllib.parse import parse_qs, urlsplit

from .models import SourceItem


SOUNDCLOUD_TRACKING = frozenset(("si", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"))


def clean_video_url(value):
    """Keep the YouTube ID; discard radio, playlist, tracking and timestamps."""
    url = urlsplit(value.strip())
    host = (url.hostname or "").lower()
    parts = url.path.strip("/").split("/")
    ids = []
    if url.scheme not in {"http", "https"} or url.username is not None or url.password is not None or url.port not in (None, 80, 443):
        raise ValueError("Bitte eine vollständige öffentliche YouTube-Video-URL angeben.")
    if host in {"youtu.be", "www.youtu.be"} and len(parts) == 1:
        ids = parts
    elif host in {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com"}:
        if url.path.rstrip("/") == "/watch":
            ids = parse_qs(url.query).get("v", [])
        elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
            ids = [parts[1]]
    if len(ids) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{11}", ids[0]):
        raise ValueError("Der Link enthält keine einzelne YouTube-Video-ID (keine Playlist oder Kanal-URL).")
    return f"https://www.youtube.com/watch?v={ids[0]}"


def source_item(value):
    if any(ord(c) < 32 for c in value):
        raise ValueError("Quellen-URL enthält Steuerzeichen.")
    url = urlsplit(value.strip())
    host = (url.hostname or "").lower()
    if host == "open.spotify.com":
        if (url.scheme != "https" or url.username is not None or url.password is not None
                or url.port not in (None, 443) or url.fragment
                or not re.fullmatch(r"/track/[A-Za-z0-9]{22}/?", url.path)
                or set(parse_qs(url.query, keep_blank_values=True)) - {"si"}):
            raise ValueError("Spotify: direkte https://open.spotify.com/track/ID-URL erforderlich; keine Alben/Listen/Kurzlinks.")
        identifier = url.path.strip("/").split("/")[1]
        return SourceItem("Spotify", "https://open.spotify.com/track/" + identifier, identifier)
    if host in {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}:
        canonical = clean_video_url(value)
        return SourceItem("YouTube", canonical, canonical.rsplit("=", 1)[-1])
    if host not in {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"}:
        raise ValueError("Nur direkte öffentliche YouTube-/SoundCloud-URLs oder Spotify-Track-Titelvorlagen; keine Kurz-/Weiterleitungslinks.")
    if (url.scheme not in {"http", "https"} or url.username is not None or url.password is not None
            or url.port not in (None, 80, 443) or url.fragment):
        raise ValueError("SoundCloud: vollständige öffentliche Track-URL ohne Zugangsdaten/Fragment erforderlich.")
    parts = url.path.strip("/").split("/")
    reserved = {"sets", "stations", "tracks", "albums", "likes", "reposts", "popular-tracks", "discover", "you", "search", "stream", "upload", "charts"}
    if (len(parts) != 2 or any(not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts)
            or any(part.casefold() in reserved for part in parts)):
        raise ValueError("SoundCloud: nur einzelne öffentliche Tracks /ARTIST/TRACK; keine Sets/Profile/Privatlinks.")
    query = parse_qs(url.query, keep_blank_values=True)
    if set(query) - SOUNDCLOUD_TRACKING:
        raise ValueError("SoundCloud: unbekannte Parameter/Privattokens werden nicht akzeptiert.")
    return SourceItem("SoundCloud", "https://soundcloud.com/" + "/".join(parts))


def extractor(provider):
    return "^soundcloud$" if provider == "SoundCloud" else "^youtube$"


def required_tools(provider):
    return ("yt-dlp", "ffmpeg") + (("deno",) if provider in {"YouTube", "Spotify"} else ())
