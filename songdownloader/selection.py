"""Immutable choices, transparent recommendations and static terminal tables."""
from dataclasses import replace
import sys

from .diagnostics import DISABLED
from .library import count, target_path
from .tools import ScriptError
from .terminal import columns, display, terminal_width, wrap


def prepare_choices(sources, output, audio, *, layout="album", path_template=""):
    choices = []
    for source in sources:
        for candidate in source.candidates:
            try: candidate = replace(
                candidate,
                target=target_path(
                    output,
                    audio,
                    candidate.metadata,
                    layout=layout,
                    path_template=path_template
                )
            )
            except (OSError, ValueError, ScriptError) as exc: candidate = replace(candidate, unavailable=str(exc))
            choices.append(candidate)

    selectable = [c for c in choices if c.selectable and c.eligible]

    # Conflicting acoustic identities cannot be resolved by search order or votes.
    conflict = any(source.source == "Shazam" and len(source.candidates) > 1 for source in sources)
    main, reason = None, "Keine sichere Hauptempfehlung; konkrete Quelle wählen."

    if not conflict:
        shazam = [c for c in selectable if c.metadata.source == "Shazam"]
        itunes = [c for c in selectable if c.metadata.source == "iTunes"]
        structured = [c for c in selectable if c.metadata.source in {"YouTube", "SoundCloud"}]
        if len(itunes) == 1: main, reason = itunes[0].key, itunes[0].evidence
        elif len(shazam) == 1: main, reason = shazam[0].key, "Bestätigte Shazam-Identität; Albumdaten bleiben offen."
        elif len(structured) == 1:
            main, reason = structured[0].key, f"Strukturierte {structured[0].metadata.source}-Quelldaten; keine akustische Bestätigung."

    return tuple(choices), main, reason


def table(headers, rows, width):
    label_width = min(15, max(6, width // 3))
    cell_width = max(4, (width - label_width - 3 * (len(headers) + 1) - 1) // len(headers))
    widths = [label_width] + [cell_width] * len(headers)
    border = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    lines = [border]
    for values in [("Feld", *headers), *rows]:
        parts = [wrap(value, w) for value, w in zip(values, widths)]
        for index in range(max(map(len, parts))):
            cells = [part[index] if index < len(part) else "" for part in parts]
            lines.append("| " + " | ".join(cell + " " * (w - columns(cell)) for cell, w in zip(cells, widths)) + " |")
        lines.append(border)
    return lines


def preview(audio, choices, main, reason, sources, video, *, stream=None):
    stream = stream or sys.stdout
    width = terminal_width(stream)
    lines = ["", "Songvorschläge"]
    if video.get("requested_spotify"):
        lines.extend(wrap(f"Angefordert: Spotify-Titelvorschau {video.get('requested_title')}; {video['requested_spotify']}", width))
        lines.extend(wrap("Tatsächliches Audio: YouTube; Spotify-Vorschau genehmigt weder Tags noch Bibliotheksablage.", width))

    statuses = {
        "results": "Vorschläge",
        "no_match": "kein Treffer",
        "technical_failure": "technischer Fehler",
        "deferred": "zurückgestellt",
        "not_queried": "nicht abgefragt",
        "incomplete": "unvollständig",
        "conflict": "Widerspruch"
    }
    for source in sources: lines.extend(wrap(f"{source.source} [{statuses[source.status]}]: {source.detail}", width))
    context_labels = ("Track", "Uploader") if video.get("provider") == "SoundCloud" else ("Video", "Kanal")

    for label, value in ((context_labels[0], video.get("title")), (context_labels[1], video.get("channel")), ("Quelle", audio)):
        lines.extend(wrap(f"{label}: {display(value)}", width))

    lines.extend(wrap(f"Hauptempfehlung: [{main}] {reason}" if main else reason, width))

    # Keep all received alternatives visible, with stable keys across groups.
    group_size = max(1, min(3, (width - 19) // 27))
    fields = (
        ("Titel", lambda m: m.title),
        ("Künstler", lambda m: m.artist),
        ("Albumkünstler", lambda m: m.albumartist),
        ("Album", lambda m: m.album),
        ("Typ", lambda m: m.release_type),
        ("Datum", lambda m: m.date),
        ("Track / Disc", lambda m: f"{count(m.track, m.track_count) or 'nicht gefunden'} / {count(m.disc, m.disc_count) or 'nicht gefunden'}")
    )

    for start in range(0, len(choices), group_size):
        group = choices[start:start + group_size]
        headers = [
            f"[{c.key}] {c.metadata.source}" + (" HAUPT" if c.key == main else "") for c in group
        ]
        rows = [
            (label, *(value(c.metadata) for c in group)) for label, value in fields
        ]
        rows += [
            ("Beleg", *(c.evidence for c in group)),
            ("Auswahl", *("Tags schreiben und ablegen" if c.selectable else "nicht auswählbar" for c in group))
        ]
        lines.extend(table(headers, rows, width))
        for candidate in group:
            if candidate.target:
                lines.extend(wrap(f"[{candidate.key}] Ziel: {display(candidate.target)}", width))
            if candidate.unavailable:
                lines.extend(wrap(f"[{candidate.key}] Nicht auswählbar: {candidate.unavailable}", width))
    lines.extend(
        wrap(
            "Auswahl ersetzt Titel, Künstler, Albumkünstler, Album, Datum, Track und Disc. "
            "Fehlende dieser Werte werden entfernt; andere Tags bleiben erhalten.",
            width
        )
    )
    lines.extend(
        wrap(
            "n / Enter / EOF: keine Tags oder Ablage; unveränderte MP3 bleibt an der oben gezeigten Quelle.",
            width
        )
    )
    lines.extend(
        wrap(
            "y / yes / j / ja = Hauptempfehlung; Quellen mit ihrem angezeigten Schlüssel wählen.",
            width
        )
    )
    stream.write("\n".join(lines) + "\n")
    stream.flush()


def select(choices, main, *, diagnostics=None):
    diag = diagnostics or DISABLED
    if not any(candidate.selectable for candidate in choices):
        diag.event("metadata", "decision", decision="no_usable_proposal")
        return None, "no_usable_proposal"
    by_key = {candidate.key: candidate for candidate in choices}
    while True:
        try: answer = input("Auswahl (n/Enter = behalten): ").strip().casefold()

        except EOFError:
            diag.event("metadata", "decision", decision="eof")
            return None, "eof"

        except KeyboardInterrupt:
            diag.event("metadata", "decision", decision="interrupted")
            raise

        if answer in {"", "n", "no", "nein"}:
            diag.event("metadata", "decision", decision="rejected")
            return None, "rejected"

        key = main if answer in {"y", "yes", "j", "ja"} else answer
        candidate = by_key.get(key)

        if candidate is not None and candidate.selectable:
            diag.event(
                "metadata",
                "decision",
                decision="confirmed",
                candidate_id=candidate.key,
                source=candidate.metadata.source,
                target=candidate.target
            )
            return candidate, "confirmed"
        diag.event("metadata", "invalid_input")
        if answer in {"y", "yes", "j", "ja"} and main is None:
            print("Keine Hauptempfehlung vorhanden; y schreibt nichts.")
        elif answer in {"s", "i", "yt", "sc"} and answer not in by_key:
            alternatives = [c.key for c in choices if c.key.startswith(answer) and c.selectable]
            if alternatives: print("Mehrere Vorschläge: " + " / ".join(alternatives))
        print("Keine eindeutige verfügbare Auswahl. Angezeigten Schlüssel wählen oder n zum Behalten.")
