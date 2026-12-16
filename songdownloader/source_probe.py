"""Read-only single-item probes and a frozen, in-memory audio selection."""
from dataclasses import dataclass, field, replace
import math
import re
from urllib.parse import urlsplit

from .models import SourceItem
from .sources import extractor, source_item
from .tools import ScriptError, capture_json


def text(value): return value.strip()[:2000] if isinstance(value, str) else ""


def duration(value):
    if value is None: return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ScriptError("Quellenprüfung: ungültige Laufzeit.")
    return float(value)


@dataclass(frozen=True)
class AudioFormat:
    format_id: str
    ext: str
    protocol: str
    url: str = field(repr=False)
    original: bool = False
    acodec: str = ""
    headers: tuple = field(default=(), repr=False)

    def document(self): return {
        "format_id": self.format_id,
        "ext": self.ext,
        "protocol": self.protocol,
        "url": self.url,
        "vcodec": "none",
        "acodec": self.acodec or None,
        "http_headers": dict(self.headers)
    }


@dataclass(frozen=True)
class Probe:
    item: SourceItem
    audio: AudioFormat

    # Construct an allowlist, never replay a raw extractor document. In
    # particular omit webpage_url/original_url: load-info-json must fail
    # rather than automatically re-extract a different provider result.
    def document(self): return {
        "id": self.item.item_id,
        "title": self.item.title or self.item.item_id,
        "extractor": self.item.provider.lower(),
        "extractor_key": self.item.provider,
        "duration": self.item.duration,
        "formats": [self.audio.document()]
    }


def base_arguments(item, tools):
    args = [
        tools["yt-dlp"],
        "--ignore-config",
        "--no-plugin-dirs",
        "--no-cache-dir",
        "--use-extractors",
        extractor(item.provider),
        "--no-playlist",
        "--no-js-runtimes",
        "--socket-timeout",
        "15",
        "--retries",
        "0",
        "--extractor-retries", "0",
            "--fragment-retries", "0", "--abort-on-unavailable-fragments",
            "--encoding", "utf-8", "--no-colors"]
    if item.provider == "YouTube":
        args += ["--js-runtimes", f"deno:{tools['deno']}"]
    return args


def checked_format(value):
    if not isinstance(value, dict):
        return None
    identifier = text(value.get("format_id"))
    note = text(value.get("format_note")).casefold()
    address = value.get("url")
    if not isinstance(address, str) or len(address) > 32000:
        return None
    try:
        url = urlsplit(address)
        url.port  # Validate malformed port syntax too, without restricting CDN ports.
    except ValueError:
        return None
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
            or url.password is not None or any(ord(c) < 32 for c in address)):
        return None
    if (value.get("is_preview") or "preview" in identifier.casefold() or "preview" in note
            or "snippet" in note or re.search(r"/(?:preview|playlist)/0/30/|/preview/", url.path)):
        return None
    if value.get("has_drm") or value.get("vcodec") != "none" or value.get("acodec") == "none":
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", identifier):
        return None
    ext = value.get("ext")
    protocol = value.get("protocol", url.scheme)
    if (not isinstance(ext, str) or not isinstance(protocol, str)
            or ext not in {"mp3", "m4a", "mp4", "webm", "opus", "ogg", "wav", "flac", "aac"}
            or protocol not in {"http", "https", "m3u8_native"}):
        return None
    headers = value.get("http_headers") or {}
    agent = headers.get("User-Agent") if isinstance(headers, dict) else None
    safe_headers = (("User-Agent", agent),) if isinstance(agent, str) and len(agent) < 1000 and agent.isprintable() else ()
    return AudioFormat(identifier, ext, protocol, address, identifier == "download", text(value.get("acodec")), safe_headers)


def validate_probe(document, requested):
    if (not isinstance(document, dict) or document.get("_type", "video") != "video"
            or "entries" in document or not isinstance(document.get("extractor_key"), str)
            or document["extractor_key"].casefold() != requested.provider.casefold()):
        raise ScriptError(f"{requested.provider}: Quellenprüfung lieferte keinen erlaubten einzelnen Track.")
    reported = document.get("extractor")
    if reported is not None and (not isinstance(reported, str) or reported.casefold() != requested.provider.casefold()):
        raise ScriptError("Quellenprüfung: widersprüchliche Extractor-Angaben.")
    identifier = document.get("id")
    pattern = r"[0-9]+" if requested.provider == "SoundCloud" else r"[A-Za-z0-9_-]{11}"
    if not isinstance(identifier, str) or not re.fullmatch(pattern, identifier) or (requested.item_id and identifier != requested.item_id):
        raise ScriptError(f"{requested.provider}: unerwartete oder geänderte Quellen-ID.")
    try:
        canonical = source_item(document.get("webpage_url", requested.canonical_url))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ScriptError("Quellenprüfung: unerwartete öffentliche Track-URL.") from exc
    if canonical.canonical_url != requested.canonical_url:
        raise ScriptError("Quellenprüfung: Track-URL wurde geändert; nichts herunterladen.")
    availability = document.get("availability")
    allowed = (None, "public") if requested.provider == "SoundCloud" else (None, "public", "unlisted")
    if availability not in allowed or document.get("is_private") or document.get("is_preview"):
        raise ScriptError(f"{requested.provider}: eingeschränkter, privater oder Vorschau-Track; kein Download.")
    if document.get("live_status") is not None and not isinstance(document["live_status"], str):
        raise ScriptError("Quellenprüfung: ungültiger Livestatus.")
    if document.get("is_live") or document.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
        raise ScriptError(f"{requested.provider}: laufende/geplante Streams werden nicht unterstützt.")
    formats = document.get("formats")
    if not isinstance(formats, list) or len(formats) > 1000:
        raise ScriptError(f"{requested.provider}: keine verwendbaren vollständigen Audioformate.")
    usable = [audio for value in formats if (audio := checked_format(value)) is not None]
    if not usable:
        raise ScriptError(f"{requested.provider}: nur Vorschau, geschütztes oder kein verwendbares vollständiges Audioformat.")
    selected = next((audio for audio in usable if audio.original), usable[-1])
    artists = document.get("artists")
    artist = text(document.get("artist"))
    if not artist and isinstance(artists, list) and all(isinstance(value, str) for value in artists):
        artist = "; ".join(filter(None, (text(value) for value in artists)))[:2000]
    item = replace(requested, item_id=identifier, title=text(document.get("title")),
                   uploader=text(document.get("channel") or document.get("uploader")),
                   track=text(document.get("track")), artist=artist, album=text(document.get("album")),
                   duration=duration(document.get("duration")), availability=availability or "nicht angegeben")
    return Probe(item, selected)


def probe(item, tools, *, diagnostics=None):
    document = capture_json(base_arguments(item, tools) + ["--skip-download", "--dump-single-json", "--format", "bestaudio", "--", item.canonical_url])
    result = validate_probe(document, item)
    if diagnostics:
        diagnostics.event("download", "source_checked", provider=result.item.provider, item_id=result.item.item_id,
                          duration=result.item.duration, format_id=result.audio.format_id, ext=result.audio.ext,
                          original=result.audio.original)
    return result
