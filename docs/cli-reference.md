# CLI and settings reference

Use `sd` after installation. In a checkout substitute `.\songdl.cmd`, `uv run --locked -- python songdl.py`, or `uv run --locked -- python -m songdownloader`. No download subcommand is required. Runtime help/prompts are German; these repository guides are English.

Use this page to look up [syntax](#syntax-and-offline-help), [input links](#accepted-link-forms), [settings](#settings-and-temporary-overrides), [effective paths](#resolve-a-path-step-by-step), [JSON output](#read-settings-without-media-work), [saving](#save-or-reset-one-override), [import](#import-public-settings-from-another-file), [filing](#presets-and-custom-paths) or [return codes](#status-and-scope). For a complete interaction, follow the [first-song example](USAGE.md#follow-one-song-from-link-to-library).

## Syntax and offline help

```text
sd [--config FILE] [DOWNLOAD_OPTIONS] URL [DOWNLOAD_OPTIONS]
sd [--config FILE] config show [--json]
sd [--config FILE] config get KEY
sd [--config FILE] config set KEY VALUE
sd [--config FILE] config reset KEY
sd [--config FILE] config import SOURCE_FILE
sd help [config|audio|paths|sources|diagnostics]
sd --help | -v | --version | --manual | --examples
sd --update [PACKAGE]
sd --uninstall
```

`--config` must be first, before the command, other flags and URL; `--config=FILE` is also accepted. Other download options can be before or after the URL. Keep URLs and templates quoted. Use `--` before a positional value beginning with a dash (for example `config set output -- -folder`), or the `--flag=VALUE` form for an option value. Abbreviated/unknown flags and incompatible command/flag combinations are rejected. `--layout` and `--path-template` cannot be combined in one invocation. `--manual`/`--examples` do not accept a URL or download overrides.

`--help` shows a short usage summary with `[url]` first, then a table with short name, long name, value and description. A narrow terminal stacks the description below each option. On supported terminals short flags are green, long flags turquoise and user-supplied values yellow. Set `NO_COLOR` to use plain text. Pipes receive plain text automatically.

Square brackets show an optional group or value in the usage summary, such as `[-h | --help]` or `[--config DATEI]`. An ellipsis inside brackets indicates a variable-length list. Braces show a fixed choice such as `{album,artist,flat}` or related values such as `{KEY WERT}`. Enter the values using the ordinary command syntax shown above.

`--manual` gives the complete terminal reference, `help TOPIC` one section and `--examples` short recipes. These informational commands work with missing/broken configuration, without media tools, network or application logs. An initial uv environment setup can still need internet. See [recipes](cli-examples.md), [usage](USAGE.md) and [diagnosis](TROUBLESHOOTING.md).

`--verbose` shows the selected audio format ID, filenames relative to the displayed working folder and selected sanitized tool messages during download and conversion. It applies to URL runs and can be combined with `--download-only` and `--debug`. Only `--debug` creates persistent application logs. Set `NO_COLOR` to use plain text in a terminal. Redirected output is also plain text.

### Which executable accepts which arguments?

| Command | Use it for |
| --- | --- |
| `sd --help` or `sd -h` | Ordinary CLI syntax, including URL flags |
| `sd config --help` | Configuration subcommands |
| `sd help paths` | Readable guidance on paths and layouts |
| `.\sd.exe --check-bundle` | Standalone program only. Runs the offline self-test as a separate invocation |
| `.\NAME-Setup.exe --verify` | Offline installer only. Validates the embedded copy |
| `.\NAME-Setup.exe` | Install or update that standalone build after review |
| `.\NAME-Setup.exe --uninstall` or `.\NAME-Setup.exe --cleanup` | Separate operations on the active installation or eligible inactive files |
| `sd -v`, `sd --version` | Show the installed version offline |
| `sd --update [PACKAGE]` | Check the newest stable public release or verify a named local release package before starting an installed update |
| `sd --uninstall`, `.\NAME-Setup.exe --uninstall-all` | Review complete removal of owned files and default settings for the current user |

Replace `NAME` with the build name. Use one installer action at a time. The source setup uses [PowerShell scripts](USAGE.md#source-maintenance). A launcher named `sd.exe` from source setup does not contain the standalone self-test.

## Accepted link forms

Supply one complete link. Replace `ID`, `ARTIST` and `TRACK` in the examples. A link passing the syntax check can still fail provider or format checks.

| Input | Example accepted form | Interpretation |
| --- | --- | --- |
| YouTube video | `https://www.youtube.com/watch?v=ID` | One 11-character video ID. Extra playlist, radio and time context is discarded |
| Short YouTube link | `https://youtu.be/ID` | The same ID is used for the canonical watch URL |
| Other YouTube paths | `https://www.youtube.com/shorts/ID`, `/embed/ID`, `/live/ID` | Accepted video paths. The item must still be suitable for a single download |
| SoundCloud | `https://soundcloud.com/ARTIST/TRACK` | A direct public track. Only [known tracking parameters](USAGE.md#experimental-soundcloud-single-tracks) are discarded |
| Spotify | `https://open.spotify.com/track/ID` | A 22-character alphanumeric track ID, optional `si` parameter. Starts a [title search](USAGE.md#experimental-spotify-title-to-youtube-workflow) |

YouTube watch links may also use `youtube.com`, `m.youtube.com` or `music.youtube.com`. Keep `&` inside the quoted URL. A start time never requests a clip. Raw IDs, song names, local file paths, multiple URLs, playlists without a video and credential-bearing links do not provide a supported single-item invocation.

## Settings and temporary overrides

| JSON/config key | Download flag | Default / accepted value |
| --- | --- | --- |
| `audio_quality` | `--audio-quality VALUE` | Text `"0"`; VBR `0`–`9`, or `32K`, `40K`, `48K`, `56K`, `64K`, `80K`, `96K`, `112K`, `128K`, `160K`, `192K`, `224K`, `256K`, `320K` (case-insensitive K) |
| `output` | `--output PATH` | Empty/missing: actual Music folder |
| `downloads` | `--downloads PATH` | Empty/missing: `<effective output>/downloads`; explicit stored folder stays independent |
| `layout` | `--layout NAME` | `album`; preset choices `album`, `artist`, `flat` |
| `path_template` | `--path-template TEMPLATE` | Empty/missing: preset; setting a nonempty template selects `custom` mode |
| `tools.yt-dlp` | `--yt-dlp PROGRAM` | Managed installed executable, otherwise PATH |
| `tools.ffmpeg` | `--ffmpeg PROGRAM` | Managed installed executable, otherwise PATH |
| `tools.deno` | `--deno PROGRAM` | Managed installed executable, otherwise PATH |

All JSON values above are strings; `tools` is an object whose members are strings. Dotted tool keys are for `config get/set/reset`; JSON nests them under `tools`. Unrelated/legacy JSON fields are preserved when saving but not shown by public reads. There is no environment-variable settings layer or persistent debug setting. `-d`/`--debug` is per-run for URL mode only; `--yes`, reset-all and configuration commands that download/install tools are not provided.

Precedence is defaults → selected file → explicit URL flags. Missing/empty configured tool values use managed installed tools if available, then ordinary PATH discovery. A CLI tool flag overrides that choice; a bare program name is looked up on PATH. Nonempty tool paths in JSON resolve against the selected config directory. JSON output/download folders do too. CLI paths, including `--config`, resolve against the caller's cwd; `config set` stores filesystem paths as absolute paths. The caller's cwd is preserved.

Download overrides affect only that invocation; they do not write settings or reorganize existing music. An explicit preset suppresses a stored template for the run, and an explicit template suppresses a stored preset. The input configuration itself must still be valid; run flags are not a way to repair malformed JSON silently. The optional config path does not change the execution mode's diagnostic-root location.

`audio_quality` is passed as the validated yt-dlp `--audio-quality` value. VBR 0 is the existing best-quality default. A bitrate is a conversion request, not a promise to improve source quality or a universal CBR guarantee. Tagging does not transcode the MP3 again. Controlled loopback conversion checks establish local tool mapping/decoding, not YouTube service reliability or every encoder/platform combination.

## Resolve a path step by step

Imagine starting PowerShell in `D:\Session` and selecting `--config "D:\Profiles\home.json"`. The file contains the following values.

```json
{
  "output": "Library",
  "downloads": "",
  "tools": {
    "ffmpeg": "Tools/ffmpeg.exe",
    "deno": "deno"
  }
}
```

| Situation | Effective result |
| --- | --- |
| Read this file | Output is `D:\Profiles\Library`. Downloads inherit `D:\Profiles\Library\downloads` |
| Add `--output "Review"` to a URL run | Output becomes `D:\Session\Review` and inherited downloads move with it for that run |
| Add only `--downloads "Queue"` | The retained MP3 goes under `D:\Session\Queue`. Filing still uses `D:\Profiles\Library` |
| Instead store `"downloads": "Queue"` in the file | Downloads use `D:\Profiles\Queue`, even with a temporary output override |
| Run `config set output "Review"` on the selected file | The proposed stored path is `D:\Session\Review`. Check the dependent downloads path before approving |
| Use the tool entries shown above | FFmpeg resolves to `D:\Profiles\Tools\ffmpeg.exe`. The bare name `deno` requests PATH lookup, even if the installation has a managed copy |

An empty setting and a missing setting can lead to the same effective folder. `config show` reports the result. The change preview distinguishes stored values. An explicit executable path can appear in a valid configuration even if the executable has since been moved. Check that separately before a media run.

## Read settings without media work

`config show` prints the selected file and whether it exists, then shows effective folders, quality and layout before the tools. The downloads line says whether the path follows `output` or was set independently. `config get KEY` prints one effective public value (`tools` can be read as a JSON object). `config show --json` prints only one JSON object to stdout, with these stable top-level keys:

```json
{
  "config_path": "<absolute path>",
  "exists": false,
  "values": {"audio_quality": "0", "output": "<Music>", "downloads": "<Music>/downloads", "layout": "album", "path_template": "", "tools": {"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg", "deno": "deno"}},
  "origins": {"audio_quality": "default", "output": "default", "downloads": "default", "layout": "default", "path_template": "default", "tools.yt-dlp": "default", "tools.ffmpeg": "default", "tools.deno": "default"}
}
```

Angle-bracket values above are explanatory placeholders. Read origins are `default`, `config` or `installed`; temporary download overrides are internally `cli`. Reads do not apply download flags. No terminal consent, URL, output-directory creation, media-library import, external-program execution or diagnostic logging is needed. Missing default configuration yields defaults; an explicitly selected missing file and malformed/invalid settings are errors.

## Save or reset one override

`config set KEY VALUE` and `config reset KEY` first show stored old/new values, effective consequences (including an inherited downloads path), the exact destination, any required config-parent creation, work file and backup. JSON formatting may change. Only explicit `j`/`ja`/`y`/`yes` in a real terminal approves a write. Enter, rejection, EOF or redirected input leaves the file unchanged; no-op changes return 0 without writing or asking.

Set can create the explicitly selected new configuration and its parent after approval; it never falls back to another file. Show/get/reset and download mode reject an explicitly missing file. Reset removes only the named override and shows its fallback. Saving a preset removes a stored custom template; saving a template sets `layout` to `custom`. Resetting the template also removes the automatic `custom` selector. The preview includes these coupled changes and renders a path under the effective output folder using fictional song metadata. Actual paths are reviewed during filing.

The full resulting configuration is validated before writing. Malformed existing JSON is not repaired automatically; unrelated fields remain. Writes through linked configuration files/parents are rejected. An exclusive work file is created beside the selected target and flushed; an existing original is retained byte-for-byte in an exclusively created `.songdl-config-backup-<id>.json`. Publication atomically replaces only the approved config. Backups are not overwritten or automatically deleted. No audio/download folder, tool installation, media move or migration is part of this operation.

Detected changes since preview or during writing abort publication. Other editors are not locked: avoid parallel edits during the preview/write interval. A failed/cancelled write reports the config/work/backup paths to inspect; do not assume a failure after publication means the old settings are still active. Preserve those files until the result is understood. Recovery means reviewing the exact backup and current file before manually restoring settings; it is not permission to overwrite other files.

## Import public settings from another file

```powershell
sd config import "D:/Checkout/songdl.local.json"
sd --config "D:/Settings/songdl.json" config import "D:/Checkout/songdl.local.json"
```

`SOURCE_FILE` is required and resolves from the caller's directory. The target is the installed/checkout configuration, or the initial `--config FILE`. A missing target can be created after approval. Source and target must be different files (including hard-link aliases); linked paths are rejected. The source must be valid UTF-8 JSON (optional BOM), at most 1 MiB, and satisfy current settings validation. Missing/invalid source or malformed existing target is an error, not a reset/repair request.

Only explicitly stored known public keys are merged. Existing public conflicts are replaced exactly as previewed; missing source keys leave target values unchanged. Unknown/private source fields and unknown tools are omitted, while existing unknown target fields remain private and unchanged. A source layout replaces the old template, and a nonempty template selects `custom`; clearing a template clears a coupled `custom` selector. No general profile/credential migration occurs.

Relative output/download folders and known executable paths are stored as absolute paths based on the **source configuration directory**, preserving their meaning in the new location. Bare executable names keep PATH lookup. Empty values retain normal fallback/managed-tool semantics. Paths/programs are not installed, copied or required to exist during import; review the effective paths and tool overrides before approval. No media folder is created or existing music reorganized.

The preview shows source, changed stored/effective public values, exact target/config parent, exclusive working file and original-byte backup where applicable. Only explicit j/ja/y/yes in a real terminal publishes it. Rejection/Enter/EOF/pipes leave source and target unchanged; Ctrl+C returns 130. Repeating an identical import or importing no usable public changes returns 0 without writing/asking. Source and target are rechecked before publication; detected concurrent changes abort and report retained target/work/backup paths. Other editors are not locked. Restore/retry using the [same recovery procedure](#save-or-reset-one-override); do not overwrite a new concurrent edit blindly.

## Presets and custom paths

```text
album:  Album artist or artist/Album or single/03- Title.mp3
artist: Album artist or artist/03- Title.mp3
flat:   03- Title.mp3
```

Album artist falls back to artist. Singles and missing albums use `single` without inventing album tags; missing track numbers omit their prefix. Custom relative templates use `/` and these exact placeholders:

| Placeholder | Meaning |
| --- | --- |
| `{artist}` | Track artist, or empty if absent |
| `{albumartist}` | Album artist, falling back to artist |
| `{album}` | Same album/single rule as the default layout |
| `{title}` | Song title; required somewhere in the template |
| `{track_prefix}` | `03- ` when known, otherwise empty |
| `{disc_prefix}` | `1- ` when known, otherwise empty |
| `{year}` | Known four-digit year, otherwise empty |

Example: `{albumartist}/{album}/{disc_prefix}{track_prefix}{title}`. Do not append `.mp3`; the application does that. No expressions, conditionals, conversions, format specifiers, escaped braces, shell expansion, arbitrary yt-dlp templates, absolute/drive/UNC paths, backslash separators, `..`, control characters or empty components are accepted. If an optional field would leave an entire directory empty, that candidate is unavailable; put optional prefixes/year next to other filename text instead.

Substitutions and rendered components use existing Windows filename sanitization, including reserved names and bounded component lengths. Full path length, collision suffixes and resolved containment are checked; existing destinations are not overwritten. Linked paths escaping output are rejected. Targets are fixed in the preview and reused for filing; late detected path retargeting aborts. Changed settings affect future invocations, not previously approved files.

## Predict the file and tags

Suppose the song is **Blue Hour**, the track artist is **North Pier**, the album artist is **Various Artists**, the album is **Coastline**, the release year is **2024**, and disc 2 contains track 3. The following examples are relative to the effective output folder, before any collision suffix.

| Layout or template | Expected relative file |
| --- | --- |
| `album` | `Various Artists/Coastline/03- Blue Hour.mp3` |
| `artist` | `Various Artists/03- Blue Hour.mp3` |
| `flat` | `03- Blue Hour.mp3` |
| `{artist}/{album}/{disc_prefix}{track_prefix}{title}` | `North Pier/Coastline/2- 03- Blue Hour.mp3` |
| `{year}/{albumartist}/{title}` | `2024/Various Artists/Blue Hour.mp3`. Without a year this candidate would have an empty directory component and be unavailable |

Without album artist, album or track number, the same artist and title under `album` produce `North Pier/single/Blue Hour.mp3`. The fallback folder does not populate the album or album artist tag. If the album describes a known single, the folder can still be `single` even when the proposal contains an album name.

### What approval changes

| Display field | ID3 frame | Stored information when available |
| --- | --- | --- |
| `Titel` | `TIT2` | Song title |
| `Künstler` | `TPE1` | Track artist |
| `Albumkünstler` | `TPE2` | Album artist |
| `Album` | `TALB` | Album name |
| `Datum` | `TDRC` | Proposed date |
| `Track / Disc` | `TRCK` and `TPOS` | Track and disc numbers, with totals when available |

The selected column supplies all seven fields. Missing values remove the corresponding managed frames. Existing comments and cover art are outside this set. The CLI has no field-by-field editor. If the result would lose information you need, decline the choice.

### Length limits and collisions

- Library path components are sanitized and shortened to at most 100 characters before the extension and any collision suffix. Windows-reserved names are prefixed with an underscore. Unsupported filename characters such as `:` become underscores.
- The application checks the full library path against a 240-character limit, including any collision suffix. It also checks the proposed download and staging paths. Shortening `output` alone cannot shorten an independent `downloads` folder.
- If `03- Blue Hour.mp3` already exists during preview, the next free candidate starts at `03- Blue Hour (2).mp3`. A file appearing after preview blocks publication to the approved name. The program does not silently substitute another destination after approval.
- Keep the exact paths from the preview. The program does not search your library for matching audio under a different name.

## Status and scope

Use `--download-only` with a URL to stop after the approved MP3 is saved in the effective download folder. The program prints `MP3 gespeichert` and the exact path. This per-run flag skips post-download audio recognition, catalogue lookup, tagging and filing. For Spotify links, the initial title lookup and explicit YouTube source choice still apply.

Read `$LASTEXITCODE` in PowerShell or `echo %ERRORLEVEL%` in cmd immediately after the command. These codes apply to the application. A failing shell, uv bootstrap or setup script can report its own status.

The approval includes up to two automatic retries for interrupted direct HTTP(S) YouTube audio, with waits of one and three seconds. Retries apply during the same run and append only a verified remaining byte range. See [download recovery](TROUBLESHOOTING.md#resume-an-interrupted-download) for the conditions and retained files.

| Status | URL invocation | Other application commands |
| --- | --- | --- |
| `0` | Approved filing completed or MP3 saved in download-only mode | Information displayed, read succeeded, approved change saved or nothing changed |
| `1` | Rejection, unsupported URL, no usable selection, runtime error or partial completion | Rejected or noninteractive write, or I/O failure |
| `2` | Argument or configuration validation error | Invalid command, key, value or configuration |
| `3` | | Maintenance handed off. Check the separate console for the final result |
| `130` | Interrupted with Ctrl+C | Interrupted operation |

Keep the last message together with the code. In particular, `1` can describe no media, a successfully retained download or a saved target with the source still present. [Check the files](TROUBLESHOOTING.md#find-the-result-of-a-run) before any retry.

Public single YouTube videos and experimental direct SoundCloud tracks use the same invocation. The normal filing workflow has two separate approvals: source/format/download paths first, then metadata/library destination. SoundCloud does not require Deno and offers `sc` for its structured proposal. See [supported SoundCloud URL forms, preview/access limits and retained staging files](USAGE.md#experimental-soundcloud-single-tracks). Spotify track URLs additionally support an experimental account/key-free public-title search: explicitly choose a `v1`–`v5` YouTube source, approve download paths, then separately approve final metadata/filing when using the normal workflow. No Spotify tags or artist/release/duration resolution is provided; see [Spotify URL forms, search limits and recovery](USAGE.md#experimental-spotify-title-to-youtube-workflow). The obsolete Picard backend/plugin has been removed. Unknown legacy settings are preserved generically, without discovery/execution or an automatic migration. Standalone builds include the same workflow. See [Windows build checks](BUILDING.md) for the separate offline checks and pending fresh-system acceptance. Recognition retains its [existing limits](USAGE.md#interpret-recognition-limits).
