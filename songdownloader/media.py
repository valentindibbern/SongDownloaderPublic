"""Probe, explicitly approve, stage and retain one provider-specific MP3."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sys
import uuid

from .diagnostics import DISABLED, clean_text
from .http_audio import RETRY_DELAYS, transfer
from .progress import DownloadProgress, TEMPLATE
from .settings import quality
from .source_probe import Probe, base_arguments, probe
from .sources import clean_video_url, source_item
from .terminal import display, write_lines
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

    @property
    def partial(self): return self.raw.with_suffix(self.raw.suffix + ".part")

    @property
    def direct_http(self):
        return self.source.item.provider == "YouTube" and self.source.audio.protocol in {"http", "https"}


def plan_download(source, cfg):
    root = Path(cfg["downloads"]).resolve()
    basename = source.item.provider.lower() + "-" + source.item.item_id
    target = root / (basename + ".mp3")
    index = 1

    while target.exists() or target.is_symlink():
        index += 1
        target = root / f"{basename} ({index}).mp3"

    stage = root / (".songdl-" + basename + "-" + uuid.uuid4().hex[:12])

    plan = DownloadPlan(source, root, target, stage, quality(cfg.get("audio_quality", "0")))
    if max(len(str(path)) for path in (target, plan.partial, stage / "audio.temp.mp3")) > 240:
        raise ScriptError("Downloadpfad zu lang; bitte kürzeren Downloadordner wählen.")

    return plan


def show_download(plan, *, download_only=False, verbose=False):
    item, audio = plan.source.item, plan.source.audio
    duration = "nicht angegeben"
    if item.duration is not None:
        minutes, seconds = divmod(round(item.duration), 60)
        hours, minutes = divmod(minutes, 60)
        duration = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    mode_note = (
        "Nach dem Speichern endet der Lauf ohne Audioerkennung, Katalogabgleich oder Tagging."
        if download_only else "Tags und Bibliotheksziel separat wählen. Bei Ablehnung bleibt die MP3 hier."
    )
    print()
    lines = [
        "Download prüfen",
        f"  {display(item.title)} | {display(item.uploader)} | {duration}",
        f"  {item.provider} [{item.item_id}] | {item.availability} | {item.canonical_url}",
        f"  {audio.ext} -> MP3 (Qualität {plan.audio_quality}) | " + (
            "Als Original angeboten, keine Lossless-Garantie." if audio.original
            else "Stream, kein Original-/Lossless-Versprechen."
        ),
        "  Ohne Vorschau-Markierung. Vollständigkeit nicht unabhängig bestätigt.",
        "",
        f"  MP3-Ziel: {plan.target}",
        f"  Arbeitsordner (alle temporären Dateien): {plan.stage}",
    ]
    if plan.direct_http:
        waits = " und ".join(map(str, RETRY_DELAYS))
        lines.append(f"  Bei Netzabbruch bis zu {len(RETRY_DELAYS)} Fortsetzungen im selben Lauf ({waits} s Wartezeit).")
    if verbose:
        lines.append(f"  Audioformat: {audio.format_id} ({audio.ext})")
        if plan.direct_http:
            lines.append(f"  Teildatei: {plan.partial.name}")
            if audio.ext != "mp3":
                lines.append(f"  Konvertierung: {plan.converted.name}")
        else:
            lines.extend([
                f"  Quelle und Teile: {plan.raw.name}, {plan.partial.name}, {plan.partial.name}-Frag<N>",
                f"  Weitere Dateien: {plan.raw.name}.ytdl, audio.temp.{audio.ext}, "
                f"{plan.converted.name}, audio.temp.mp3, result.json",
            ])
    write_lines(*lines, "", mode_note, "Enter / n / EOF: Abbruch.", tone="phase")


def approve_download(plan, *, download_only=False, verbose=False):
    from .cli import interactive_terminal
    if not interactive_terminal():
        raise DownloadRejected("Download nicht bestätigt: interaktives Terminal erforderlich; keine Pipe/NUL-Eingabe.")
    show_download(plan, download_only=download_only, verbose=verbose)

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


def download_with_yt_dlp(plan, tools, progress, diag):
    run(
        download_arguments(plan, tools),
        on_line=progress.line,
        quiet=True,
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


def download_direct(plan, tools, progress, diag):
    transfer(plan.source.audio, plan.partial, progress, diag)
    unchanged_location(plan)
    if plan.partial.is_symlink() or plan.partial.resolve() != plan.partial:
        raise ScriptError("Teildatei wurde verknüpft; Konvertierung abgebrochen.")
    if plan.source.audio.ext == "mp3":
        return plan.partial

    progress.start_conversion()
    quality_flag = "-b:a" if plan.audio_quality.endswith("K") else "-q:a"
    run(
        [tools["ffmpeg"], "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
         "-protocol_whitelist", "file", "-format_whitelist", "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav,flac,aac,mp3",
         "-i", str(plan.partial), "-map", "0:a:0", "-c:a", "libmp3lame", quality_flag,
         plan.audio_quality, str(plan.converted)],
        quiet=True,
        diagnostics=diag
    )
    return plan.converted


def execute_download(plan, tools, *, diagnostics=None, verbose=False):
    diag = diagnostics or DISABLED
    progress = DownloadProgress(messages=verbose)
    try:
        unchanged_location(plan)
        if plan.target.exists(): raise ScriptError("Downloadziel ist inzwischen belegt; neue Vorschau erforderlich.")

        plan.root.mkdir(parents=True, exist_ok=True)
        unchanged_location(plan)
        plan.stage.mkdir(exist_ok=False)

        if plan.direct_http:
            converted = download_direct(plan, tools, progress, diag)
        else:
            download_with_yt_dlp(plan, tools, progress, diag)
            converted = plan.converted

        unchanged_location(plan)

        if converted.is_symlink() or not converted.is_file():
            raise ScriptError("Die freigegebene konvertierte MP3 fehlt oder ist verknüpft.")

        from mutagen.mp3 import MP3
        length = MP3(converted).info.length

        if not math.isfinite(length) or length <= 0:
            raise ScriptError("Die konvertierte MP3 hat keine gültige positive Laufzeit.")

        expected = plan.source.item.duration

        if expected is not None and length < expected - max(2, expected * .05):
            raise ScriptError("Konvertierte MP3 ist deutlich kürzer als angekündigt; keine vollständige Aufnahme bestätigt.")

        if os.name == "nt": os.rename(converted, plan.target)
        else:
            os.link(converted, plan.target)
            converted.unlink()

        diag.event(
            "download",
            "mp3_ready",
            provider=plan.source.item.provider,
            item_id=plan.source.item.item_id,
            path=plan.target
        )

    except KeyboardInterrupt as exc:
        partial = f"Erhaltene Teildatei: {plan.partial}\n" if plan.direct_http and plan.partial.is_file() else ""
        raise KeyboardInterrupt(f"{partial}Arbeitsordner: {plan.stage}\nMP3-Ziel: {plan.target}") from exc
    except Exception as exc:
        partial = f"Erhaltene Teildatei: {plan.partial}\n" if plan.direct_http and plan.partial.is_file() else ""
        raise ScriptError(
            f"{clean_text(exc)}\n"
            f"{partial}"
            f"Arbeitsordner (vorhandene Dateien bleiben erhalten): {plan.stage}\n"
            f"Vorgesehenes MP3-Ziel: {plan.target}"
        ) from exc
    finally: progress.close()

    try:
        if plan.direct_http:
            plan.partial.unlink(missing_ok=True)
        else:
            if plan.raw != plan.converted: plan.raw.unlink(missing_ok=True)
            (plan.stage / "result.json").unlink()
        plan.stage.rmdir()
    except KeyboardInterrupt as exc:
        raise KeyboardInterrupt(
            f"MP3 gespeichert: {plan.target}; Bereinigung abgebrochen, Arbeitsreste prüfen: {plan.stage}"
        ) from exc
    except OSError:
        write_lines("Warnung · Arbeitsreste erhalten", f"  MP3: {plan.target}",
                    f"  Arbeitsordner: {plan.stage}", stream=sys.stderr, tone="warning")

    return plan.target


def download(url, cfg, metadata=None, *, diagnostics=None, selected_source=None, download_only=False, verbose=False):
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
    approve_download(plan, download_only=download_only, verbose=verbose)
    if diagnostics: diagnostics.event(
        "download",
        "download_approved",
        provider=checked.item.provider,
        item_id=checked.item.item_id,
        target=plan.target,
        stage=plan.stage
    )

    audio = execute_download(plan, cfg["tools"], diagnostics=diagnostics, verbose=verbose)
    if metadata is not None: metadata.update(checked.item.context())
    return audio
