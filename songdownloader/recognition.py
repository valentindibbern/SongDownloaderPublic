"""Bounded Shazam recognition of three twelve-second samples."""
import asyncio
from dataclasses import dataclass
from pathlib import Path
import tempfile
import time

from mutagen.mp3 import MP3
from shazamio import Shazam
from shazamio.client import HTTPClient
from shazamio.exceptions import RateLimited
from aiohttp_retry import ExponentialRetry

from .models import Candidate, Metadata, SourceResult, source_candidates
from .tools import ScriptError, run
from .diagnostics import DISABLED


def extract_sample(audio, destination, position, ffmpeg, *, diagnostics=None):
    run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-y",
            "-ss",
            str(position),
            "-i",
            str(audio),
            "-t",
            "12",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "44100",
            str(destination)
        ],
        quiet=not (diagnostics and diagnostics.enabled),
        **({"diagnostics": diagnostics} if diagnostics else {})
    )


@dataclass(frozen=True)
class SampleResponses:
    answers: tuple[dict, ...]
    failure: str = ""


def failure_message(exc):
    if isinstance(exc, RateLimited): return "Shazam begrenzt Anfragen (HTTP 429). Bitte später erneut versuchen."
    if isinstance(exc, TimeoutError): return "Shazam antwortet nicht innerhalb von 25 Sekunden."
    return f"Audioerkennung fehlgeschlagen: {type(exc).__name__}: {exc}"


def proposal(answers, duration, positions=None, failure=""):
    matches = {}
    invalid = False
    for index, answer in enumerate(answers):
        if not isinstance(answer, dict) or not isinstance(answer.get("matches"), list):
            invalid = True
            continue
        if not answer["matches"]: continue
        track = answer.get("track")
        if not isinstance(track, dict) or not track.get("key") or not track.get("title") or not track.get("subtitle"):
            invalid = True
            continue
        if not isinstance(track["title"], str) or not isinstance(track["subtitle"], str):
            invalid = True
            continue
        key = str(track["key"])
        matches.setdefault(key, []).append((index, track))
    if invalid:
        message = "Shazam liefert eine unvollständige oder unerwartete Erkennungsantwort."
        if not matches: raise ScriptError(message)
        failure = " ".join(filter(None, (failure, message)))
    if not matches:
        return SourceResult(
            "Shazam",
            "technical_failure" if failure else "no_match",
            failure or "Shazam hat in den geprüften Ausschnitten keinen Song erkannt."
        )

    conflict = len(matches) > 1
    candidates = []

    for key, group in matches.items():
        track = group[0][1]
        hub = track.get("hub") if isinstance(track.get("hub"), dict) else {}
        apple_id = str(hub.get("adamid") or "")
        stable = not failure and not conflict and (duration < 24 or len(group) >= 2)
        support = ", ".join(
            f"{positions[index]:.1f} s" if positions and index < len(positions) else
            f"Ausschnitt {index + 1}" for index, _ in group
        )

        evidence = f"Shazam: {len(group)}/{len(answers)} Ausschnitte ({support})."

        if not stable: evidence += " Nur Ausschnitt erkannt; Gesamtaufnahme unbestätigt."
        if conflict: evidence += " Widersprüchliche Song-IDs; keine Gesamtzuordnung."
        if failure: evidence += " " + failure
        metadata = Metadata(
            title=track["title"].strip(),
            artist=track["subtitle"].strip(),
            shazam_id=key, apple_id=apple_id if apple_id.isdigit() else "",
            duration=duration,
            notes=(evidence,)
        )
        candidates.append(
            Candidate(
                "",
                metadata,
                evidence,
                stable and metadata.identified,
                (
                    ("title", "Shazam"),
                    ("artist", "Shazam")
                )
            )
        )

    status = "technical_failure" if failure else "conflict" if conflict else "results"
    detail = failure or (
        "Widersprüchliche Ausschnitte: konkrete Quelle wählen; keine Hauptempfehlung." if conflict else
        candidates[0].evidence
    )
    return SourceResult("Shazam", status, detail, source_candidates("s", candidates))


def answer_summary(answer):
    if not isinstance(answer, dict): return {"type": type(answer).__name__}

    matches, track = answer.get("matches"), answer.get("track")
    track = track if isinstance(track, dict) else {}
    hub = track.get("hub") if isinstance(track.get("hub"), dict) else {}

    return {
        "fields": list(answer)[:40],
        "fields_truncated": len(answer) > 40,
        "matches_present": "matches" in answer,
        "matches_type": type(matches).__name__,
        "match_count": len(matches) if isinstance(matches, list) else None,
        "match_ids": [item.get("id") for item in matches[:40] if isinstance(item, dict)] if isinstance(matches, list) else [],
        "match_ids_truncated": isinstance(matches, list) and len(matches) > 40,
        "track": {key: track.get(key) for key in ("key", "title", "subtitle")},
        "apple_id": hub.get("adamid")
    }


