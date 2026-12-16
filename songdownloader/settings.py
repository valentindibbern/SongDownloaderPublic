"""Public settings and CLI definitions shared by parsing, validation and help."""
from dataclasses import dataclass
from pathlib import Path

from .filing import LAYOUTS, validate_template


@dataclass(frozen=True)
class Setting:
    key: str
    flag: str
    default: str
    kind: str
    help: str


SETTINGS = (
    Setting("audio_quality", "--audio-quality", "0", "quality", "MP3-VBR 0–9 oder Bitrate, z. B. 192K"),
    Setting("output", "--output", "", "folder", "Ausgabeordner (Standard: Musikordner)"),
    Setting("downloads", "--downloads", "", "folder", "Downloadordner (Standard: Ausgabe/downloads)"),
    Setting("layout", "--layout", "album", "layout", "Ablage: album, artist oder flat"),
    Setting("path_template", "--path-template", "", "template", "Relative Vorlage mit {title}, ohne .mp3"),
    Setting("tools.yt-dlp", "--yt-dlp", "", "tool", "yt-dlp-Programm oder absoluter Pfad"),
    Setting("tools.ffmpeg", "--ffmpeg", "", "tool", "FFmpeg-Programm oder absoluter Pfad"),
    Setting("tools.deno", "--deno", "", "tool", "Deno-Programm oder absoluter Pfad"),
)
BY_KEY = {s.key: s for s in SETTINGS}
BITRATES = ("32K", "40K", "48K", "56K", "64K", "80K", "96K", "112K", "128K", "160K", "192K", "224K", "256K", "320K")


def quality(value):
    if not isinstance(value, str): raise ValueError("audio_quality muss Text sein: VBR 0–9 oder MP3-Bitrate.")
    value = value.upper()
    if value not in tuple(str(n) for n in range(10)) + BITRATES:
        raise ValueError("MP3-Qualität: VBR 0–9 oder " + ", ".join(BITRATES))
    return value


def path_value(value, base):
    path = Path(value).expanduser()
    return (base / path).resolve() if not path.is_absolute() else path.resolve()


def tool_value(value, base):
    # Bare program names keep PATH semantics; paths use the selected path base.
    if any(ord(c) < 32 for c in value): raise ValueError("Werkzeugpfad enthält Steuerzeichen.")
    return str(path_value(value, base)) if value and ("/" in value or "\\" in value or Path(value).is_absolute()) else value


def validate_values(values):
    if not isinstance(values, dict) or not isinstance(values.get("tools", {}), dict):
        raise ValueError("Konfiguration muss ein JSON-Objekt mit optionalem tools-Objekt sein.")
    if any(not isinstance(v, str) for v in values.get("tools", {}).values()):
        raise ValueError("Werkzeugpfade unter tools müssen Text sein.")
    if any(any(ord(c) < 32 for c in v) for v in values.get("tools", {}).values()):
        raise ValueError("Werkzeugpfade enthalten Steuerzeichen.")

    for s in SETTINGS:
        if s.kind == "tool" or s.key not in values: continue
        value = values[s.key]

        if not isinstance(value, str): raise ValueError(f"{s.key} muss Text sein.")

        if s.kind == "quality": quality(value)
        elif s.kind == "layout" and value not in (*LAYOUTS, "custom"):
            raise ValueError("layout muss album, artist, flat oder custom mit Vorlage sein.")
        elif s.kind == "template": validate_template(value)
        elif s.kind == "folder" and any(ord(c) < 32 for c in value):
            raise ValueError(f"{s.key} enthält Steuerzeichen.")

    template = values.get("path_template", "")
    layout = values.get("layout")

    if template and layout not in (None, "custom"):
        raise ValueError("layout und path_template dürfen nicht gleichzeitig gewählt werden.")

    if layout == "custom" and not template:
        raise ValueError("layout custom benötigt path_template.")

    return values
