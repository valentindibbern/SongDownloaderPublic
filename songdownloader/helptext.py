"""German offline manual and recipes, independent of configuration and media tools."""
from .settings import BITRATES, SETTINGS


EXAMPLES = """Beispiele (VIDEO_ID/ARTIST/TRACK ersetzen; TRACK_ID = 22 Zeichen; URLs zitieren):
  songdl \"https://www.youtube.com/watch?v=VIDEO_ID\"
  songdl --download-only \"https://www.youtube.com/watch?v=VIDEO_ID\"
  songdl --download-only --verbose \"https://www.youtube.com/watch?v=VIDEO_ID\"
  songdl \"https://www.youtube.com/watch?v=VIDEO_ID\" --audio-quality 192K --layout flat
  songdl --output \"D:/Music\" --downloads \"D:/Incoming\" \"https://www.youtube.com/watch?v=VIDEO_ID\"
  songdl --config \"D:/Settings/songdl.json\" config show --json
  songdl config import "D:/Checkout/songdl.local.json"
  songdl config get audio_quality
  songdl config set audio_quality 0
  songdl config set output \"D:/Music\"
  songdl config reset audio_quality
  songdl \"https://www.youtube.com/watch?v=VIDEO_ID\" --path-template \"{albumartist}/{album}/{disc_prefix}{track_prefix}{title}\"
  songdl "https://soundcloud.com/ARTIST/TRACK" --audio-quality 192K
  songdl "https://open.spotify.com/track/TRACK_ID"
  songdl help config
Im Checkout: .\\songdl.cmd oder uv run --locked -- python songdl.py verwenden.
Installiert: sd verwenden. Speichern benötigt eine eigene ausdrückliche Zustimmung.
Im entpackten Programmordner: .\\sd.exe verwenden. --check-bundle prüft die
mitgelieferten Werkzeuge offline. Setup.exe --help erklärt die Wartungsoptionen.
"""

