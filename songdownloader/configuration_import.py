"""Preview a public-settings merge without moving source files or user media."""
from copy import deepcopy
from dataclasses import replace
import json

from .config import read_values
from .config_commands import check_links, make_change, selected_path, snapshot
from .settings import SETTINGS, path_value, quality, tool_value, validate_values


def propose_import(destination, source):
    if not source:
        raise ValueError("Eine ausdrückliche Importquelldatei ist erforderlich.")
    source, destination = selected_path(source), selected_path(destination)
    check_links(source)
    check_links(destination)
    if source == destination or (source.exists() and destination.exists() and source.samefile(destination)):
        raise ValueError("Importquelle und Ziel müssen verschiedene Dateien sein.")
    original_source = snapshot(source, limit=1024 * 1024)
    if original_source.data is None:
        raise ValueError(f"Importquelle fehlt: {source}")
    try:
        imported = validate_values(json.loads(original_source.data.decode("utf-8-sig")))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError(f"Importquelle ist keine gültige Konfiguration: {source}") from exc
    original = snapshot(destination)
    values = read_values(destination)
    updated = deepcopy(values)
    for setting in SETTINGS:
        key = setting.key
        if setting.kind == "tool":
            name = key[6:]
            if name in imported.get("tools", {}):
                updated.setdefault("tools", {})[name] = tool_value(imported["tools"][name], source.parent)
        elif key in imported:
            value = imported[key]
            if setting.kind == "folder" and value:
                value = str(path_value(value, source.parent))
            elif setting.kind == "quality":
                value = quality(value)
            updated[key] = value
    if imported.get("path_template"):
        updated["layout"] = "custom"
    elif "layout" in imported:
        updated.pop("path_template", None)
    elif "path_template" in imported and updated.get("layout") == "custom":
        updated.pop("layout", None)
    if snapshot(destination) != original or snapshot(source, limit=1024 * 1024) != original_source:
        raise OSError("Quell-/Zielkonfiguration wurde beim Lesen geändert; neue Vorschau erforderlich.")
    change = make_change(destination, original, values, updated)
    return replace(change, source=source, source_original=original_source) if change is not None else None
