"""Constrained relative filing templates; no expressions or filesystem writes."""
from pathlib import Path
import re
from string import Formatter


PLACEHOLDERS = frozenset(
    (
        "artist",
        "albumartist",
        "album",
        "title",
        "track_prefix",
        "disc_prefix",
        "year"
    )
)
LAYOUTS = ("album", "artist", "flat")


def component(value):
    text = re.sub(
        r'[<>:"/\\|?*\x00-\x1f\x7f]',
        "_",
        str(value)
    ).strip().rstrip(". ")

    if not text or text in {".", ".."}: text = "_"
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", text): text = "_" + text
    return text[:100].rstrip(". ")


def validate_template(template):
    if not isinstance(template, str): raise ValueError("path_template muss Text sein.")
    if not template: return template
    if (
            "\\" in template or
            ":" in template or
            template.startswith("/") or
            any(
                ord(c) < 32 or
                ord(c) == 127 for c in template
            ) or
            any(part in ("", ".", "..") for part in template.split("/")) or
            template.rstrip(". ").casefold().endswith(".mp3")
    ): raise ValueError("Vorlage muss relativ sein, / als Trenner und keine .mp3-Endung enthalten; keine leeren Teile oder ..")

    try:
        fields = []
        for literal, field, spec, conversion in Formatter().parse(template):

            if "{" in literal or "}" in literal:
                raise ValueError("Escaped braces are not supported")

            if field is not None:
                if field not in PLACEHOLDERS or spec or conversion: raise ValueError("Unknown placeholder or formatting")
                fields.append(field)

        if "title" not in fields: raise ValueError("Title required")
    except ValueError as exc: raise ValueError(
        "Vorlage benötigt {title}; erlaubt: " + ", ".join(sorted(PLACEHOLDERS))
    ) from exc
    return template


def relative_path(
        metadata,
        layout,
        template,
        sanitize
):
    artist = sanitize(metadata.albumartist or metadata.artist)
    album = "single" if metadata.release_type == "single" else sanitize(metadata.album or "single")
    prefix = f"{metadata.track:02d}- " if metadata.track else ""
    filename = sanitize(prefix + metadata.title) + ".mp3"
    if not template:
        if layout == "album": return Path(artist) / album / filename
        if layout == "artist": return Path(artist) / filename
        if layout == "flat": return Path(filename)
        raise ValueError("Unbekanntes Ablageschema.")

    validate_template(template)
    values = {
        "artist": sanitize(metadata.artist) if metadata.artist else "",
        "albumartist": artist,
        "album": album,
        "title": sanitize(metadata.title),
        "track_prefix": prefix,
        "disc_prefix": f"{metadata.disc}- " if metadata.disc else "",
        "year": metadata.date[:4] if re.match(r"^\d{4}(?:-|$)", metadata.date) else ""
    }
    parts = []

    for part in template.split("/"):
        rendered = part.format_map(values)
        if not rendered.strip(". "):
            raise ValueError("Vorlage ergibt einen leeren Pfadteil; optionale Werte in einen Dateinamen einbetten.")
        parts.append(sanitize(rendered))
    return Path(*parts[:-1]) / (parts[-1] + ".mp3")