TOPICS = {
    "config": """Konfiguration
  config show [--json] | config get KEY | config set KEY VALUE | config reset KEY
  config import DATEI: öffentliche gespeicherte Quellwerte ins ausgewählte Ziel übernehmen.
  --config DATEI steht zuerst, vor Befehl/URL. Bei show/get/reset und URL-Läufen
  ist eine explizit fehlende Datei ein Fehler. set kann genau die angezeigte
  neue Datei samt Konfigurationsordner nach Zustimmung anlegen.
  Import kann nach Vorschau/Zustimmung das genaue neue Ziel samt Eltern anlegen.
  Relative Quellordner/Werkzeugpfade werden absolut zum Quellordner aufgelöst;
  bloße Werkzeugnamen behalten PATH-Suche, leere Werte ihre Standard-/Fallbacklogik.
  Fehlende Quellwerte lassen Zielwerte stehen; vorhandene öffentliche Werte ersetzen
  angezeigte Zielwerte. Layout/Vorlage bleiben eine gemeinsame Wahl.
  Quelle bleibt unverändert, maximal 1 MiB, keine verknüpften Quell-/Zielpfade.
  Unbekannte/private Quellfelder werden nicht kopiert; unbekannte Zielwerte bleiben.
  Änderungen an Quelle/Ziel nach Vorschau brechen ab; keine Dateisperre für Editoren.
  Nur ausdrückliches j/ja/y/yes bestätigt. Quelle != Ziel; keine Medien/Werkzeuge kopieren.
  Standardwerte < Konfigurationsdatei < temporäre URL-Optionen. Installierte
  Werkzeuge sind Suchstandardwerte, keine zusätzliche Umgebungsvariablen-Ebene.
  show/get lesen nur: keine URL, Programme, Logs oder Ordner notwendig.
  show zeigt Ordner, Qualität und Ablage zuerst. downloads folgt output,
  solange kein eigener Downloadordner gespeichert ist.
  show --json liefert config_path, exists, values und origins (default/config/
  installed; bei URL-Optionen intern cli). Nur öffentliche Werte erscheinen.
  set/reset zeigen Werte, Auswirkungen, Zieldatei, Ordner und Sicherung vorher.
  Bei einer Ablageänderung zeigt die Vorschau einen Pfad mit fiktiven Songdaten.
  Nur j/ja/y/yes bestätigt. Enter, n, EOF und Pipes schreiben nichts; kein --yes.
  Unveränderte Operationen liefern 0 ohne Schreiben/Bestätigung. Reset entfernt
  nur den genannten Override. Andere/alte Felder bleiben erhalten; Formatierung
  kann sich ändern. Ungültiges JSON wird nicht automatisch repariert.
  Die Sicherung .songdl-config-backup-*.json enthält die ursprünglichen Bytes.
  Bei Fehlern gemeldete Datei/Arbeitskopie/Sicherung prüfen, nicht blind löschen.
  Erkannte konkurrierende Änderungen brechen die Veröffentlichung ab. Andere
  Editoren werden nicht gesperrt: während Vorschau/Schreiben nicht parallel editieren.
""",
    "audio": """Audio
  Nur MP3. --audio-quality: VBR 0 (beste) bis 9, oder Bitrate aus der Liste.
  Die Einstellung gilt für die MP3-Konvertierung in beiden Downloadpfaden.
  Bitrate ist ein Konvertierungswunsch, keine verifizierte CBR-Garantie oder
  Verbesserung der Quellqualität. Tagging transcodiert die MP3 nicht erneut.
""",
    "paths": """Pfade und Ablage
  JSON-Ordner und Werkzeugpfade: relativ zur Konfigurationsdatei.
  CLI-Pfade: relativ zum Aufrufordner, unverändertem cwd. config set speichert
  Ordner/Programmpfade absolut; bloße Programmnamen behalten PATH-Suche.
  Leeres output: Musikordner. Leere downloads: <effektives output>/downloads.
  Explizite downloads bleiben unabhängig. Werkzeuge: tools.yt-dlp, tools.ffmpeg,
  tools.deno. Fehlende/leere Einträge nutzen installierte Werkzeuge bzw. PATH.
  album: Albumkünstler oder Künstler / Album oder single / 03- Titel.mp3
  artist: Albumkünstler oder Künstler / 03- Titel.mp3; flat: 03- Titel.mp3
  Fehlende Nummern entfallen; single ist kein erfundener Album-Tag.
  Vorlage mit / und mindestens {title}; erlaubt: {artist}, {albumartist},
  {album}, {title}, {track_prefix}, {disc_prefix}, {year}. Albumkünstler fällt
  auf Künstler zurück. Präfixe sind 03- bzw. 1- mit Leerzeichen; Jahr ggf. leer.
  Keine .mp3-Endung, Ausdrücke, Formatierungen, absoluten/..- oder leeren Teile.
  Namensbestandteile werden bereinigt, lange/ausbrechende Ziele abgelehnt.
  --layout und --path-template schließen sich aus und überschreiben die
  gespeicherte Gegenwahl temporär. config set layout entfernt die Vorlage;
  config set path_template setzt layout=custom. Reset der Vorlage entfernt custom.
  Keine bestehende Musik wird umgeordnet. Vor Zustimmung jedes genaue Ziel prüfen.
""",
    "sources": """Quellen und Zustimmung
  Ein öffentliches YouTube-Video oder experimentell SoundCloud /ARTIST/TRACK.
  YouTube-Kontextparameter entfallen; SoundCloud nur bekannte si/utm-Trackingfelder.
  Keine Sets/Profile, Kurzlinks, privaten Tokens, Cookies, Vorschauen oder DRM.
  SoundCloud benötigt yt-dlp/FFmpeg, kein Deno. Spotify-Titel -> YouTube braucht Deno.
  Spotify: direkte https://open.spotify.com/track/ID (22 Zeichen), optional si.
  Kein Konto/API-Schlüssel; öffentliche Titelvorschau ohne Interpret/Album/Laufzeit.
  Keine lokalisierten Pfade, Alben/Listen/Episoden oder privaten Zugangsdaten.
  Eine YouTube-Suche, höchstens fünf Treffer/Detailprüfungen. Titelgleiche Songs
  können andere Künstler/Versionen sein. Keine Prozent-/Mastergarantie.
  Erst angezeigten v1–v5-Schlüssel wählen (auch bei einem Treffer), danach den
  getrennten Download bestätigen. j/y/Zahl wählen keine erste Audioquelle.
  Enter/n/EOF: vor Download keine Medien. Kein Treffer: abbrechen; kein Fallback.
  Audio kommt von YouTube; Spotify liefert keine Tags und keinen sp-Schlüssel.
  Vor Download Quelle/Format, Unsicherheit, MP3-Ziel und Arbeitsordner prüfen.
  Nur j/ja/y/yes startet Medienschreiben; Enter/n/EOF nicht. Erst danach die
  separate Metadaten-/Ablagewahl. SoundCloud-Schlüssel: sc.
  --download-only beendet den Lauf nach der bestätigten MP3-Konvertierung mit
  gespeichertem Pfad und Status 0. Audioerkennung, Katalogabgleich und Ablage
  entfallen. Spotify-Titelabfrage und YouTube-Quellenwahl gelten weiterhin.
  Direkter YouTube-Download: bei Netzabbruch bis zu zwei automatische Versuche
  im selben Lauf, nach 1 und 3 Sekunden. Nur einen bestätigten Restbereich anhängen.
  Bei Abbruch bleibt die Teildatei erhalten. Ein neuer Aufruf beginnt von vorn.
  Provider-ID-Dateinamen mit Kollisionssuffix; Arbeitsreste bei Fehlern behalten.
  Keine Rohmetadaten/Medien-URLs auf Platte; kein stiller Format-/Quellenwechsel.
  Erkennung ist experimentell; Konflikte/fehlende Daten beachten.
  Angezeigter Schlüssel bestätigt dessen Tags und Ziel sofort. j/ja/y/yes bestätigt
  nur eine vorhandene Hauptempfehlung. n/nein/no, Enter und EOF behalten die Quelle.
  Kein inWork/w-Fallback; keine Pipe/NUL-Zustimmung. Bestehende Ziele nie ersetzen.
  Ohne nutzbaren Vorschlag bleibt der Download unverändert. Teilweise gespeicherte
  Datei plus verbleibende Quelle prüfen, bevor erneut gestartet wird.
""",
    "diagnostics": """Diagnose und Status
  --verbose zeigt bei URL-Läufen das ausgewählte Audioformat, temporäre Dateien
  und bereinigte Werkzeugmeldungen im Terminal. Gilt auch mit --download-only.
  --verbose allein schreibt keine Logs. NO_COLOR schaltet Terminalfarben aus.
  -d/--debug gilt nur für URL-Läufe. Installierte Logs: unter dem Benutzer-
  Installationsordner/logs; Checkout: <Projekt>/logs. Der genaue Laufpfad wird gedruckt.
  app.log, download.log, recognition.jsonl, metadata.jsonl entstehen bei Bedarf.
  Keine automatischen Uploads; persönliche Pfade/Metadaten vor Weitergabe prüfen.
  Hilfe/Version/Beispiele/Konfigurationsbefehle erzeugen keine Diagnoselogs.
  HTTP 429: nicht wiederholt erzwingen. Fehlerschritt und verbliebene Pfade lesen.
  Status: 0 Erfolg; 1 Ablehnung/kein Vorschlag/Fehler/Teilerfolg; 2 ungültige
  Befehle/Werte/Konfiguration; 130 Ctrl+C. uv kann eigene Startfehler liefern.
""",
}


def manual(topic=None):
    settings = "\n".join(f"  {s.flag} VALUE -> {s.key}; Standard: {s.default or '(automatisch/leer)'}; {s.help}" for s in SETTINGS)
    if topic: return (
        TOPICS[topic] + (
            "\n" + settings if topic in ("config", "paths", "audio") else ""
        ) + (
            "\nMP3-Bitraten: " + ", ".join(BITRATES) if topic == "audio" else ""
        )
    )

    return (
            "SongDownloader – Offline-Handbuch\n\n" +
            "\n".join(TOPICS.values()) +
            "\nMP3-Bitraten: " +
            ", ".join(BITRATES) +
            "\nOptionen:\n" +
            settings +
            "\n\n" +
            EXAMPLES
    )
