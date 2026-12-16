"""Bounded iTunes requests and independent iTunes/YouTube proposals."""
from dataclasses import replace
import json
import re
import unicodedata
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import __version__
# Re-export the original imports for callers using metadata as the public entry point.
from .models import Candidate, Metadata, SourceResult, source_candidates
from .tools import ScriptError
from .diagnostics import DISABLED


def normalized(value):
    # Keep version words (live, remix, etc.); do not strip parentheses contents.
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold()))


def positive_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def query_itunes(endpoint, params, *, diagnostics=None):
    diag = diagnostics or DISABLED
    started = time.monotonic()
    diag.event("metadata", "query_started", endpoint=endpoint, params=params)
    request = Request(
        "https://itunes.apple.com/" + endpoint + "?" + urlencode(params),
        headers={"User-Agent": f"SongDownloader/{__version__}"}
    )
    try:
        with urlopen(request, timeout=15) as response:
            diag.event("metadata", "http_response", endpoint=endpoint, status=getattr(response, "status", None))
            document = json.load(response)

        if not isinstance(document, dict) or not isinstance(document.get("results"), list):
            diag.event(
                "metadata",
                "invalid_response",
                type=type(document).__name__,
                fields=list(document)[:40] if isinstance(document, dict) else []
            )
            raise ScriptError("iTunes liefert eine unerwartete Antwort.")

        diag.event("metadata", "query_finished", endpoint=endpoint, count=len(document["results"]), elapsed=time.monotonic() - started)
        return document["results"]
    except Exception as exc:
        diag.error("metadata", "query_failed", exc, endpoint=endpoint, elapsed=time.monotonic() - started)
        raise


def text(value): return value.strip() if isinstance(value, str) else ""


def source_proposal(video):
    provider = video.get("provider", "YouTube")
    key = "sc" if provider == "SoundCloud" else "yt"
    metadata = Metadata(
        title=text(video.get("track")),
        artist=text(video.get("artist")),
        album=text(video.get("album")),
        source=provider,
        album_source=provider,
        duration=video.get("duration") if isinstance(video.get("duration"), (int, float)) else 0
    )
    candidate = Candidate(
        key,
        metadata,
        "Strukturierte Quelldaten; keine akustische Bestätigung.",
        eligible=metadata.identified,
        provenance=tuple(
            (name, provider) for name in ("title", "artist", "album") if getattr(metadata, name)
        )
    )

    return SourceResult(
        provider,
        "results" if metadata.identified else "incomplete",
        "Anzeigetitel/Uploader sind nur Kontext, keine erfundenen Song-Tags.",
        (candidate,)
    )

# Compatibility entry point for existing YouTube-shaped callers.
def youtube_proposal(video): return source_proposal({**video, "provider": "YouTube"})


def matching_record(item, basis):
    if normalized(text(item.get("trackName"))) != normalized(basis.title): return "title_or_version_mismatch"
    if normalized(text(item.get("artistName"))) != normalized(basis.artist): return "artist_mismatch"

    milliseconds = item.get("trackTimeMillis")

    if basis.duration and isinstance(milliseconds, (int, float)) and not isinstance(milliseconds, bool):
        if abs(milliseconds / 1000 - basis.duration) > max(15, basis.duration * .1):
            return "duration_mismatch"
    return ""


