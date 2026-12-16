"""Account-free Spotify title hints and explicitly chosen YouTube audio."""
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPException
import json
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__
from .diagnostics import DISABLED, clean_text
from .media import DownloadRejected
from .metadata import normalized
from .models import SourceItem
from .source_probe import Probe, base_arguments, probe
from .sources import source_item
from .terminal import display, terminal_width, wrap
from .tools import ScriptError, capture_json


@dataclass(frozen=True)
class SpotifyHint:
    item_id: str
    canonical_url: str
    title: str


@dataclass(frozen=True)
class VideoChoice:
    key: str
    source: Probe
    note: str = "Nur Titelsuche; Spotify-Interpret, Laufzeit und Aufnahmeversion sind nicht bekannt."


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class EmbedParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag == "iframe":
            self.sources.append(dict(attrs).get("src"))


def validate_hint(document, requested):
    if (not isinstance(document, dict) or document.get("provider_name") != "Spotify"
            or document.get("type") != "rich" or not isinstance(document.get("title"), str)
            or not document["title"].strip() or len(document["title"]) > 500):
        raise ScriptError("Spotify-Titelvorschau fehlt oder ist ungültig.")
    parser = EmbedParser()
    html = document.get("html", "")
    if isinstance(html, str):
        parser.feed(html)
    urls = parser.sources + ([document["iframe_url"]] if "iframe_url" in document else [])
    expected = "/embed/track/" + requested.item_id
    if not urls:
        raise ScriptError("Spotify-Vorschau bestätigt keine Track-ID.")
    for value in urls:
        if not isinstance(value, str):
            raise ScriptError("Spotify-Vorschau enthält eine ungültige Embed-URL.")
        url = urlsplit(value)
        if (url.scheme != "https" or url.hostname != "open.spotify.com" or url.port not in (None, 443)
                or url.username is not None or url.password is not None or url.path != expected):
            raise ScriptError("Spotify-Vorschau gehört nicht zum angeforderten Track.")
    return SpotifyHint(requested.item_id, requested.canonical_url, document["title"].strip())


def resolve_title(requested, *, diagnostics=None):
    """One documented public oEmbed request. No keys, login, cache or raw dump."""
    url = "https://open.spotify.com/oembed?" + urlencode({"url": requested.canonical_url})
    request = Request(url, headers={"User-Agent": f"SongDownloader/{__version__}", "Accept": "application/json"})
    started = time.monotonic()
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            chunks, size = [], 0
            while chunk := response.read1(4096):
                size += len(chunk)
                if size > 65536 or time.monotonic() - started > 20:
                    raise ScriptError("Spotify-Vorschau überschreitet Größen-/Zeitlimit.")
                chunks.append(chunk)
        result = validate_hint(json.loads(b"".join(chunks).decode("utf-8")), requested)
    except HTTPError as exc:
        status = exc.code
        retry = exc.headers.get("Retry-After", "") if exc.headers else ""
        exc.close()
        suffix = f" Später erneut versuchen; Retry-After: {retry} s." if status == 429 and retry.isdigit() and len(retry) <= 6 else ""
        raise ScriptError(f"Spotify-Titelvorschau nicht verfügbar (HTTP {status}).{suffix}") from None
    except (URLError, TimeoutError, OSError, HTTPException):
        raise ScriptError("Spotify-Titelvorschau: Netzwerkfehler oder Zeitüberschreitung; keine Suche gestartet.") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ScriptError("Spotify-Titelvorschau: ungültige Antwort; keine Suche gestartet.") from None
    if diagnostics:
        diagnostics.event("metadata", "spotify_hint", spotify_id=result.item_id, fields="title_only")
    return result


def compatible_title(wanted, actual):
    requested, found = normalized(wanted), normalized(actual)
    if not requested or (" " + requested + " ") not in (" " + found + " "):
        return "Videotitel passt nicht zum angefragten Titel."
    markers = {"live", "remix", "acoustic", "instrumental", "cover", "remaster", "remastered", "karaoke", "slowed", "sped", "nightcore"}
    extra = (set(found.split()) & markers) - set(requested.split())
    return "Andere/zusätzliche Versionsmerkmale: " + ", ".join(sorted(extra)) if extra else ""


