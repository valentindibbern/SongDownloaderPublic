# Install and use SongDownloader

This guide covers the current Windows x64 application. Installation targets Windows 10/11 x64; fresh-system/OS-version acceptance is still open. SoundCloud input and Spotify-title-to-YouTube search are experimental with the limits below. Recognition is experimental: review every proposal.

**First time here?** [Choose a mode](#choose-how-to-run), [verify startup](#install-and-check-startup) and [follow one song](#follow-one-song-from-link-to-library). If you already have an MP3, [locate the result](TROUBLESHOOTING.md#find-the-result-of-a-run) before starting another download.

**Returning users** can jump to [SoundCloud](#experimental-soundcloud-single-tracks), [Spotify](#experimental-spotify-title-to-youtube-workflow), [settings](#locate-files-and-change-settings), [maintenance](#update-or-uninstall) or [recognition limits](#interpret-recognition-limits).

## Choose how to run

| Mode | Command | Requirements |
| --- | --- | --- |
| Standalone folder | `.\sd.exe` inside the extracted program folder | Keep the folder together. No installation or PATH change |
| Offline installation | `sd` | One checked Setup executable with built-in Python and media tools |
| Source installation | `sd` | Run setup once; its private Python, libraries and media tools are managed for you |
| Development/source checkout | `.\songdl.cmd` from the project root | Install development prerequisites and run `uv sync --locked`; see [development](DEVELOPMENT.md) |

The 1.1.0 release uses the source setup route. Obtain its checked source ZIP from the release download page. Standalone ZIP and single-file installer packages are unsigned [development builds](BUILDING.md). Use the scripts and guides matching the version you obtained. All three Windows application modes above share installed settings and logs. Checkout mode keeps its own files.

Choose source setup if you have the release archive and want a command available from any directory. Choose the standalone folder to try a checked build without registering a command. Choose offline setup to use that build from any directory. For code changes, use a checkout. Running `sd` inside a checkout can still start an older installed copy.

### Identify the files you received

| What you see after extraction | Next step |
| --- | --- |
| `songdl.py`, `pyproject.toml`, `scripts` | Open PowerShell here for [source setup](#source-setup) or [development](DEVELOPMENT.md#prepare-a-checkout) |
| `build.json`, `SHA256SUMS.txt`, one ZIP and one setup executable | This is the outer build package. [Verify the three files](BUILDING.md#verify-the-package-in-powershell), then choose one route |
| `SongDownloader\sd.exe` and `SongDownloader\_internal` | This is the extracted program. Open PowerShell inside `SongDownloader` and keep its contents together |
| Only a copied `sd.exe` | Return to the complete package. The source launcher needs its installation and the standalone executable needs its adjacent runtime |

Commands below use PowerShell. Replace uppercase example IDs, `NAME` and sample paths. A path written as `%APPDATA%` describes a Windows location. In PowerShell use `$env:APPDATA`. Open a terminal first so messages stay visible after the program exits.

## Install and check startup

### Offline setup or standalone folder

1. Obtain an authorized build. Compare SHA-256 with the trusted build record before running any file. Allow space for temporary extraction, the new folder and any previous installation. Use an interactive terminal. Check `Get-Command sd -All` for aliases or other commands that could shadow the application. Resolve conflicts first.
2. Replace NAME with the full artifact basename. Run `.\NAME-Setup.exe --verify` to check the payload without installing. Run `.\NAME-Setup.exe` and review the build, previous version, settings, staging and final destinations and user PATH change. Only `y`, `yes`, `j` or `ja` approves. Enter, refusal, EOF and redirected input cannot approve. No administrator rights, execution policy change or component downloads are required. The setup uses Windows PowerShell for the running-process check.
3. Restart the terminal host. Check `Get-Command sd -All`, `sd --version` and `sd --help`. The installed command should resolve to `%LOCALAPPDATA%\SongDownloader\bin\sd.exe`. Setup prints its absolute path for immediate testing. The installer file is no longer needed to run the program. Keep or reacquire a verified copy for maintenance.
4. Alternatively, extract the **whole** ZIP to an empty folder. From the extracted SongDownloader directory run `.\sd.exe --check-bundle`, then `.\sd.exe --help`. This route does not register a global command. Move the whole folder together. Network-based music functions still require internet and separate approval.

### Source setup

1. Obtain an authorized source archive or checkout and unpack it into a writable directory. Git is not required for an archive. Open Windows PowerShell in its top-level directory, where `songdl.py` and `scripts/` are present.
2. Run:

   ```powershell
   powershell -NoProfile -File .\scripts\install-sd.ps1
   ```

3. Read the proposed destinations/downloads and explicitly approve if they are correct. Setup requires an interactive console, internet and at least 2 GB free space. It reports provisioning, verification and activation as short steps. It provisions private uv/Python, locked libraries, yt-dlp/EJS, FFmpeg/FFprobe and Deno; then checks imports and MP3 encoding. Tool sources are in [the notices](../install/NOTICE.md). It does not change machine PATH or weaken execution policy.
4. Restart your terminal/host, then run:

   ```powershell
   sd --help
   sd --version
   ```

Both commands should return 0; version prints the installed application version. They do not download audio or create application diagnostic logs. For immediate testing before a host restart, use the absolute launcher printed by setup. In PowerShell, put `&` before a quoted executable path.

Application/tools live under `%LOCALAPPDATA%\SongDownloader`. Setup adds only its own `bin` to user PATH. Another `sd` command blocks setup; a startup failure is handled in [troubleshooting](TROUBLESHOOTING.md). If organizational policy blocks the script, use an approved installation procedure rather than changing the policy blindly.

### Check the active copy before downloading

For a registered installation, run these lines separately. From an extracted folder use `.\sd.exe` for the last three commands, and from a checkout use `.\songdl.cmd`.

```powershell
Get-Command sd -All | Select-Object CommandType, Source, Definition
sd --version
sd config show
sd config get downloads
```

Check the first command that PowerShell resolves, the selected configuration file and the download directory. A missing default file with defaults shown is normal on first use. A custom path pointing to an old drive or checkout deserves review before you continue. These reads do not create your music folders or prove that the paths are writable. See [command resolution](TROUBLESHOOTING.md#check-which-copy-starts) if the results surprise you.

## Download, review and decide

`VIDEO_ID` below is a placeholder: replace it with the ID from a real YouTube video you intend to download. Quote the complete URL. For installed use:

```powershell
sd "https://www.youtube.com/watch?v=VIDEO_ID"
```

For checkout use, run the same URL with `.\songdl.cmd` from the project root. One item is processed; copied YouTube radio/playlist/time parameters are discarded. A playlist/channel URL alone is not accepted. You need internet and a real interactive terminal; piped input and Windows NUL cannot approve processing.

For one invocation you can add `--audio-quality 192K`, `--output PATH`, `--downloads PATH`, `--layout artist` or a constrained `--path-template`. These overrides are not saved. Default quality is still MP3 VBR 0; higher requested bitrate cannot restore missing source detail. `--config FILE` selects a settings file and must be the first option. See [the reference](cli-reference.md) for all options, precedence, templates and [copyable alternatives](cli-examples.md).

1. Review the pre-download source/format, duration/availability, uncertainty and exact retained/staging paths. Only j/ja/y/yes starts the download. Rejection, Enter or EOF creates no media folders/files.
2. Wait for the approved download/conversion and metadata proposal. A full download bar does not mean recognition or filing has finished. Normal output is intentionally quiet between the bar and the static table.
3. Read the title/artist/release fields, source warnings, missing values, original `Quelle` and each candidate's exact `Ziel`. These are the paths relevant to your decision.
4. Select only a proposal you want to apply, or retain the download:

   | Input | Result |
   | --- | --- |
   | Displayed source key, such as `s`, `i1`, `yt` or `sc` | Approve that selectable proposal's tags and destination |
   | `j` / `ja` / `y` / `yes` | Approve the marked main recommendation; without one, nothing is approved |
   | `n` / `nein` / `no`, Enter or EOF | Retain the download without researched tag/file changes |
   | Ctrl+C | Cancel; read any retained/saved-path message before deciding what to do next |

   Use the key exactly as displayed. A single iTunes result is labelled `i`, for example. If `i1` and `i2` are displayed, `i` does not choose between them. Invalid input asks again without changing the proposals. If nothing is usable, the download is retained without asking you to approve a fallback move.

5. Check the exit status and reported file state. In PowerShell, read `$LASTEXITCODE` immediately after the command. `0` means completed approved filing; `1` means rejection, no usable proposal or failure/partial completion; `2` means argument errors; `130` means Ctrl+C. uv bootstrap failures have uv's own status.

For example, if the displayed `i1` contains the release you want, typing `i1` at `Auswahl (n/Enter = behalten):` approves it immediately. There is no later confirmation screen. This is an interaction example, not evidence that any particular recording is recognized correctly.

Approval replaces title, artist, album artist, album, date, track and disc tags. Missing values remove old entries in those fields; other tags remain. The MP3 is not transcoded again for tagging. Existing destinations are never overwritten. If publication succeeds but source removal fails, both paths are reported as partial completion: inspect them before retrying. See [failure diagnosis](TROUBLESHOOTING.md).

### Save only the MP3

```powershell
sd --download-only "https://www.youtube.com/watch?v=VIDEO_ID"
```

Replace `VIDEO_ID` with the real video ID. The approval screen shows the exact `MP3-Ziel` and confirms that the run ends after saving. Review the source and paths before approving. When the file is ready, `MP3 gespeichert` prints its exact location in the download folder and the command exits with status 0. This run skips audio recognition, catalogue lookup and library filing. Spotify links still require choosing a YouTube source before approving the download.

## Download interruptions

Once you approve a direct YouTube audio download, SongDownloader can retry a broken media connection twice in that run, after waits of one and three seconds. The next request starts at the retained byte count when the server verifies that it is serving the same audio and exact remaining range. This also applies to direct YouTube audio selected through Spotify. Press Ctrl+C to cancel, including during the wait.

A response that cannot verify the continuation leaves the partial file in the approved working folder. A new invocation asks for fresh approval and uses a fresh working folder. See [download recovery](TROUBLESHOOTING.md#resume-an-interrupted-download).

## Follow one song from link to library

Suppose you want to review a single track before it enters your library. In this example `D:\Music` and `D:\Incoming` are folders you chose. Substitute writable paths and a public video you have permission to download. These flags leave your saved settings unchanged.

```powershell
sd --output "D:\Music" --downloads "D:\Incoming" --layout album "https://www.youtube.com/watch?v=VIDEO_ID"
```

1. **Before the first decision**, compare the ID, title, uploader, duration and requested format with the recording you expected. Check both the retained file under `D:\Incoming` and the temporary working directory. The latter may contain several intermediate files. If the location or version is wrong, press Enter. To try a different location, start a new invocation with corrected flags.
2. **After download approval**, wait for conversion and metadata lookup. Suppose the MP3 is now `D:\Incoming\youtube-VIDEO_ID.mp3`. This is `Quelle` in the final table. The catalogue might list the original album, a later compilation and a live edition. Compare title, artist, date, album artist and track number across columns. On a narrow screen, read all groups before choosing.
3. **Choose one complete proposal**. Suppose `i2` is selectable and lists the fictional artist North Pier, the album Coastline, track 3 and title Blue Hour. With no collision, its `Ziel` would be `D:\Music\North Pier\Coastline\03- Blue Hour.mp3`. Type `i2` only if both the fields and the printed target match your intention. The program cannot combine the year from one column with the album from another.
4. **Check the result**. Successful filing leaves the tagged file at the approved target and removes the download copy. If you press Enter at the final choice instead, the MP3 remains under `D:\Incoming` without the proposed changes. Status 1 is expected for this choice. A later URL invocation starts a new run. There is no CLI command to reopen the proposal for the retained file.

If you only want to keep an MP3 for later manual review, decline the final choice. Recognition and catalogue requests may already have taken place by then. If you need to avoid those requests, stop before approving the download.

### Read the German prompts

| On screen | Meaning for your decision |
| --- | --- |
| `Download prüfen` · `Arbeitsordner` | Review the media, full MP3 path and working folder. All temporary files are inside that folder. Approval here permits download and conversion |
| `Angefordert` · `Tatsächliches Audio` | Spotify request context and the actual YouTube audio can differ |
| `Songvorschläge` · `Beleg` | Compare proposals and the evidence for each. The source of the tags can differ from the source of the audio |
| `Hauptempfehlung` · `HAUPT` | The column selected by an affirmative answer. If absent, only a specific selectable key can approve filing |
| `nicht gefunden` · `unvollständig` | A value or source is incomplete. Check whether applying the proposal would clear a field you need |
| `Widerspruch` · `technischer Fehler` | Conflicting results or a failed service. Check the other columns independently |
| `zurückgestellt` · `nicht abgefragt` | Recognition was deferred or a lookup lacked a usable starting point |
| `nicht auswählbar` | The proposal lacks a usable identity or safe target. Read its reason, even if the title looks right |
| `Quelle` · `Ziel` | The current MP3 and the exact destination for one choice. A number in parentheses can indicate an existing file |
| `Auswahl` · `behalten` | A selectable key applies the proposal. Enter keeps the download where it is |

A useful title and an artist or album artist are required to file a song. Album, date and track number may still be missing. A structured source proposal can be selectable even when recognition failed. The [field and filename examples](cli-reference.md#predict-the-file-and-tags) show what that means for the library.

### When the application goes online

| Stage | What can happen |
| --- | --- |
| Help, version, configuration reads | The application reads local information. Initial source setup or uv synchronization can separately need internet |
| URL inspection | The provider is contacted before the download question to check the item and format. A Spotify request also uses a public title preview and YouTube search |
| Approved media work | The selected media is fetched and converted. Eligible MP3s are sampled for online recognition through ShazamIO. Up to three distinct starting positions are used, with up to twelve seconds per excerpt |
| Catalogue comparison | A catalogue song identifier, artist and title, or a source title may be used for an iTunes catalogue request. The application inspects up to 25 results from the US catalogue and may request a collection to fill in the album artist |
| Final choice | Tagging and filing use the selected proposal locally. Refusing this step leaves the previous requests and downloaded MP3 as they are |

The application has no offline URL mode. Debug logging is optional and separate from these service requests. Read [diagnostic privacy guidance](TROUBLESHOOTING.md#collect-local-diagnostics-only-when-useful) before sharing evidence.

## Experimental SoundCloud single tracks

Use `sd "https://soundcloud.com/ARTIST/TRACK"` with a real public single-track URL; the same quality/path flags and final source selection apply. YouTube needs Deno; SoundCloud-only processing needs yt-dlp and FFmpeg. The installer still provisions tools for both providers.

Only `soundcloud.com`, `www.soundcloud.com` and `m.soundcloud.com` direct two-component track paths are accepted. Known `si` and `utm_source`/`utm_medium`/`utm_campaign`/`utm_content`/`utm_term` tracking fields are discarded. Unknown queries, private tokens, credentials, fragments, short/share redirects, sets/profiles/stations, accounts/cookies and paid/DRM access are rejected. A stream is not an original/lossless source. Known preview formats are rejected; missing completeness information remains visible uncertainty.

The read-only probe creates no download folder/cache or raw metadata file. The approved format is passed in memory to yt-dlp; it cannot silently re-extract another item/format if its signed URL expires. A failure requires a new invocation, fresh preview and consent. Provider/item download names (`youtube-VIDEO_ID.mp3`, `soundcloud-ID.mp3`) receive collision suffixes. All intermediate audio, conversion and possible fragment files stay in the displayed per-run `.songdl-*` staging directory. After failure/cancellation, preserve that folder and the reported MP3 target; only named working files are cleaned after successful publication. Unknown leftovers are retained with a warning.

A displayed `sc` approves that SoundCloud metadata and library target, independently of download approval. Missing metadata remains missing. A catalogue or source-only choice does not provide acoustic verification. Local tests and a full public control track establish initial operation. Ten selected catalogue tracks were limited to previews or blocked by DRM in live checks. Access changes over time. Neither a public page nor track duration guarantees downloadable full audio. HTTP 429 still limits Shazam.

## Experimental Spotify title-to-YouTube workflow

Replace `TRACK_ID` with the 22-character ID of an actual public Spotify music track:

```powershell
sd "https://open.spotify.com/track/TRACK_ID"
```

No Spotify account, developer app, API key or new configuration is required. Internet, yt-dlp/FFmpeg and Deno are needed. A single official public oEmbed request supplies a **title hint only**; artist, album, release, duration and exact recording are not resolved. If the preview is unavailable or invalid, the run stops before searching/downloading. No Spotify audio, cookies, private API or page scraping is used.

1. Read the requested Spotify title/link and up to five YouTube candidates, with channel, duration, URL and uncertainty. A single search and at most five read-only detail probes run; duplicates, incompatible titles, added live/remix/cover/version markers and unavailable/preview/DRM formats are excluded. Identical titles by different artists can remain: listen/check independently rather than assuming a catalogue match. No percentage, duration match or exact-master guarantee is claimed.
2. Type a displayed `v1`–`v5` key even if only one result remains. `j`, `y`, a number or invalid key cannot select the first result; Enter/n/EOF cancels without media files. These keys are only for audio selection.
3. Review the separate `Download prüfen` screen, including actual **YouTube** ID/format, quality and exact retained/staging paths. Only j/ja/y/yes approves media writes. A failed/expired chosen source stops without switching to another result; restart to obtain a fresh proposal. Files use `youtube-ID.mp3`, not a Spotify filename.
4. After conversion, review recognition and the final tag/library preview independently. The Spotify title/link stays visible as request context. There is no `sp` metadata choice and no invented Spotify tags. A conflicting recognized title suppresses the main recommendation; a matching title still does not verify artist, version or master. Existing `s`/`i1`/`yt` selection and unchanged-download rejection apply.

Only direct HTTPS `open.spotify.com/track/<22-character ID>` URLs are accepted; optional `si` tracking is discarded. Localized paths, short links, albums, playlists, episodes, credentials, fragments and other query fields are rejected. Do not add access tokens or cookies to make a failing URL work. HTTP 429 or timeouts during Spotify title lookup or YouTube source selection stop the affected request; wait before another invocation. An approved direct YouTube media transfer uses the [download retry policy](#download-interruptions). Help/configuration reads remain offline.

Native Spotify-origin source choice, real YouTube download/conversion, actual iTunes proposal selection and exact tag/destination/audio-integrity checks succeeded on 14 December 2026. That check deliberately used recognition-unavailable after a preceding Shazam HTTP 429; no successful acoustic recognition was simulated. Native rejection and unavailable-source checks also passed. The fully live recognition-enabled case and broader live no-result acceptance remain open. This is not catalogue-identity resolution or proof that every public link works.

## Locate files and change settings

| Item | Installed mode | Checkout mode |
| --- | --- | --- |
| Configuration | `%APPDATA%\SongDownloader\songdl.local.json` | `songdl.local.json` beside `songdl.py` |
| Debug runs | `%LOCALAPPDATA%\SongDownloader\logs\<run-id>\` | `<project>\logs\<run-id>\` |
| Default output | Actual Windows Music known folder | Actual Windows Music known folder |
| Default downloads | `downloads` inside output | `downloads` inside output |

`<project>` and `<run-id>` are placeholders. Do not assume the Music folder is a fixed `C:\Users\...` path. Explicit legacy/custom download paths remain respected; nothing is migrated automatically.

### Choose the scope of a change

| Goal | How to do it | What stays in place |
| --- | --- | --- |
| Check current paths | `sd config show` and `sd config get output` | No media folders are created. Use [JSON output](cli-examples.md#read-settings-in-powershell) for scripts |
| Use a different folder once | Add `--output "D:/Music"` to the URL command | The saved output stays unchanged. Check whether downloads inherit the new folder |
| Change the default | `sd config set output "D:/Music"` | Existing music stays where it is |
| Return to Windows Music | `sd config reset output` | Explicit downloads remain independent. [Reset that override separately](cli-examples.md#keep-incoming-audio-separate) if needed |
| Keep a second library | Select a [separate file](cli-examples.md#try-a-separate-profile) with `--config FILE` first | Regular settings and the diagnostic root stay in place |

Check the stored and effective changes, destination, parent and any backup before confirming. Enter, EOF, refusal and redirected input cannot approve a write. No-op changes do not create files. An explicitly selected missing file blocks reads and downloads. Set or import can create it after approval. See [write and recovery details](cli-reference.md#save-or-reset-one-override).

### Edit JSON by hand

Keep a safe copy of the existing file and change only the intended keys. This example works in either mode.

```json
{
  "output": "Music",
  "downloads": "",
  "audio_quality": "0",
  "layout": "album",
  "tools": {}
}
```

Here `Music` means a directory **beside the configuration file**. For the Windows Music folder, omit `output` or use an empty string. Empty or missing `downloads` uses `<output>/downloads`. In JSON, double Windows backslashes as in `"D:\\Music"` or use `"D:/Music"`. Save as UTF-8, then run `sd config show` for the edited file, including `--config FILE` first if necessary.

Under `tools`, the public keys are `yt-dlp`, `ffmpeg` and `deno`. Empty or missing values use managed tools in installed mode and PATH in a checkout. Bare names use PATH. A program path in JSON resolves against the configuration directory. A path supplied on the command line resolves from the current working directory. See [worked path examples](cli-reference.md#resolve-a-path-step-by-step).

### Bring settings from a checkout

Source setup can print an optional `sd config import SOURCE_FILE` command when it finds a checkout configuration. Setup itself leaves the two files separate.

1. Run the installed `sd config show` and confirm the displayed target. Check the original file separately with `sd --config "D:/Checkout/songdl.local.json" config show`.
2. Run `sd config import "D:/Checkout/songdl.local.json"` with the real source path. Review the public changes, source-relative paths, backup and target. Pay particular attention to programs and media folders inside a checkout you might move later.
3. Decline if any path is wrong. To experiment first, use a [trial import](cli-examples.md#preview-an-import-without-changing-your-defaults). After an approved import, repeat `sd config show` and check the result.

The source file remains unchanged. The import skips unknown and private source fields and preserves unknown target fields. Legacy tool entries do not require a separate migration. The [reference](cli-reference.md#import-public-settings-from-another-file) explains conflicts and backup handling.

### Review the library layout

After approval, filing follows `Album artist or artist/Album/03- Title.mp3`. Known singles and missing albums use `single`; a missing track number omits the prefix. The fallback folder does not invent an album tag. Existing legacy download and `inWork` contents stay untouched; there is no current `w`/`inWork` filing option or library-wide duplicate detection.

That is the default `album` layout. `artist` omits the album directory, and `flat` omits both artist/album directories. Custom templates must contain `{title}` and use the documented placeholders; unavailable optional fields must not leave an empty path component. Choosing a preset suppresses a stored template (and vice versa), with coupled persistent changes shown in the config preview. Existing music is never reorganized; always review the resulting exact target.

When a configuration change affects the layout or template, look for `Beispiel für die neue Ablage` in the preview. It uses fictional song metadata and the resulting output folder. For a real song, review the exact destination in the metadata proposal before selecting it.

For a full offline reference, use `sd --manual`, `sd help config`, `sd help audio`, `sd help paths`, `sd help sources` or `sd help diagnostics`; `sd --examples` shows short recipes. Help/version/examples work even with broken local configuration and create no application logs. The terminal help is German; the [written reference](cli-reference.md) is English.

## Update or uninstall

Use these commands from an interactive terminal with the registered `sd` command:

```powershell
sd -v
sd --update
sd --uninstall
```

- `sd --update` compares the installed version with the newest stable release in [SongDownloaderPublic](https://github.com/valentindibbern/SongDownloaderPublic/releases). It previews the matching package and temporary location before download. The verified setup then previews activation and asks for its own confirmation. Settings, music and recovery copies survive an update. A missing release or package leaves the installation in place. Use `sd --update PACKAGE` with a verified, correctly named release asset and its trusted SHA-256 when downloading separately.
- `sd --uninstall` opens a review of owned files and PATH changes. Approval removes the default settings and their recognized backups, logs, installed and retired copies, and inventoried private tools, runtimes and caches. Audio, external settings, shared tools, unidentified files and shell history are retained. Review retained paths reported at the end. Older installations may have private data without an ownership inventory.
- Both actions first ask permission to stage a helper. Once it starts, the original `sd` command returns status `3` for handoff. Continue in the separate maintenance console for the final outcome. Windows releases the installed executable only after the original command exits. Press Enter at a confirmation prompt to decline. When finished, close the maintenance console and restart the terminal host if PATH changed.
- Use a checked `.\NAME-Setup.exe --uninstall-all` from outside the installation for full-removal recovery if `sd` is already gone. The older manual setup actions below also remain available.

### Maintain an installation manually

Close the application and managed tools first. The setup routes share a command location. Switching requires separately reviewing and uninstalling the current route first. Keep its verified installer and your settings. Neither route automatically migrates a source installation.

### Switch between source setup and offline setup

1. In the current installation, run `sd config show` and record the settings file and effective media folders privately. Keep a separate safe copy of the settings file if it exists. Check for `tools.*` pointing into the old installation. Keep the matching installer or source scripts for recovery.
2. Prepare the replacement first. For offline setup, verify its checksums and run `--verify`. For source setup, ensure you have the complete archive, internet access and enough free space. Close any running copies and tools.
3. Use the **current** installation's removal procedure below. Restart the host and check `Get-Command sd -All`. If another command still resolves, identify it before installing. With no command registered, a command-not-found message is expected.
4. Install by the new route, restart the host and repeat the [active copy check](#check-the-active-copy-before-downloading). Both installed routes use the same user configuration. Do not import the file into itself. If an old executable override is obsolete, review a targeted reset such as `sd config reset tools.ffmpeg`.
5. Verify settings, command resolution and startup before reviewing old files for cleanup. If the replacement fails, keep the previous installer and reported directories. Resolve any active or partial installation before attempting to reinstall.

For an extracted folder alone, switching folders does not require changing user PATH. To test a different configuration while keeping your installed settings, use a [separate settings file](cli-examples.md#try-a-separate-profile).

### Standalone maintenance

- **Update** by running the new checked setup. It verifies a staged copy before switching. A matching installation is checked in place. A lower version, a conflicting command or changed program files block replacement. A failed switch attempts to restore the previous directory. Keep the old installer until you verify startup.
- **Uninstall** with `.\NAME-Setup.exe --uninstall`. Review the complete file list and user PATH action. This removes only the active standalone files and the entry added by setup. Modified files stop removal. Extra files, settings, logs, music and retired versions remain. Repeating uninstall with no active standalone installation is harmless.
- **Clean up separately** with `.\NAME-Setup.exe --cleanup`, even after uninstall. Review every path and byte count before approving. Candidates are retired standalone files, inactive source installations with the new hash inventory and matching downloads in the private cache listed by this setup's manifest. Treat old versions as recovery copies until the new version works. Changed files, incomplete staging folders, older slots lacking checksums, unknown downloads, shared uv caches and Python installations are retained. Unknown files and empty directories may remain. Cleanup never runs during application startup.
- For an extracted folder without setup, close it and keep any personal files before removing your own extracted program copy. Settings and logs are outside the folder.

### Source maintenance

To update an installed copy from source, obtain a newer authorized archive and repeat source setup. Current scripts show both versions and reject downgrades. Close other setup, cleanup and uninstall operations in the session before proceeding. Review the same destination; keep the previous installation/source until the new one is verified. Settings and old version directories are preserved. No application version is changed merely by rerunning setup.

To uninstall, close running application/managed tools. From an archive or the source installation’s `app` directory, run:

```powershell
powershell -NoProfile -File .\scripts\uninstall-sd.ps1
```

Approve only the displayed removal. New source slots have checksum inventories. Changed files stop their removal. Older slots use their existing file lists. Uninstall removes inventoried application/tool files, its launcher and its added user PATH entry. Settings, music/downloads, logs, managed Python/cache, unknown/incomplete files and empty version directories remain. Repeating uninstall is safe; it is not a command to delete those retained folders. Restart the terminal/host after removing PATH integration.

## Interpret recognition limits

Read the evidence together with the recording length. The fraction beside a Shazam result counts supporting excerpts among the responses. It is not a probability.

| Observation | How to interpret it |
| --- | --- |
| One match on a recording under 24 seconds | Short recordings may yield only one distinct sample. One uncontested match can be used if recognition completed normally |
| One match on a longer recording | The excerpt may be identifiable while the full recording remains uncertain. At least two consistent matches are needed for a stable acoustic identity |
| Two matching excerpts and a different third identity | The disagreement blocks a main recommendation. A majority does not resolve a medley or a changed recording |
| A Shazam title but several plausible releases | Check album artist, track number and date. A confirmed song identity alone cannot determine which release you meant |
| A catalogue or structured source proposal after a recognition failure | Review it independently. Selecting it can file the song even when the acoustic service did not confirm the match |

Three agreeing excerpts still cannot prove the exact version, master or entire recording. Conflicting identities remain alternatives without a main recommendation. Album data can be missing or ambiguous; a catalogue-only choice is not audio verification. Source outages stay visible while other usable proposals can remain selectable. Raw display titles/uploaders are not automatically trusted song tags; structured artist fields are used without guessing an artist from the uploader.

Audio under three seconds or over ten minutes is deferred. HTTP 429 and timeouts can prevent recognition; do not loop requests to force an answer. Reject uncertain proposals. Original problem-recording acceptance remains open even though controlled tests and ordinary-song filings have succeeded. The movable Codex panel has a reported display/clipboard duplication issue; its investigation plan was removed at the user's request on 14 December 2026, without establishing a fix. The obsolete Picard backend/plugin has been removed; Picard/fpcalc are not application requirements. Existing personal Picard installations/profiles and unmanaged tags are not modified.

Bounded retests of the original files found conflicting identities and HTTP 429. Recognition acceptance for those recordings remains open. See [troubleshooting](TROUBLESHOOTING.md) for steps to handle a missing or uncertain match.