def _itunes_metadata(item):
    """Convert one catalogue record without borrowing fields from other releases."""
    date = text(item.get("releaseDate"))
    album = text(item.get("collectionName"))
    metadata = Metadata(
        title=text(item.get("trackName")),
        artist=text(item.get("artistName")),
        albumartist=text(item.get("collectionArtistName")),
        album=album,
        release_type="single" if album.casefold().endswith(" - single") else "",
        track=positive_int(item.get("trackNumber")),
        track_count=positive_int(item.get("trackCount")),
        disc=positive_int(item.get("discNumber")),
        disc_count=positive_int(item.get("discCount")),
        date=date[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", date) else "",
        apple_id=str(item["trackId"]),
        source="iTunes",
        album_source="iTunes (eigene Veröffentlichung)"
    )
    return metadata


def _itunes_candidate(item, basis, audio_identity):
    """Keep matching and evidence separate from catalogue request orchestration."""
    metadata = _itunes_metadata(item)
    reason = matching_record(item, basis) if basis else "text_only"
    eligible = basis is not None and not reason and metadata.identified
    evidence = (
        "Shazam-gestützte Identität; passende Veröffentlichung." if audio_identity and eligible else
                f"Passend zu strukturierten {basis.source}-Daten; keine akustische Bestätigung." if eligible else
                "Nur Katalog/Textsuche; keine akustische Bestätigung."
    )
    warnings = {
        "title_or_version_mismatch": "Abweichender Titel oder andere Version.",
        "artist_mismatch": "Abweichender Künstler.",
        "duration_mismatch": "Abweichende Laufzeit."
    }

    if reason in warnings: evidence += " " + warnings[reason]
    candidate = Candidate(
        "",
        metadata,
        evidence,
        eligible,
        tuple(
            (name, "iTunes") for name in ("title", "artist", "albumartist", "album", "date", "track", "disc") if getattr(metadata, name)
        )
    )
    return candidate, reason


def _supplement_albumartist(candidates, diag):
    """Supplement at most one matching release, retaining failures as warnings."""
    matching = [index for index, (candidate, _) in enumerate(candidates) if candidate.eligible]
    if len(matching) != 1: return ""
    index = matching[0]
    candidate, item = candidates[index]
    if candidate.metadata.albumartist:return ""
    options = {"diagnostics": diag} if diag.enabled else {}

    try:
        albums = query_itunes(
            "lookup",
            {
                "id": item["collectionId"],
                "entity": "album",
                "country": "US"
            },
            **options
        )
        albums = [
            album for album in albums[:25]
            if isinstance(album, dict)
               and album.get("wrapperType") == "collection"
               and album.get("collectionId") == item["collectionId"]
        ]
        if len(albums) == 1 and text(albums[0].get("artistName")):
            candidate = replace(
                candidate,
                metadata=replace(
                    candidate.metadata,
                    albumartist=text(albums[0]["artistName"])
                ),
                provenance=candidate.provenance + (("albumartist", "iTunes collection"),)
            )
            candidates[index] = (candidate, item)
    except Exception as exc:
        diag.error("metadata", "albumartist_failed", exc, collection_id=item["collectionId"])
        return f" Albumkünstler-Abfrage fehlgeschlagen: {exc}"
    return ""


def itunes_proposals(audio_identity, video, *, diagnostics=None):
    """One bounded song request plus at most one matching collection lookup."""
    diag = diagnostics or DISABLED
    options = {"diagnostics": diag} if diag.enabled else {}
    structured = source_proposal(video).candidates[0].metadata
    basis = audio_identity or (structured if structured.identified else None)
    params = {"country": "US", "entity": "song", "limit": 25}

    if audio_identity and audio_identity.apple_id:
        endpoint, params = "lookup", {**params, "id": audio_identity.apple_id}
    else:
        term = f"{basis.artist} {basis.title}".strip() if basis else text(video.get("title"))

        if not term: return SourceResult("iTunes", "not_queried", "Keine geeigneten Suchdaten vorhanden.")
        endpoint, params = "search", {**params, "term": term[:500]}

    try: records = query_itunes(endpoint, params, **options)
    except Exception as exc:
        diag.error("metadata", "catalogue_failed", exc)
        return SourceResult("iTunes", "technical_failure", f"iTunes nicht verfügbar: {exc}")
    candidates, seen, rejected = [], set(), 0

    # Even a malformed/oversized response cannot cause request fan-out.
    for item in records[:25]:
        if not isinstance(item, dict) or item.get("kind") != "song":
            rejected += 1
            diag.event("metadata", "candidate_rejected", reason="not_song_or_invalid_record")
            continue

        identity = (item.get("collectionId"), item.get("trackId"))

        if not all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in identity):
            rejected += 1
            diag.event("metadata", "candidate_rejected", reason="missing_identifiers")
            continue

        if identity in seen: continue

        seen.add(identity)
        candidate, reason = _itunes_candidate(item, basis, audio_identity)
        candidates.append((candidate, item))
        diag.event(
            "metadata",
            "candidate",
            catalogue_id=str(item["trackId"]),
            collection_id=item["collectionId"],
            reason=reason or "matching",
            metadata=candidate.metadata.__dict__
        )

    extra = _supplement_albumartist(candidates, diag)
    detail = f"{len(candidates)} verschiedene Vorschläge; {min(len(records), 25)} geprüft, Limit 25; {rejected} unbrauchbar."
    return SourceResult(
        "iTunes",
        "results" if candidates else "no_match",
        detail + extra,
        source_candidates("i", [candidate for candidate, _ in candidates])
    )
