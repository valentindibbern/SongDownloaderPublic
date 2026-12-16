"""Read-only program resources and durable, per-user state."""
import json
import os
from pathlib import Path
import sys


PROJECT = Path(__file__).resolve().parent.parent


def user_directory(variable):
    base = Path(os.environ.get(variable, ""))
    if not base.is_absolute():
        raise ValueError(f"{variable} must be an absolute user directory")
    return base / "SongDownloader"


def installation():
    if getattr(sys, "frozen", False):
        # Both extracted ZIPs and installed folders use the same per-user settings.
        tools = Path(sys._MEIPASS) / "tools"
        return {"config": str(user_directory("APPDATA") / "songdl.local.json"),
                "logs": str(user_directory("LOCALAPPDATA") / "logs"),
                "tools": {name: str(tools / (name + ".exe")) for name in ("yt-dlp", "ffmpeg", "deno")}}
    marker = PROJECT / "installation.json"
    return json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}

def configuration_path(): return Path(installation().get("config", PROJECT / "songdl.local.json"))

def diagnostic_root(): return Path(installation().get("logs", PROJECT / "logs"))
