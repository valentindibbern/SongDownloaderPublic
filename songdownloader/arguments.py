"""Offline CLI parsing, independent of media execution and external packages."""
import argparse
import sys

from . import __version__
from .cli_help import DOWNLOAD_USAGE, HelpParser
from .config_commands import selected_path
from .filing import LAYOUTS, validate_template
from .helptext import TOPICS
from .settings import BY_KEY, SETTINGS, quality


def argument_type(validator):
    def convert(value):
        try:
            return validator(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from exc
    return convert


def parser_for(prog, **kwargs):
    kwargs.setdefault("allow_abbrev", False)
    parser = HelpParser(prog=prog, **kwargs)
    parser._positionals.title = "Argumente"
    parser._optionals.title = "Optionen"
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction):
            action.help = "Diese Hilfe anzeigen und beenden"
    return parser


def parse_invocation(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    config_path = None
    if argv and (argv[0] == "--config" or argv[0].startswith("--config=")):
        if argv[0] == "--config":
            if len(argv) < 2 or argv[1].startswith("--"):
                parser_for("songdl").error("--config benötigt einen Dateipfad.")
            config_path, argv = argv[1], argv[2:]
        else:
            config_path, argv = argv[0].split("=", 1)[1], argv[1:]
        if not config_path:
            parser_for("songdl").error("--config benötigt einen Dateipfad.")
        config_path = selected_path(config_path)
    if argv and argv[0] == "config":
        return _parse_config(argv[1:], config_path)
    if argv and argv[0] == "help":
        parser = parser_for("songdl help", description="Offline-Handbuch nach Thema")
        parser.add_argument("topic", nargs="?", choices=tuple(TOPICS))
        args = parser.parse_args(argv[1:])
        args.mode, args.config = "help", config_path
        return args
    if argv and argv[0] in ("--update", "--uninstall") and config_path is None:
        parser = parser_for(f"songdl {argv[0]}")
        if argv[0] == "--update":
            parser.add_argument("package", nargs="?", metavar="PAKET")
        args = parser.parse_args(argv[1:])
        args.mode = argv[0][2:]
        return args
    options = argv[:argv.index("--")] if "--" in argv else argv
    if any(token.split("=", 1)[0] in ("--update", "--uninstall") for token in options):
        parser_for("songdl").error("--update und --uninstall müssen allein aufgerufen werden.")
    return _parse_download(argv, config_path)


def _parse_config(argv, config_path):
    parser = parser_for("songdl [--config DATEI] config", description="Öffentliche Einstellungen lesen oder nach Vorschau speichern.")
    commands = parser.add_subparsers(dest="action", required=True, title="Befehle", parser_class=parser_for)
    show = commands.add_parser("show", help="Effektive Werte und Herkunft", allow_abbrev=False)
    show.add_argument("--json", action="store_true", help="Stabile JSON-Ausgabe ohne Zusatztext")
    get = commands.add_parser("get", help="Einen effektiven Wert lesen", allow_abbrev=False)
    get.add_argument("key", choices=(*BY_KEY, "tools"))
    importer = commands.add_parser("import", help="Öffentliche Einstellungen aus einer JSON-Datei nach Vorschau übernehmen", allow_abbrev=False)
    importer.add_argument("source", metavar="DATEI", help="Unveränderte Quelldatei; relative Pfade bleiben auf deren Ordner bezogen")
    for name, help_text in (("set", "Einen Wert nach Zustimmung speichern"), ("reset", "Einen Override nach Zustimmung entfernen")):
        usage = "%(prog)s [-h | --help] {KEY WERT}" if name == "set" else None
        command = commands.add_parser(name, help=help_text, usage=usage, allow_abbrev=False)
        command.add_argument("key", choices=tuple(BY_KEY))
        if name == "set":
            command.add_argument("value", help="Neuer Textwert; für leere Werte \"\" verwenden")
    args = parser.parse_args(argv)
    args.mode, args.config = "config", config_path
    return args


def _parse_download(argv, config_path):
    if not argv:
        parser_for("songdl").exit(2, 'Aufruf: songdl "URL"\nHilfe:  songdl --help\n')
    parser = parser_for(
        "songdl",
        usage=DOWNLOAD_USAGE,
        description="Einzeltrack prüfen, Download bestätigen und als MP3 ablegen.",
        summary=(
            "songdl [--config DATEI] config BEFEHL",
            "songdl help [THEMA]",
            "songdl --update [PAKET] | songdl --uninstall",
        ),
        epilog="Die Konfigurationsoption muss beim Aufruf an erster Stelle stehen.",
    )
    parser.add_argument("url", nargs="?", help="YouTube-/SoundCloud-Einzeltrack oder Spotify-Track als YouTube-Titelvorlage (ohne Konto/Schlüssel)")
    parser.add_argument("--config", metavar="DATEI", help="Konfigurationsdatei zuerst angeben")
    if any(token == "--config" or token.startswith("--config=") for token in argv[:argv.index("--") if "--" in argv else len(argv)]):
        parser.error("--config DATEI muss zuerst vor Befehl/Optionen/URL stehen.")
    parser.add_argument("-v", "--version", action="version", version=f"SongDownloader {__version__}", help="Anwendungsversion anzeigen")
    parser.add_argument("--update", metavar="PAKET", nargs="?", help="Aus Release oder Paket aktualisieren")
    parser.add_argument("--uninstall", action="store_true", help="App und zugehörige Daten entfernen")
    parser.add_argument("-d", "--debug", action="store_true", help="Lokale, bereinigte Diagnoselogs")
    parser.add_argument("--verbose", action="store_true", help="Download und Konvertierung im Detail")
    parser.add_argument("--download-only", action="store_true", help="Nach Freigabe nur MP3 speichern")
    info = parser.add_mutually_exclusive_group()
    info.add_argument("--manual", action="store_true", help="Vollständiges Offline-Handbuch")
    info.add_argument("--examples", action="store_true", help="Kurze Aufrufbeispiele")
    layout_group = parser.add_mutually_exclusive_group()
    for setting in SETTINGS:
        owner = layout_group if setting.kind in ("layout", "template") else parser
        help_text = f"Ablageschema (Standard: {setting.default})" if setting.kind == "layout" else setting.help
        if setting.kind == "quality":
            help_text += f" (Standard: {setting.default})"
        options = {"dest": setting.key.replace(".", "_"), "default": None, "help": help_text}
        if setting.kind != "layout":
            options["metavar"] = {"template": "VORLAGE", "folder": "ORDNER", "tool": "PROGRAMM"}.get(setting.kind, "WERT")
        if setting.kind == "layout":
            options["choices"] = LAYOUTS
        if setting.kind in ("quality", "template"):
            options["type"] = argument_type(quality if setting.kind == "quality" else validate_template)
        owner.add_argument(setting.flag, **options)
    args = parser.parse_args(argv)
    args.overrides = {s.key: getattr(args, s.key.replace(".", "_")) for s in SETTINGS
                      if getattr(args, s.key.replace(".", "_")) is not None}
    args.mode = "manual" if args.manual else "examples" if args.examples else "download"
    if args.mode != "download" and (args.url is not None or args.overrides or args.download_only or args.verbose):
        parser.error("Handbuch/Beispiele nicht mit URL oder Download-Optionen kombinieren.")
    if args.mode == "download" and args.url is None:
        parser.error("Eine Video-URL oder ein config/help-Befehl ist erforderlich.")
    args.config = config_path
    return args
