"""Shared immutable metadata and source proposals, independent of network clients."""
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class SourceItem:
    provider: str
    canonical_url: str
    item_id: str = ""
    title: str = ""
    uploader: str = ""
    duration: float | None = None
    track: str = ""
    artist: str = ""
    album: str = ""
    availability: str = "nicht angegeben"

    def context(self): return {
        "provider": self.provider,
        "id": self.item_id,
        "title": self.title,
        "channel": self.uploader,
        "duration": self.duration,
        "track": self.track,
        "artist": self.artist,
        "album": self.album
    }


@dataclass(frozen=True)
class Metadata:
    title: str = ""
    artist: str = ""
    albumartist: str = ""
    album: str = ""
    release_type: str = ""
    track: int | None = None
    track_count: int | None = None
    disc: int | None = None
    disc_count: int | None = None
    date: str = ""
    apple_id: str = ""
    shazam_id: str = ""
    duration: float = 0
    notes: tuple[str, ...] = ()
    source: str = "Shazam"
    album_source: str = "keine eindeutige Veröffentlichung"

    def __post_init__(self): object.__setattr__(self, "notes", tuple(self.notes))

    @property
    def identified(self): return bool((self.albumartist or self.artist).strip() and self.title.strip())


@dataclass(frozen=True)
class Candidate:
    key: str
    metadata: Metadata
    evidence: str
    eligible: bool = False
    provenance: tuple[tuple[str, str], ...] = ()
    target: Path | None = None
    unavailable: str = ""

    @property
    def selectable(self): return self.metadata.identified and self.target is not None and not self.unavailable


@dataclass(frozen=True)
class SourceResult:
    source: str
    status: str
    detail: str
    candidates: tuple[Candidate, ...] = ()


def source_candidates(prefix, items):
    return tuple(
        replace(item, key=prefix if len(items) == 1 else f"{prefix}{index}") for index, item in enumerate(items, 1)
    )
