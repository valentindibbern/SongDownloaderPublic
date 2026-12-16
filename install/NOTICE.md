# Managed Windows tools

The installer downloads these upstream artifacts into the user's private installation. No third-party binaries are committed. Standalone development builds include the media executables and a private Python runtime. They exclude uv.

| Tool | Selected source and licensing information |
| --- | --- |
| uv 0.13.9 | [Astral release](https://github.com/astral-sh/uv/releases/tag/0.13.9), MIT/Apache-2.0 |
| yt-dlp 2026.11.23 | [Official release](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.11.23); the bundled Windows executable includes EJS and third-party components. See [upstream licensing](https://github.com/yt-dlp/yt-dlp#license). |
| Deno 2.9.8 | [Official release](https://github.com/denoland/deno/releases/tag/v2.9.8), MIT and third-party notices |
| FFmpeg 9.1 essentials | [Gyan release](https://github.com/GyanD/codexffmpeg/releases/tag/9.1), a GPL build with libmp3lame; see [build details and source](https://www.gyan.dev/ffmpeg/builds/) and [FFmpeg licensing](https://ffmpeg.org/legal.html). |

`manifest.json` pins release URLs and SHA-256 values from the upstream GitHub release assets. Install/update rechecks cached archives before use. Python and Python-package artifacts are selected and verified by uv against the Python pin and existing lockfile. Tool provisioning is local to the installation; existing PATH/system executables are not upgraded. The standalone build takes media binaries from the same checked downloads.

## Standalone development artifacts

- The unmodified [PyInstaller bootloader](https://pyinstaller.org/en/stable/license.html) has a bundling exception. Each dependency retains its own terms. The build includes CPython's license under `notices`, package metadata and shipped license files under `_internal`, including ShazamIO, shazamio-core third-party notices and [Mutagen 1.47.0](https://github.com/quodlibet/mutagen/tree/release-1.47.0) (GPL-2.0-or-later).
- The [yt-dlp Windows executable](https://github.com/yt-dlp/yt-dlp/tree/2026.11.23#license) includes third-party code under GPLv3+ terms. Its project license alone does not describe the combined executable. See the bundled third-party license list. [Deno 2.9.8](https://github.com/denoland/deno/tree/v2.9.8) includes MIT and third-party components. The build pins the upstream notice downloads separately in packaging/notices.json.
- The selected Gyan archive identifies GPLv3, the [FFmpeg source revision](https://github.com/FFmpeg/FFmpeg/commit/74e4393595) and its build configuration. Its LICENSE and README are included under notices. FFmpeg and FFprobe run as separate unmodified executables.

These are unsigned internal test artifacts. Before external distribution, review the exact dependency set, bundled runtime and native redistributables, include all required notices and arrange complete corresponding source and build materials for applicable components, including linked libraries and the application where required. Upstream links and checksums alone do not establish that requirement. No public redistribution, signing or project license change is part of this build.
