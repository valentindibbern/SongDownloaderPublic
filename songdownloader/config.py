"""Optional local paths; no initialization or state database."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import uuid

from .installation import configuration_path, installation
from .settings import BY_KEY, SETTINGS, path_value, quality, tool_value, validate_values


def music_folder() -> Path:
    if os.name != "nt": return Path.home() / "Music"
    from ctypes import wintypes
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("4bd8d571-6d19-48d3-be97-422220080e43").bytes_le)
    pointer = ctypes.c_void_p()
    shell = ctypes.windll.shell32
    shell.SHGetKnownFolderPath.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_void_p)
    ]

    if shell.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(pointer)):
        raise OSError("Windows-Musikordner konnte nicht ermittelt werden.")

    try: return Path(ctypes.wstring_at(pointer))
    finally:
        ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.ole32.CoTaskMemFree(pointer)


def find_tool(name: str, configured: str = "") -> str:
    candidate = shutil.which(configured or name)
    if not candidate and configured and Path(configured).is_file():
        candidate = str(Path(configured).resolve())
    if not candidate:
        raise ValueError(
            f"{name} nicht gefunden. Installieren oder den Programmpfad "
            "in songdl.local.json unter 'tools' eintragen.")
    return candidate


def read_values(path, *, require_exists=False):
    try: raw = Path(path).read_bytes()
    except FileNotFoundError:
        if require_exists: raise ValueError(f"Ausgewählte Konfigurationsdatei fehlt: {path}")
        return {}

    try: return validate_values(json.loads(raw.decode("utf-8-sig")))
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"Konfiguration ungültig: {path}: {exc}") from exc


def resolve_values(values, path, *, overrides=None, managed_tools=None):
    validate_values(values)
    validate_values({"tools": managed_tools or {}})
    run = dict(overrides or {})
    for key, value in run.items():
        if key not in BY_KEY: raise ValueError(f"Unbekannte Einstellung: {key}")
        if not isinstance(value, str): raise ValueError(f"{key} muss Text sein.")

    if "layout" in run and "path_template" in run:
        raise ValueError("--layout und --path-template sind gegenseitig ausgeschlossen.")

    resolved = {}
    origins = {}

    for s in SETTINGS:
        if s.kind == "tool": continue
        value = values.get(s.key, s.default)
        origin = "config" if s.key in values and value != "" else "default"
        if s.key in run: value, origin = run[s.key], "cli"
        resolved[s.key], origins[s.key] = value, origin

    if "layout" in run:
        resolved["path_template"] = ""
        origins["path_template"] = "cli"

    elif "path_template" in run or resolved["path_template"]:
        resolved["layout"] = "custom"
        origins["layout"] = origins["path_template"]

    validate_values(resolved)

    for name in ("output", "downloads"):
        if resolved[name]:
            resolved[name] = path_value(resolved[name], Path.cwd() if origins[name] == "cli" else path.parent)
        elif name == "output": resolved[name] = music_folder()
        else: resolved[name] = resolved["output"] / "downloads"

    resolved["audio_quality"] = quality(resolved["audio_quality"])
    tools, tool_origins = _resolve_tools(values, path, run, managed_tools)
    origins.update(tool_origins)
    resolved["tools"] = tools
    return resolved, origins


def _resolve_tools(values, path, run, managed_tools):
    """Resolve tool precedence separately; bare program names keep PATH lookup."""
    tools, origins = {}, {}
    managed_tools = managed_tools or {}
    for name in set(values.get("tools", {})) | set(managed_tools) | {k[6:] for k in run if k.startswith("tools.")}:
        value = values.get("tools", {}).get(name, "")
        origin = "config" if value else "default"
        if not value and managed_tools.get(name): value, origin = managed_tools[name], "installed"
        key = "tools." + name
        if key in run: value, origin = run[key], "cli"
        tools[name] = tool_value(value, Path.cwd() if origin == "cli" else path.parent)
        origins[key] = origin
    return tools, origins


def load_settings(path: Path | None = None, *, overrides=None, require_exists=False, managed_tools=None) -> dict:
    if path is None:
        if managed_tools is None: managed_tools = installation().get("tools", {})
        path = configuration_path()
    path = Path(os.path.abspath(path))
    return resolve_values(
        read_values(
            path,
            require_exists=require_exists
        ),
        path,
        overrides=overrides,
        managed_tools=managed_tools
    )[0]


def settings_report(path=None, *, values=None, require_exists=False):
    managed = installation().get("tools", {})
    path = Path(os.path.abspath(path or configuration_path()))
    cfg, origins = resolve_values(
        read_values(path, require_exists=require_exists) if values is None else values,path, managed_tools=managed
    )
    # Only public fields are shown: legacy/unrelated fields can contain private data.
    public = {s.key: str(cfg[s.key]) for s in SETTINGS if s.kind != "tool"}
    public["tools"] = {s.key[6:]: cfg["tools"].get(s.key[6:], s.key[6:]) or s.key[6:] for s in SETTINGS if s.kind == "tool"}
    origins = {s.key: origins.get(s.key, "default") for s in SETTINGS}
    return {"config_path": str(path), "exists": path.exists(), "values": public, "origins": origins}
