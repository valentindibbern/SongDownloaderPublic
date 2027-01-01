"""Read public settings and publish explicitly approved configuration changes."""
from copy import deepcopy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
import uuid

from .config import read_values, settings_report
from .filing import component, relative_path
from .installation import configuration_path
from .models import Metadata
from .settings import BY_KEY, path_value, quality, tool_value, validate_values
from .terminal import write_lines


def selected_path(path=None): return Path(os.path.abspath(Path(path or configuration_path()).expanduser()))

@dataclass(frozen=True)
class FileSnapshot:
    data: bytes | None
    identity: tuple[int, int, int, int] | None
    mode: int | None


def snapshot(path, *, limit=None):
    def identity(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            data = stream.read(-1 if limit is None else limit + 1)
            if limit is not None and len(data) > limit:
                raise ValueError(f"Konfigurationsquelle überschreitet das Größenlimit: {path}")
            after = os.fstat(stream.fileno())
        if identity(before) != identity(after): raise OSError(f"Konfiguration wurde beim Lesen geändert: {path}")
        return FileSnapshot(data, identity(after), stat.S_IMODE(after.st_mode))
    except FileNotFoundError: return FileSnapshot(None, None, None)


def check_links(path):
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise OSError(f"Verknüpfter Konfigurationspfad wird nicht beschrieben: {part}")


@dataclass(frozen=True)
class Change:
    path: Path
    original: FileSnapshot
    updated: bytes
    before: dict
    after: dict
    work: Path
    backup: Path | None
    stored_changes: tuple
    source: Path | None = None
    source_original: FileSnapshot | None = None


def updated_values(values, action, key, value):
    """Build and validate a working copy without changing the caller's values."""
    updated = deepcopy(values)
    target = updated.setdefault("tools", {}) if key.startswith("tools.") else updated
    name = key[6:] if key.startswith("tools.") else key
    if action == "reset":
        target.pop(name, None)
        if key == "path_template" and updated.get("layout") == "custom": updated.pop("layout")
    elif action == "set":
        setting = BY_KEY[key]
        if setting.kind == "folder" and value: value = str(path_value(value, Path.cwd()))
        elif setting.kind == "tool": value = tool_value(value, Path.cwd())
        elif setting.kind == "quality": value = quality(value)
        target[name] = value
        if key == "layout": updated.pop("path_template", None)
        elif key == "path_template":
            if value: updated["layout"] = "custom"
            elif updated.get("layout") == "custom": updated.pop("layout")
    else: raise ValueError("Unbekannte Konfigurationsaktion.")

    # Do not introduce an empty tools object on reset/no-op.
    if "tools" not in values and not updated.get("tools"): updated.pop("tools", None)
    validate_values(updated)
    return updated


def stored_value(values, key):
    if key.startswith("tools."): return values.get("tools", {}).get(key[6:])
    return values.get(key)


def propose_change(path, action, key, value=None, *, require_exists=False):
    path = selected_path(path)

    if key not in BY_KEY: raise ValueError("Unbekannte Einstellung: " + key)
    check_links(path)
    original = snapshot(path)
    values = read_values(path, require_exists=require_exists)

    if snapshot(path) != original: raise OSError(f"Konfiguration wurde vor der Vorschau geändert: {path}")
    updated = updated_values(values, action, key, value)
    return make_change(path, original, values, updated)


def make_change(path, original, values, updated):
    """Describe the exact validated settings update for shared preview/publication."""
    validate_values(updated)
    if values == updated:
        return None
    before = settings_report(path, values=values)
    after = settings_report(path, values=updated)
    identifier = uuid.uuid4().hex
    stored_changes = tuple(
        (
            name,
            stored_value(values, name),
            stored_value(updated, name)
        ) for name in BY_KEY if stored_value(values, name) != stored_value(updated, name)
    )
    return Change(
        path,
        original,
        (
                json.dumps(
                    updated,
                    ensure_ascii=False,
                    indent=2
                ) + "\n"
        ).encode("utf-8"),
        before,
        after,
        path.parent / f".songdl-config-work-{identifier}.json",
        path.parent / f".songdl-config-backup-{identifier}.json" if original.data is not None else None,
        stored_changes
    )


def public_value(report, key):
    return report["values"]["tools"][key[6:]] if key.startswith("tools.") else report["values"][key]


def show_report(report):
    write_lines("Konfiguration", f"  Konfigurationsdatei: {report['config_path']} "
                f"({'vorhanden' if report['exists'] else 'fehlt; Standardwerte'})", tone="phase")
    origins = report["origins"]
    for key in ("output", "downloads", "audio_quality", "layout", "path_template"):
        value = public_value(report, key) or "(keine eigene Vorlage)"
        origin = origins[key]
        if key == "downloads":
            origin = "aus output abgeleitet" if origin == "default" else "separat eingestellt"
        print(f"{key}: {value} [{origin}]")

    print()
    write_lines("Werkzeuge", tone="phase")
    for key in BY_KEY:
        if key.startswith("tools."):
            print(f"{key}: {public_value(report, key)} [{origins[key]}]")


def show_change(change):
    def display(value): return "nicht gesetzt" if value is None else json.dumps(value, ensure_ascii=False)

    write_lines("Änderungen prüfen", f"Konfiguration schreiben: {change.path}", tone="phase")
    if change.source is not None:
        write_lines(f"Importquelle (bleibt unverändert): {change.source}",
                    "Öffentliche Quellwerte übernehmen. Unbekannte Zielwerte bleiben erhalten.")
    for key, old, new in change.stored_changes:
        write_lines(f"Speicherwert {key}: {display(old)} -> {display(new)}")

    for key in BY_KEY:
        old, new = public_value(change.before, key), public_value(change.after, key)
        if old != new or change.before["origins"][key] != change.after["origins"][key]:
            write_lines(f"{key}: {old!r} -> {new!r} [{change.after['origins'][key]}]")

    if any(key in ("layout", "path_template") for key, _, _ in change.stored_changes):
        values = change.after["values"]
        example = Metadata(title="Beispieltitel", artist="Künstler", albumartist="Albumkünstler",
                           album="Album", track=3, disc=2, date="2024")
        try:
            relative = relative_path(example, values["layout"], values["path_template"], component)
        except ValueError as exc:
            print(f"Beispiel für die neue Ablage: {exc}")
        else:
            write_lines(f"Beispiel für die neue Ablage (fiktiver Titel): {Path(values['output']) / relative}")

    if not change.path.parent.exists():
        write_lines(f"Konfigurationsordner einschließlich fehlender Eltern anlegen: {change.path.parent}")

    if change.backup: write_lines(f"Bisherige Datei unverändert sichern: {change.backup}")

    write_lines(f"Arbeitskopie: {change.work}", "JSON-Formatierung kann sich ändern. Mediendateien bleiben am gleichen Ort.")


def write_exclusive(path, data, mode=0o600):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def publish_change(change):
    """Caller has obtained explicit consent for this immutable displayed proposal."""
    try:
        check_import_source(change)
        check_links(change.path)
        if snapshot(change.path) != change.original:
            raise OSError("Konfiguration wurde seit der Vorschau geändert; nichts veröffentlichen.")

        change.path.parent.mkdir(parents=True, exist_ok=True)
        check_links(change.path)
        write_exclusive(change.work, change.updated)

        if change.original.mode is not None: os.chmod(change.work, change.original.mode)
        if change.backup: write_exclusive(change.backup, change.original.data)
        check_links(change.path)
        if snapshot(change.path) != change.original:
            raise OSError("Konfiguration wurde während des Schreibens geändert; nichts veröffentlichen.")
        check_import_source(change)
        # Atomic replacement updates only the previewed config, never media.
        os.replace(change.work, change.path)

    except BaseException as exc:
        paths = f"Datei prüfen: {change.path}. Arbeitskopie: {change.work}."
        if change.backup: paths += f" Sicherung: {change.backup}."
        if isinstance(exc, KeyboardInterrupt): raise KeyboardInterrupt(paths) from exc
        raise OSError(f"Konfiguration nicht vollständig gespeichert: {exc}. {paths}") from exc


def check_import_source(change):
    if change.source is not None:
        check_links(change.source)
        if snapshot(change.source, limit=1024 * 1024) != change.source_original:
            raise OSError(f"Importquelle wurde seit der Vorschau geändert; neue Vorschau erforderlich: {change.source}")


def config_command(args, path, interactive):
    if args.action in ("show", "get"):
        report = settings_report(path, require_exists=path is not None)

        if args.action == "show":
            if args.json: print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            else: show_report(report)
        else:
            if args.key not in BY_KEY and args.key != "tools": raise ValueError("Unbekannte Einstellung: " + args.key)
            value = report["values"]["tools"] if args.key == "tools" else public_value(report, args.key)
            print(json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value)

        return 0
    if args.action == "import":
        from .configuration_import import propose_import
        change = propose_import(path, args.source)
    else:
        change = propose_change(
            path,
            args.action,
            args.key,
            getattr(args, "value", None),
            require_exists=path is not None and args.action != "set"
        )

    if change is None:
        print(f"Keine Änderung; Datei unverändert: {selected_path(path)}")
        return 0

    show_change(change)

    if not interactive():
        print("Keine Änderung: interaktives Terminal erforderlich; umgeleitete Eingabe bestätigt nichts.")
        return 1

    try: answer = input("Diese Konfiguration speichern? [j/N]: ").strip().casefold()
    except EOFError: return 1

    if answer not in ("j", "ja", "y", "yes"):
        print("Keine Änderung; bisherige Konfiguration bleibt erhalten.")
        return 1

    publish_change(change)
    write_lines(f"Konfiguration gespeichert: {change.path}", tone="success")
    return 0