async def recognize_samples(samples, *, diagnostics=None):
    diag = diagnostics or DISABLED
    answers = []
    async with HTTPClient(retry_options=ExponentialRetry(attempts=1)) as http:
        async with Shazam(http_client=http) as shazam:
            for index, sample in enumerate(samples, 1):
                started = time.monotonic()
                diag.event(
                    "recognition",
                    "request_started",
                    sample=index,
                    host="amp.shazam.com",
                    timeout=25,
                    attempts=1,
                    library="shazamio",
                    boundary="Shazam.recognize; HTTP-Details nicht verfügbar"
                )

                try:
                    answer = await asyncio.wait_for(shazam.recognize(sample), timeout=25)
                    answer = answer.model_dump(mode="json") if hasattr(answer, "model_dump") else answer
                    answers.append(answer)
                    diag.event(
                        "recognition",
                        "response",
                        sample=index,
                        elapsed=time.monotonic() - started,
                        http_status=None,
                        retry_after=None,
                        http_details="nicht verfügbar",
                        answer=answer_summary(answer)
                    )
                except BaseException as exc:
                    diag.error(
                        "recognition",
                        "request_failed",
                        exc,
                        sample=index,
                        elapsed=time.monotonic() - started,
                        http_status=429 if isinstance(exc, RateLimited) else getattr(exc, "status", None),
                        status_source="Bibliotheksausnahme RateLimited" if isinstance(exc, RateLimited) else "Ausnahme, soweit verfügbar",
                        retry_after=None
                    )

                    if not isinstance(exc, Exception): raise
                    return SampleResponses(tuple(answers), failure_message(exc))
    return SampleResponses(tuple(answers))


def identify(audio: Path, ffmpeg: str, *, diagnostics=None) -> SourceResult:
    diag = diagnostics or DISABLED
    options = {"diagnostics": diag} if diag.enabled else {}
    try:
        duration = MP3(audio).info.length
        diag.event("recognition", "audio", path=audio, duration=duration)

        if duration < 3:
            diag.event("recognition", "deferred", reason="audio_too_short", duration=duration)
            return SourceResult("Shazam", "deferred", "Audio ist zu kurz für eine verlässliche Erkennung.")

        if duration > 600:
            diag.event("recognition", "deferred", reason="audio_over_ten_minutes", duration=duration)
            return SourceResult("Shazam", "deferred", "Aufnahme länger als 10 Minuten: keine Gesamtzuordnung anhand kurzer Songausschnitte.")

        positions = [max(0, min(duration - 12, duration * fraction)) for fraction in (.1, .45, .75)]
        positions = list(dict.fromkeys(positions))

        with tempfile.TemporaryDirectory(prefix="songdl-shazam-") as temp:
            samples = []
            for index, position in enumerate(positions):
                sample = Path(temp) / f"sample-{index}.wav"
                diag.event(
                    "recognition",
                    "sample",
                    number=index + 1,
                    start=position,
                    requested_length=12,
                    available_length=min(12, duration - position)
                )
                extract_sample(audio, sample, position, ffmpeg, **options)
                samples.append(sample)

            responses = asyncio.run(recognize_samples(samples, **options))
            result = proposal(responses.answers, duration, positions, responses.failure)
            diag.event(
                "recognition",
                "result",
                reason=result.status,
                detail=result.detail,
                candidates=[
                    {
                        "candidate_id": c.key,
                        "metadata": c.metadata.__dict__,
                        "evidence": c.evidence
                     } for c in result.candidates
                ]
            )
            return result

    except RateLimited as exc:
        diag.error(
            "recognition",
            "failed",
            exc,
            reason="rate_limited",
            http_status=429,
            status_source="Bibliotheksausnahme RateLimited",
            retry_after=None
        )
        raise ScriptError("Shazam begrenzt Anfragen (HTTP 429). Bitte später erneut versuchen.") from exc

    except TimeoutError as exc:
        diag.error("recognition", "failed", exc, reason="timeout")
        raise ScriptError("Shazam antwortet nicht innerhalb von 25 Sekunden.") from exc

    except (KeyboardInterrupt, ScriptError) as exc:
        diag.error("recognition", "failed", exc, reason="interrupted" if isinstance(exc, KeyboardInterrupt) else "processing_or_protocol_error")
        raise

    except Exception as exc:
        diag.error("recognition", "failed", exc, reason="technical_error")
        raise ScriptError(f"Audioerkennung fehlgeschlagen: {type(exc).__name__}: {exc}") from exc
