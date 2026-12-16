"""Probe, explicitly approve, stage and retain one provider-specific MP3."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sys
import uuid

from .diagnostics import DISABLED, clean_text
from .progress import DownloadProgress, TEMPLATE, PREFIX
from .settings import quality
from .source_probe import Probe, base_arguments, probe
from .sources import clean_video_url, source_item
from .terminal import display, terminal_width, wrap
from .tools import ScriptError, run


class DownloadRejected(ScriptError):
    """No media operation was approved."""


@dataclass(frozen=True)
class DownloadPlan:
    source: Probe
    root: Path
    target: Path
    stage: Path
    audio_quality: str

    @property
    def raw(self): return self.stage / ("audio." + self.source.audio.ext)

    @property
    def converted(self): return self.stage / "audio.mp3"


def plan_download(source, cfg):
    root = Path(cfg["downloads"]).resolve()
    basename = source.item.provider.lower() + "-" + source.item.item_id
    target = root / (basename + ".mp3")
    index = 1

    while target.exists() or target.is_symlink():
        index += 1
        target = root / f"{basename} ({index}).mp3"

    stage = root / (".songdl-" + basename + "-" + uuid.uuid4().hex[:12])

    if max(len(str(target)), len(str(stage / "audio.temp.mp3"))) > 240:
        raise ScriptError("Downloadpfad zu lang; bitte kürzeren Downloadordner wählen.")

    return DownloadPlan(source, root, target, stage, quality(cfg.get("audio_quality", "0")))


def show_download(plan):
    item, audio = plan.source.item, plan.source.audio
    width = terminal_width(sys.stdout)
    lines = [
        "",
        "Download prüfen",
        f"Quelle: {item.provider} [{item.item_id}]",
        f"Öffentliche URL: {item.canonical_url}",
        f"Titel (Kontext): {display(item.title)}",
        f"Uploader/Kanal (Kontext): {display(item.uploader)}",
        f"Laufzeit: {item.duration if item.duration is not None else 'nicht angegeben'} s; Verfügbarkeit: {item.availability}",
        f"Audioformat: {audio.format_id} ({audio.ext}); " + ("als Original angeboten, keine Lossless-Garantie" if audio.original else "Stream, kein Original-/Lossless-Versprechen"),
        "Kein als Vorschau markiertes Format; Vollständigkeit nicht unabhängig bestätigt.",
        f"MP3-Konvertierung: {plan.audio_quality}; verbessert nicht die Quellqualität.",
        f"Unveränderter Download bei späterer Ablehnung: {plan.target}",
        f"Arbeitsordner (einschließlich möglicher Fragmente): {plan.stage}",
        f"Quelldatei: {plan.raw}", f"Teildatei: {plan.raw}.part",
        f"Fragmentmuster: {plan.raw}.part-Frag<N>; Statusdatei: {plan.raw}.ytdl",
        f"Formatkorrektur-Arbeitsdatei: {plan.stage / ('audio.temp.' + audio.ext)}",
        f"Konvertierung: {plan.converted}; FFmpeg-Arbeitsdatei: {plan.stage / 'audio.temp.mp3'}",
        f"Ergebnisbericht (nur ID/Format/Pfad): {plan.stage / 'result.json'}",
        "Weitere Werkzeug-Arbeitsdateien ausschließlich im angezeigten Arbeitsordner.",
        "Enter / n / EOF: nichts herunterladen. Tags und Bibliotheksziel benötigen später eine separate Auswahl."
    ]
    print("\n".join(part for line in lines for part in (wrap(line, width) if line else [""])), flush=True)


def approve_download(plan):
    from .cli import interactive_terminal
    if not interactive_terminal():
        raise DownloadRejected("Download nicht bestätigt: interaktives Terminal erforderlich; keine Pipe/NUL-Eingabe.")
    show_download(plan)

    try: answer = input("Download mit diesen Pfaden starten? [j/N]: ").strip().casefold()
    except EOFError: answer = ""

    if answer not in {"j", "ja", "y", "yes"}: raise DownloadRejected("Download nicht bestätigt; keine Mediendateien angelegt.")


def unchanged_location(plan):
    for path in (plan.root, plan.stage, plan.target):
        if path.resolve() != path or path.is_symlink():
            raise ScriptError("Downloadpfad wurde seit der Vorschau verknüpft/geändert; nichts veröffentlichen.")


def download_arguments(plan, tools):
    template = str(plan.stage).replace("%", "%%") + "/audio.%(ext)s"
    return base_arguments(
        plan.source.item,
        tools
    ) + [
        "--load-info-json",
        "-",
        "--format",
        plan.source.audio.format_id,
        "--extract-audio",
        "--audio-format",
        "mp3",
        "--audio-quality",
        plan.audio_quality,
        "--ffmpeg-location",
        str(Path(tools["ffmpeg"]).parent),
        "--no-overwrites",
        "--no-post-overwrites",
        "--keep-video",
        "--no-continue",
        "--no-simulate",
        "--no-quiet",
        "--progress",
        "--newline",
        "--progress-delta",
        "0.2",
        "--progress-template",
        TEMPLATE,
        "--output-na-placeholder",
        "null",
        "--output",
        template,
        "--print-to-file",
        'after_move:{"id":%(id)j,"format_id":%(format_id)j,"filepath":%(filepath)j}',
        str(plan.stage / "result.json")
    ]


def execute_download(plan, tools, *, diagnostics=None):
    diag = diagnostics or DISABLED
    progress = DownloadProgress(messages=diag.enabled)
    try:
        unchanged_location(plan)
        if plan.target.exists(): raise ScriptError("Downloadziel ist inzwischen belegt; neue Vorschau erforderlich.")

        plan.root.mkdir(parents=True, exist_ok=True)
        unchanged_location(plan)
        plan.stage.mkdir(exist_ok=False)

        run(
            download_arguments(plan, tools),
            on_line=lambda line: progress.line(line if line.startswith(PREFIX) else clean_text(line)),
            quiet=not diag.enabled,
            input_text=json.dumps(plan.source.document(), ensure_ascii=False),
            **({"diagnostics": diag} if diag.enabled else {})
        )

        progress.close()
        report = plan.stage / "result.json"

        if report.is_symlink() or report.resolve() != report:
            raise ScriptError("Download-Ergebnisbericht wurde verknüpft; nicht lesen.")
        if report.stat().st_size > 32768:
            raise ScriptError("Download lieferte einen unerwarteten Ergebnisbericht.")

        result = json.loads(report.read_text(encoding="utf-8"))
        if (
                not isinstance(result, dict)
                or result.get("id") != plan.source.item.item_id
                or result.get("format_id") != plan.source.audio.format_id
                or result.get("filepath") != str(plan.converted)
        ): raise ScriptError("Download meldete eine andere ID, ein anderes Format oder einen nicht freigegebenen MP3-Pfad.")

        unchanged_location(plan)

        if plan.converted.is_symlink() or not plan.converted.is_file():
            raise ScriptError("Die freigegebene konvertierte MP3 fehlt oder ist verknüpft.")

        from mutagen.mp3 import MP3
        length = MP3(plan.converted).info.length

        if not math.isfinite(length) or length <= 0:
            raise ScriptError("Die konvertierte MP3 hat keine gültige positive Laufzeit.")

        expected = plan.source.item.duration

        if expected is not None and length < expected - max(2, expected * .05):
            raise ScriptError("Konvertierte MP3 ist deutlich kürzer als angekündigt; keine vollständige Aufnahme bestätigt.")

        if os.name == "nt": os.rename(plan.converted, plan.target)
        else:
            os.link(plan.converted, plan.target)
            plan.converted.unlink()

        diag.event(
            "download",
            "mp3_ready",
            provider=plan.source.item.provider,
            item_id=plan.source.item.item_id,
            path=plan.target
        )

    except KeyboardInterrupt as exc:
        raise KeyboardInterrupt(f"Download abgebrochen. Dateien prüfen/behalten: {plan.stage}; MP3-Ziel: {plan.target}") from exc
    except Exception as exc:
        raise ScriptError(
            f"Download / MP3-Konvertierung fehlgeschlagen: {clean_text(exc)}. "
            f"Vorhandene Dateien bleiben: {plan.stage}; MP3-Ziel: {plan.target}"
        ) from exc
    finally: progress.close()

    try:
        if plan.raw != plan.converted: plan.raw.unlink(missing_ok=True)
        report.unlink()
        plan.stage.rmdir()
    except KeyboardInterrupt as exc:
        raise KeyboardInterrupt(
            f"MP3 gespeichert: {plan.target}; Bereinigung abgebrochen, Arbeitsreste prüfen: {plan.stage}"
        ) from exc
    except OSError:
        print(f"Warnung: MP3 gespeichert: {plan.target}; Arbeitsreste bleiben: {plan.stage}", file=sys.stderr)

    return plan.target


def download(url, cfg, metadata=None, *, diagnostics=None, selected_source=None):
    quality(cfg.get("audio_quality", "0"))
    requested = source_item(url)
    if requested.provider == "Spotify":
        raise ValueError("Spotify ist nur eine Titelvorlage; zuerst eine YouTube-Audioquelle wählen.")
    checked = selected_source if selected_source is not None else probe(requested, cfg["tools"], diagnostics=diagnostics)

    if (
            checked.item.provider != requested.provider or
            checked.item.canonical_url != requested.canonical_url or
            (requested.item_id and checked.item.item_id != requested.item_id)
    ): raise ScriptError("Gewählte Audioquelle wurde geändert; neue Quellenwahl erforderlich.")

    plan = plan_download(checked, cfg)
    approve_download(plan)
    if diagnostics: diagnostics.event(
        "download",
        "download_approved",
        provider=checked.item.provider,
        item_id=checked.item.item_id,
        target=plan.target,
        stage=plan.stage
    )

    audio = execute_download(plan, cfg["tools"], diagnostics=diagnostics)
    if metadata is not None: metadata.update(checked.item.context())
    return audio
