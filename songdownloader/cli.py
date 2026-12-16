"""One URL, explicit source selection, tagged filing or unchanged retention."""
from pathlib import Path
import sys
from dataclasses import asdict

from .diagnostics import Diagnostics, DISABLED, file_exists

from .arguments import parse_invocation
from .console import interactive_terminal
from .config import find_tool, load_settings
from .config_commands import config_command
from .installation import installation
from .helptext import EXAMPLES, manual
from .media import download, DownloadRejected
from .sources import source_item, required_tools
from .tools import ScriptError


def _log_preview(diag, audio, choices, recommendation, reason, sources):
    """Record the exact displayed proposal before reading the decision."""
    diag.event(
        "metadata",
        "preview",
        source=audio,
        action="select_metadata_or_retain",
        recommendation=recommendation,
        reason=reason,
        sources=[
            {
                "source": source.source,
                "status": source.status,
                "detail": source.detail
            } for source in sources
        ]
    )

    for candidate in choices: diag.event(
        "metadata",
        "candidate_preview",
        candidate_id=candidate.key,
        metadata=asdict(candidate.metadata),
        provenance=candidate.provenance,
        evidence=candidate.evidence,
        source=audio,
        target=candidate.target,
        selectable=candidate.selectable,
        unavailable=candidate.unavailable
    )


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_invocation(argv)

    if args.mode in ("manual", "examples", "help"):
        print(EXAMPLES if args.mode == "examples" else manual(getattr(args, "topic", None)))
        return 0

    if args.mode == "config":
        try:
            return config_command(args, args.config, interactive_terminal)

        except KeyboardInterrupt as exc:
            print(f"Konfiguration abgebrochen. {exc}", file=sys.stderr)
            return 130

        except (ValueError, OSError) as exc:
            print(f"Konfiguration fehlgeschlagen: {exc}", file=sys.stderr)
            return 2 if isinstance(exc, ValueError) else 1

    audio = None
    step = "Voraussetzungen"
    diag = DISABLED
    outcome, code = "error", 1

    try:
        if args.debug:
            try:
                diag = Diagnostics()

            except OSError as exc:
                raise ScriptError(f"Diagnoseordner konnte nicht angelegt oder beschrieben werden: {exc}") from exc

            print(f"Diagnoseordner: {diag.folder}", flush=True)
            print("Hinweis: Logs enthalten lokale Pfade, Video-ID und Metadaten. Sie bleiben lokal; Weitergabe nur manuell.", flush=True)

        options = {"diagnostics": diag} if diag.enabled else {}
        diag.event("app", "phase", step=step)
        requested = source_item(args.url)
        url = requested.canonical_url

        if not interactive_terminal():
            outcome = "noninteractive"
            raise ValueError("Ein interaktives Terminal zur Bestätigung ist erforderlich; keine Eingabe per Pipe.")

        try:
            from .recognition import identify
            from .models import SourceResult
            from .metadata import itunes_proposals, source_proposal
            from .selection import prepare_choices, preview, select
            from .library import save_confirmed

        except ImportError as exc: raise ScriptError("Python-Abhängigkeiten fehlen. Bitte im Projektordner uv sync --locked ausführen.") from exc

        step = "Einstellungen"

        if args.config is not None or args.overrides: cfg = load_settings(
                args.config,
                overrides=args.overrides,
                require_exists=args.config is not None,
                managed_tools=installation().get("tools", {})
            )
        else: cfg = load_settings()

        step = "Voraussetzungen"
        cfg["tools"] = {name: find_tool(name, cfg["tools"].get(name, "")) for name in required_tools(requested.provider)}
        diag.event(
            "app",
            "configuration",
            output=cfg["output"],
            downloads=cfg["downloads"],
            tools=cfg["tools"],
            audio_quality=cfg.get("audio_quality", "0"),
            layout=cfg.get("layout", "album"),
            path_template=cfg.get("path_template", "")
        )

        if diag.enabled:
            diag.tool_versions(cfg["tools"])
        hint, selected_audio = None, None
        if requested.provider == "Spotify":
            from .spotify import resolve_title, find_choices, select_audio
            step = "Spotify-Titelvorschau"
            diag.event("app", "phase", step=step)
            hint = resolve_title(requested, **options)
            step = "YouTube-Quellenwahl"
            diag.event("app", "phase", step=step)
            choices, rejected = find_choices(hint, cfg["tools"], **options)
            selected_audio = select_audio(hint, choices, rejected, **options)
            url = selected_audio.item.canonical_url

        step = "Download / MP3-Konvertierung"
        diag.event("app", "phase", step=step)

        if diag.enabled: print(f"[1/3] Audio herunterladen und in MP3 konvertieren (Qualität {cfg.get('audio_quality', '0')}) …", flush=True)

        video = {}
        audio = download(url, cfg, video, **options,
                         **({"selected_source": selected_audio} if selected_audio is not None else {}))
        if hint:
            video.update(requested_spotify=hint.canonical_url, requested_title=hint.title)
        if diag.enabled: print(f"MP3 vorhanden: {audio}", flush=True)

        step = "Audioerkennung"
        diag.event("app", "phase", step=step)

        if diag.enabled: print("[2/3] Song mit Shazam erkennen …", flush=True)

        try:
            shazam = identify(audio, cfg["tools"]["ffmpeg"], **options)
        except ScriptError as exc:
            diag.error("app", "recognition_unavailable", exc)
            shazam = SourceResult("Shazam", "technical_failure", str(exc))

        audio_identity = next((candidate.metadata for candidate in shazam.candidates if candidate.eligible), None)
        step = "Quellenvergleich"
        diag.event("app", "phase", step=step)
        itunes = itunes_proposals(audio_identity, video, **options)
        sources = (shazam, itunes, source_proposal(video))
        if hint:
            sources += (SourceResult("Spotify", "incomplete", "Öffentliche Titelvorschau ist nur Suchkontext; keine Spotify-Tags."),)
        choices, recommendation, reason = prepare_choices(
            sources, cfg["output"],
            audio,
            layout=cfg.get("layout", "album"),
            path_template=cfg.get("path_template", "")
        )
        if hint and audio_identity is not None:
            from .spotify import compatible_title
            if compatible_title(hint.title, audio_identity.title):
                recommendation, reason = None, "Erkannter Titel weicht von der Spotify-Anfrage ab; konkrete Metadatenquelle prüfen/wählen."

        step = "Bestätigung"
        diag.event("app", "phase", step=step)
        preview(audio, choices, recommendation, reason, sources, video)
        _log_preview(diag, audio, choices, recommendation, reason, sources)
        selected, decision = select(choices, recommendation, **options)

        if selected is None:
            outcome, code = decision, 1
            return 1

        step = "Tags / Ablage"
        diag.event("app", "phase", step=step)
        save_confirmed(audio, selected.target, selected.metadata, **options)
        outcome, code = "identified_and_saved", 0
        return 0

    except DownloadRejected as exc:
        outcome, code = "download_rejected", 1
        print(str(exc))

    except KeyboardInterrupt as exc:
        outcome = "interrupted"
        diag.event("app", "interrupted", step=step, source=audio)
        print(f"\nAbgebrochen bei: {step}.", file=sys.stderr)
        if str(exc): print(str(exc), file=sys.stderr)
        code = 130

    except (OSError, ValueError, ScriptError) as exc:
        diag.error("app", "failed", exc, step=step, source=audio)
        print(f"Fehler bei {step}: {exc}", file=sys.stderr)
        code = 2 if step == "Einstellungen" and isinstance(exc, ValueError) else 1
    except Exception as exc:
        diag.error("app", "unexpected_failure", exc, step=step, source=audio)
        raise
    finally:
        if diag.enabled: diag.finish(outcome, code, step=step, source=audio, source_exists=file_exists(audio))

    if audio is not None and Path(audio).is_file(): print(f"MP3 bleibt erhalten: {audio}", file=sys.stderr)
    return code