def find_choices(hint, tools, *, diagnostics=None):
    diag = diagnostics or DISABLED
    # Search is a separate read-only boundary; detail probes remain restricted
    # to the single YouTube extractor. Never recursively search or fall back.
    item = SourceItem("YouTube", "")
    arguments = base_arguments(item, tools)
    arguments[arguments.index("--use-extractors") + 1] = "^youtube:search$"
    document = capture_json(arguments + ["--flat-playlist", "--skip-download", "--dump-single-json",
                                        "--playlist-end", "5", "--", "ytsearch5:" + hint.title])
    if (not isinstance(document, dict) or document.get("_type") != "playlist"
            or document.get("extractor_key") != "YoutubeSearch" or not isinstance(document.get("entries"), list)):
        raise ScriptError("YouTube-Suche lieferte keine gültige Suchliste.")
    choices, rejected, seen = [], [], set()
    for index, entry in enumerate(document["entries"][:5], 1):
        key = f"v{index}"
        if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{11}", entry["id"])
                or entry.get("ie_key", "Youtube") != "Youtube" or entry.get("_type", "url") not in ("url", "video")):
            rejected.append(f"{key}: ungültiger Einzelvideo-Treffer.")
            continue
        identifier = entry["id"]
        if identifier in seen:
            rejected.append(f"{key}: doppelter Video-Treffer.")
            continue
        seen.add(identifier)
        try:
            requested = source_item("https://www.youtube.com/watch?v=" + identifier)
            if entry.get("url") is not None:
                if not isinstance(entry["url"], str) or source_item(entry["url"]).canonical_url != requested.canonical_url:
                    raise ValueError("Unerwartete Treffer-URL.")
            source = probe(requested, tools, **({"diagnostics": diag} if diag.enabled else {}))
            reason = compatible_title(hint.title, source.item.title)
            if reason:
                rejected.append(f"{key}: {reason}")
                continue
            choices.append(VideoChoice(key, source))
        except (ScriptError, ValueError, TypeError) as exc:
            rejected.append(f"{key}: {clean_text(exc)}")
            # An outage/rate limit must not cause another five provider calls.
            if any(word in str(exc) for word in ("429", "Zeitlimit", "Zeitüberschreitung")):
                raise ScriptError("YouTube-Suche/Prüfung unterbrochen; keine automatische Wiederholung.") from None
    diag.event("metadata", "youtube_choices", spotify_id=hint.item_id, search_limit=5,
               candidates=[{"key": c.key, "youtube_id": c.source.item.item_id} for c in choices], rejected_count=len(rejected))
    return tuple(choices), tuple(rejected)


def select_audio(hint, choices, rejected=(), *, diagnostics=None):
    from .cli import interactive_terminal
    if not interactive_terminal():
        raise DownloadRejected("Quellenwahl erfordert ein interaktives Terminal; keine Pipe/NUL-Eingabe.")
    width = terminal_width(sys.stdout)
    lines = [f"Angefragt über Spotify: {hint.title}", hint.canonical_url,
             "Nur öffentliche Titelvorschau, keine Spotify-Interpret-/Album-/Laufzeitdaten oder Spotify-Tags.",
             "Tatsächliche Audioquelle: YouTube. Gleicher Titel bedeutet nicht gleiche Aufnahme."]
    for choice in choices:
        item = choice.source.item
        lines += [f"[{choice.key}] {display(item.title)}", f"Kanal: {display(item.uploader)}; Laufzeit: {item.duration if item.duration else 'unbekannt'} s",
                  item.canonical_url, choice.note]
    lines.extend(rejected)
    print("\n".join(part for line in lines for part in wrap(line, width)), flush=True)
    if not choices:
        raise DownloadRejected("Keine passenden verfügbaren YouTube-Treffer; nichts herunterladen.")
    by_key = {c.key: c for c in choices}
    while True:
        try:
            answer = input("Audioquelle wählen (v1–v5; n/Enter = abbrechen): ").strip().casefold()
        except EOFError:
            answer = ""
        if answer in {"", "n", "no", "nein"}:
            raise DownloadRejected("Quellenwahl abgelehnt; keine Mediendateien angelegt.")
        if answer in by_key:
            selected = by_key[answer].source
            if diagnostics:
                diagnostics.event("metadata", "audio_source_selected", spotify_id=hint.item_id,
                                  youtube_id=selected.item.item_id, key=answer)
            return selected
        print("Keine eindeutige verfügbare Quelle. Angezeigten v-Schlüssel wählen oder n.")
