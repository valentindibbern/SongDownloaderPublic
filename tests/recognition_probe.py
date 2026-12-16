"""Explicit online development probe; never download, tag or move source audio."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mutagen.mp3 import MP3
from mutagen import MutagenError

from songdownloader.config import find_tool
from songdownloader.diagnostics import bounded, clean_text
from songdownloader.metadata import itunes_proposals
from songdownloader.models import SourceResult
from songdownloader.recognition import identify
from songdownloader.tools import ScriptError


MAX_FILES = 4


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_summary(source):
    return {"status": source.status, "detail": clean_text(source.detail),
            "candidates": [{"key": c.key, "eligible": c.eligible,
                            "metadata": bounded(asdict(c.metadata)), "evidence": clean_text(c.evidence)}
                           for c in source.candidates[:25]]}


def probe(paths, ffmpeg):
    paths = [Path(path).resolve() for path in paths]
    if not 1 <= len(paths) <= MAX_FILES or len(set(paths)) != len(paths):
        raise ValueError("Choose 1-4 distinct existing MP3 files; duplicate files are not retries.")
    if any(not path.is_file() or path.suffix.casefold() != ".mp3" for path in paths):
        raise ValueError("Every input must be an existing local MP3; no downloads are performed.")
    report = {"schema": 1, "files": [], "stopped_reason": "", "unattempted": 0,
              "limits": "Service identities/releases are evidence to review, not automatic correctness or filing acceptance. No retries or alternate endpoints."}
    for index, path in enumerate(paths):
        row = {"file": clean_text(path.name), "source_unchanged": None}
        report["files"].append(row)
        before = None
        recognition = SourceResult("Shazam", "not_queried", "Not attempted")
        release = SourceResult("iTunes", "not_queried", "No stable audio identity; no release query")
        try:
            before = digest(path)
            row["duration_seconds"] = MP3(path).info.length
            recognition = identify(path, ffmpeg)
            stable = next((c.metadata for c in recognition.candidates if c.eligible), None)
            if recognition.status == "technical_failure":
                report["stopped_reason"] = "recognition_technical_failure"
            elif stable is not None:
                release = itunes_proposals(stable, {"duration": row["duration_seconds"]})
                if release.status == "technical_failure":
                    report["stopped_reason"] = "release_technical_failure"
        except KeyboardInterrupt:
            report["stopped_reason"] = "interrupted"
        except (OSError, ValueError, MutagenError, ScriptError) as exc:
            row["error"] = clean_text(exc)
            report["stopped_reason"] = "probe_error"
        finally:
            row["recognition"] = source_summary(recognition)
            row["release"] = source_summary(release)
            if before is not None:
                try:
                    row["source_unchanged"] = digest(path) == before
                except OSError as exc:
                    row["integrity_error"] = clean_text(exc)
                if row["source_unchanged"] is not True:
                    report["stopped_reason"] = "source_changed_or_unavailable"
        if report["stopped_reason"]:
            report["unattempted"] = len(paths) - index - 1
            break
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=(
        "Online development probe: reuse 1-4 local MP3s read-only; at most three 12-second Shazam samples per eligible file, "
        "optional existing bounded iTunes lookup for stable identities. Stop on the first technical failure. JSON to stdout; no persistent logs."))
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--ffmpeg", default="", help="Existing FFmpeg executable; default PATH discovery")
    args = parser.parse_args(argv)
    try:
        report = probe(args.files, find_tool("ffmpeg", args.ffmpeg))
    except (OSError, ValueError) as exc:
        print(f"Probe not started: {clean_text(exc)}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 130 if report["stopped_reason"] == "interrupted" else 1 if report["stopped_reason"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
