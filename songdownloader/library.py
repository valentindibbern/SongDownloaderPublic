"""Safe library paths and confirmed tag writing on a working copy."""
import os
from pathlib import Path
import re
import shutil
import tempfile

from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK
from mutagen import MutagenError

from .tools import ScriptError
from .diagnostics import DISABLED, file_exists
from .filing import relative_path


def component(value):
    text = re.sub(
        r'[<>:"/\\|?*\x00-\x1f\x7f]',
        "_",
        str(value)
    ).strip().rstrip(". ")

    if not text or text in {".", ".."}: text = "_"
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", text): text = "_" + text
    return text[:100].rstrip(". ")


def target_path(output, audio, metadata, *, layout="album", path_template=""):
    output = Path(output).resolve()
    if not metadata.identified:
        raise ScriptError("Ohne Titel und Künstlerbasis ist keine getaggte Ablage möglich; Download bleibt erhalten.")

    relative = relative_path(metadata, layout, path_template, component)
    target = output / relative
    if len(str(target)) > 240:
        raise ScriptError("Der Zielpfad ist zu lang. Bitte einen kürzeren Ausgabeordner konfigurieren.")

    if target.resolve() == Path(audio).resolve():
        raise ScriptError("Downloadquelle und Ziel müssen unterschiedliche Dateien sein.")
    suffix = 1

    while target.exists():
        suffix += 1
        target = output / relative.with_name(f"{relative.stem} ({suffix}){relative.suffix}")

    if len(str(target)) > 240:
        raise ScriptError("Der Zielpfad mit Kollisionssuffix ist zu lang; Quelle bleibt erhalten.")

    if not target.resolve().is_relative_to(output):
        raise ScriptError("Der Zielpfad verlässt über einen verknüpften Ordner den Ausgabeordner.")

    return target.resolve()


def write_tags(audio, metadata, *, diagnostics=None):
    diag = diagnostics or DISABLED
    try: tags = ID3(audio)
    except ID3NoHeaderError: tags = ID3()
    # Only these fields are managed. Other frames, including comments and art, survive.
    fields = (
        ("TIT2", TIT2, metadata.title),
        ("TPE1", TPE1, metadata.artist),
        ("TPE2", TPE2, metadata.albumartist),
        ("TALB", TALB, metadata.album),
        ("TDRC", TDRC, metadata.date),
        ("TRCK", TRCK, count(metadata.track, metadata.track_count)),
        ("TPOS", TPOS, count(metadata.disc, metadata.disc_count))
    )

    for key, frame, value in fields:
        diag.event(
            "app",
            "tag_change",
            path=audio,
            field=key,
            previous=[str(item) for item in tags.getall(key)],
            action="replace" if value else "remove", value=str(value)
        )
        tags.delall(key)
        if value: tags.add(frame(encoding=3, text=str(value)))
    tags.save(audio)
    diag.event("app", "tags_written", path=audio)


def count(number, total): return (f"{number}/{total}" if total else str(number)) if number else ""


def save_confirmed(audio, target, metadata, *, diagnostics=None):
    diag = diagnostics or DISABLED
    try: return _save_confirmed(audio, target, metadata, diag)
    except BaseException as exc:
        diag.error(
            "app",
            "save_failed",
            exc,
            source=audio,
            target=target,
            source_exists=file_exists(audio),
            target_exists=file_exists(target)
        )
        raise


def _save_confirmed(audio, target, metadata, diag):
    """Tag a working copy; publish without replacing any existing target."""
    audio, target = Path(audio), Path(target)
    if not metadata.identified:
        raise ScriptError(f"Unvollständige Songidentität; Download bleibt unverändert: {audio}")
    if audio.resolve() == target.resolve():
        raise ScriptError("Downloadquelle und Ziel müssen unterschiedliche Dateien sein.")
    if target.resolve() != Path(os.path.abspath(target)):
        raise ScriptError("Zielpfad wurde seit der Vorschau verknüpft oder geändert; Quelle bleibt erhalten.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # Stage on the destination filesystem, so publication can be atomic.
        with tempfile.NamedTemporaryFile(
                prefix=".songdl-",
                suffix=".mp3",
                dir=target.parent,
                delete=False
        ) as handle:
            temporary = Path(handle.name)
        diag.event("app", "working_copy_started", source=audio, temporary=temporary)
        shutil.copy2(audio, temporary)
        diag.event("app", "working_copy_ready", temporary=temporary)

        try:write_tags(temporary, metadata, **({"diagnostics": diag} if diag.enabled else {}))
        except MutagenError as exc:
            raise ScriptError(f"MP3-Tags konnten nicht geschrieben werden: {exc}") from exc

        # Windows rename refuses an existing destination (including a race).
        # POSIX rename replaces it, so publish exclusively with a hard link there.
        diag.event("app", "target_publication_started", target=target, temporary=temporary)
        if target.resolve() != Path(os.path.abspath(target)):
            raise ScriptError("Zielpfad wurde während der Ablage verknüpft; Quelle bleibt erhalten.")

        if os.name == "nt": os.rename(temporary, target)
        else:
            os.link(temporary, target)
            diag.event("app", "target_published", target=target, source=audio)
            temporary.unlink()
            diag.event("app", "working_copy_removed", temporary=temporary)
        if os.name == "nt":
            diag.event("app", "target_published", target=target, source=audio)
        temporary = None

    finally:
        if temporary is not None:
            diag.event("app", "working_copy_cleanup_started", temporary=temporary)
            temporary.unlink(missing_ok=True)
            diag.event("app", "working_copy_removed", temporary=temporary)

    try:
        diag.event("app", "source_removal_started", source=audio, target=target)
        audio.unlink()
        diag.event("app", "source_removed", source=audio, target=target)

    except KeyboardInterrupt as exc:
        raise KeyboardInterrupt(
            f"Teilweise abgeschlossen. Getaggtes Ziel gespeichert: {target}. Downloadquelle prüfen: {audio}."
        ) from exc

    except OSError as exc:
        diag.error("app", "source_removal_failed", exc, source=audio, target=target, target_saved=True)
        raise ScriptError(
            f"Teilweise abgeschlossen. Getaggtes Ziel wurde gespeichert: {target}. "
            f"Unveränderte Downloadquelle bleibt: {audio}. Entfernen fehlgeschlagen: {exc}"
        ) from exc
    return target
