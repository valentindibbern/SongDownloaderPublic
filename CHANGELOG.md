# Changelog

## Unreleased

## 1.1.0

- Keep Windows source archive validation and private installation inventory compatible with Python 3.11 and 3.12. Isolate Git configuration in the snapshot tests so they also pass when run as part of the full suite.

- Shorten CLI usage with the URL first and group short and long aliases. Show options in four columns with green short flags, turquoise long flags and yellow values on supported terminals. Wrap help to the terminal width.

- Add installed Windows commands for updates from verified public releases and full uninstall of SongDownloader-owned data. Maintenance completes in a separate console. Add `-v` as an offline alias for `--version`.

- Resume interrupted direct YouTube audio transfers in the approved working directory with up to two retries. Preserve partial files when the server cannot verify the remaining byte range.

- Streamline source and offline setup, download approval, progress and filing previews. Use optional terminal color for phase, success, warning and error labels.
- Add `--verbose` for selected format, temporary files and sanitized download/conversion detail in the terminal. Direct YouTube retry notices and retained paths appear in both output modes. Local logging remains under `--debug`.

- Add `--download-only` to save an approved MP3 in the download folder and finish before recognition, catalogue lookup or tagging.
- Put folder, quality and layout settings first in the CLI report, identify inherited download folders, and show a sample library path when previewing layout changes. Add quick settings examples to the README.

- Shorten the no-argument usage hint and download approval. Report the tool failure and recovery paths without embedding internal progress records.

- Synchronize native Windows setup tests with each confirmation prompt, verify rejection on a command conflict, and report console output if setup fails.

- Keep Windows builds and source setup independent of the private planning directory so selected source snapshots can be used on their own.

## 1.0.0

This version focuses on installing, using and maintaining SongDownloader on Windows x64. The Windows source installer provisions the private runtime and media tools and registers the `sd` command. The build pipeline can also produce an unsigned standalone package for testing. Read the release notes for the exact verification results and available downloads.

- Integrated local Python readability edits while retaining configuration import, Windows setup safeguards and the removal of Picard integration.

- Expanded the English workflow guides with a first-song walkthrough, settings and path examples, file recovery, development checks and Windows artifact verification. Reorganized the README around common tasks. Application behaviour and release assets are unchanged.

- Added an unsigned Windows x64 standalone ZIP, single-file offline setup, local and GitHub Actions build pipeline, SHA-256 checks and a reproduction guide. The source setup remains available. No standalone release has been published.
- Added version checks, staged standalone activation with rollback, targeted uninstall and separate consent for cleaning inactive inventoried files and verified cached downloads. Protected both setup routes against concurrent maintenance in the same Windows session. Existing settings, music and unknown files are preserved.

- Removed planned macOS, Linux and Windows ARM64 support from the setup and standalone build plans. The remaining installation and build acceptance targets Windows 10/11 x64.

## 0.6.0 — 14 December 2026

Release based on merged PR #16 and the preceding `main` changes since 0.5.0. Application/project/README version and uv-generated metadata are coordinated at 0.6.0 without dependency upgrades. This publishes a source snapshot with the current Windows setup scripts, not a standalone bundle or single-file installer. Original-recording recognition, recognition-enabled Spotify live acceptance and fresh-system/other-platform acceptance remain open.

The implementation/check records below preserve their historical scope and test counts; earlier planning/retention statements are superseded by their documented later decisions. Release verification is recorded with the exact tag target in the GitHub release notes.

- Added explicit `config import SOURCE_FILE` with public-value merging, source-directory path rebasing, privacy-preserving omission of unknown source fields, retained unknown destination fields, layout/template coupling, exact preview/backup and separate native-console consent. Recheck source/target snapshots and links before atomic publication; no automatic settings/media/tool migration. Setup detects an existing checkout file and prints an optional quoted import command without reading/copying its contents.
- Repeated original-recording acceptance read-only: long audio deferred, first problem recording conflicted, second returned Shazam HTTP 429, comparison skipped and all attempted originals remained byte-identical. Stopped further Shazam requests; recognition implementation exists but original-recording acceptance remains blocked/open.
- Verified a native Spotify-origin source choice, actual YouTube conversion and live iTunes proposal filing with matching displayed tags/path and byte-identical encoded audio after tagging; full decode passes. Recognition was explicitly unavailable after the observed rate limit, so no fully live acoustic acceptance is claimed. Separate native rejection and unavailable Spotify/YouTube checks passed; recognition-enabled/live no-result gates remain open. Updated usage/help, the completed import record and dated evidence reports without lowering acceptance criteria.

- Verification for import/acceptance increment: all 198 unittest tests pass, including 11 new import cases and actual copied-runtime native-console approval/rejection. Lock consistency, Python 3.11 grammar for 44 files, 167 repository/45 copied-document links, copied-runtime/native-launcher help/configuration smoke and diff checks pass. No dependency/version change, original-recording success or GitHub CI pass is claimed.

- Removed the obsolete Picard backend, Qt profile/protocol bridge, plugin/manifest, fingerprint-helper discovery and Picard-only tests after explicit user authorization lifted the previous retention condition on 14 December 2026. Removed the special tool-discovery fallback, unused assignment exception and plugin copy patterns; no replacement backend or service was introduced.
- Preserve current download/final-consent boundaries, filing layouts, Mutagen working copies, no-overwrite/source retention and unrelated ID3 comments, artwork and MusicBrainz identifiers. Unknown legacy tool/settings data remains generically preserved and private in known-setting reports; personal Picard installations/profiles, existing installed slots and user media/settings are not migrated or deleted. Updated workflow guides and the recognition decision independently of unresolved original-recording acceptance.

- Verification for Picard cleanup: all 187 unittest tests pass (three obsolete Picard-only tests removed, one current-tool lookup test added). Lock consistency, Python 3.11 grammar for 42 files, 150 repository/42 copied-document links and actual copied-runtime/native-launcher help/configuration smoke checks pass. No new online recognition, fresh-system/platform acceptance or GitHub CI result is claimed.

- Removed the terminal-output plan and its active backlog entry at the user's request. Updated references and current guides without claiming the embedded-panel display issue fixed; existing tests and diagnostic fixtures remain. Audited code/documentation for remaining work and recorded implementation, verification and scope boundaries separately. No application code, dependency, version or user-file change.

- Integrated both manual readability commits for CLI execution and diagnostics, preserving the merged Spotify workflow and unchanged application logic.

- Implemented the user-approved reduced Spotify-link-to-YouTube workflow without a Spotify account, developer app, API key or new dependency. One bounded official public oEmbed request supplies a title-only hint; one YouTube search and at most five detail probes produce explicitly uncertain, version-screened candidates. No Spotify audio, page scraping or Spotify-tag proposal is provided.
- Require an explicit displayed v-key, then separate source/format/quality/exact download-path consent and final metadata/library consent. Freeze the chosen YouTube transport without automatic fallback; keep Spotify request context visible, suppress a main recommendation for a conflicting recognized title, and retain the unchanged MP3 on final rejection.
- Revised the Spotify plan, offline help/examples and workflow guides for the reduced scope. Anonymous live title lookup and read-only YouTube search/detail checks succeeded for one public track; complete live download/recognition/filing and broader ambiguous/unavailable acceptance remain open. The plan remains outstanding for those checks; the original credentialed catalogue/tag proposal is explicitly superseded.
- Verification: all 189 unittest tests pass, including 12 Spotify cases and actual loopback conversion/tagging/retained-byte checks. Lock consistency, Python 3.11 grammar for 45 files, 131 repository/42 copied-document links and copied-runtime/native-launcher help/configuration smoke checks pass. These results do not establish universal online, platform, exact-master or GitHub CI success. No version/release or tool upgrade was made.

- Planned targeted removal of obsolete Picard runtime/plugin code, discovery, installer copying and dependent tests, with focused shared-code simplification. Preserve useful filing behaviour, generic unknown-setting handling and historical evidence. Planning only: the existing recognition/retention condition remains unresolved; no application behaviour or acceptance status changed.

- Implemented experimental direct public SoundCloud single-track input with strict source dispatch, restricted/preview/DRM rejection, bounded read-only probes and provider-labelled metadata (`sc`). SoundCloud-only runs discover yt-dlp/FFmpeg without requiring Deno; YouTube normalization and recognition/catalogue limits remain.
- Added shared pre-download consent for YouTube and SoundCloud: display source/format/completeness uncertainty, quality and exact retained/staging paths before media writes. Freeze the selected transport in memory, omit automatic URL re-extraction, retain partial/source files on failure, and publish provider/item MP3 names without replacing existing files. Final tag/library approval remains separate. Existing downloads/settings are not migrated; no new dependencies, tool upgrades or version changes.
- Live acceptance checked ten familiar 1980–2020 reference URLs: five preview-only and five DRM-restricted, all rejected without media download. An additional full public HLS control converted successfully; final rejection preserved its hash. A second explicit `sc` filing wrote once to its displayed destination while preserving the first file. That run hit Shazam HTTP 429; further live recognition stopped. Recorded the bounded evidence and archived the implemented plan with its stated online/platform limits.
- Verification: all 177 unittest tests pass, including 18 new source/consent/transport cases and actual loopback MP3/HLS operations. Lock consistency, Python 3.11 grammar for 43 files, 123 repository/39 copied-document links and copied-runtime/launcher help/configuration smoke checks pass. No new live YouTube, universal catalogue/platform or GitHub CI success is inferred.

- Reviewed the application and launcher/setup code for maintainability. Separated offline argument parsing from CLI execution, split tool resolution from other settings, and separated configuration value preparation from proposal/publication. Replaced positional configuration snapshots with immutable named fields while preserving original bytes, identity and permissions checks.
- Split Windows setup into tool provisioning, runtime verification and launcher preparation before activation. Added a controlled staging/activation regression for failed synchronization, failed launcher preparation and successful setup with unchanged existing settings. No dependencies, settings schema, application prompts, consent rules, media policy or version changed. Retained Picard compatibility and the deferred Codex-panel investigation.
- Verification: all 158 unittest tests pass; comparison with the pre-refactor base agrees for 43 CLI cases and 72 settings combinations. Lock consistency, Python 3.11 grammar, 117 repository/38 copied-document links and actual checkout/copied-installation help/configuration smoke checks pass. These are local controlled checks, not online-recognition, fresh-system acceptance or GitHub CI results.

- Added a separately executable, bounded read-only recognition development probe for up to four existing MP3s. It records sanitized public identity/release evidence to stdout, verifies retained bytes, avoids release queries for unstable identities and stops the batch on technical failure/interruption/source change. Normal application decisions/requests remain unchanged; the probe is not shipped in the installed app and routine tests mock services.
- Rechecked original-recording acceptance with production recognition: the long orchestra file was deferred without a request, Low Gravity Judo again produced conflicting IDs, and the second problem recording returned HTTP 429. The probe stopped before the comparison; all three attempted source files remained byte-identical. Recorded the completed attempt separately while keeping the recognition plan and Picard-removal gate open. No new dependency/service, retry, media change, version or release.
- Verification: all 157 local unittest tests pass, including eight new bounded-probe regressions; lock, Python syntax, documentation links/anchors and diff checks pass. No online-recognition or other-platform success is inferred from these checks.
- Implemented per-run CLI overrides for MP3 quality, output/download paths, tools and filing; retained the existing URL invocation and defaults. Configuration paths are explicit, JSON paths use their file directory, CLI paths use caller cwd, and installed tool discovery remains a fallback. No dependencies or application version changed.
- Added non-writing `config show/get` (including stable public JSON/origins), and consent-gated `config set/reset`. Writes preview stored/effective changes, the exact file, parent creation and unique recovery paths; preserve unrelated settings and original bytes, publish a flushed working copy atomically, and abort on detected concurrent edits. Enter/EOF/rejection/redirected input never approves writes; malformed or linked write targets are not repaired/replaced silently.
- Added `album`/`artist`/`flat` presets and constrained relative path templates, preserving default naming, explicit candidate approval and no-overwrite publication. Extended collision-length/late-link checks; settings do not reorganize existing media. MP3 VBR 0–9 and a bounded bitrate set are passed to yt-dlp without claiming source-quality improvement or universal CBR.
- Added German offline manual/topics/examples and English CLI reference/recipes, shipped by the existing installer allowlist. Updated workflow guides and archived the completed CLI/configuration/help plan; SoundCloud/Spotify, standalone builds and existing platform/recognition/panel acceptance remain separate work.
- Verification: 149 local unittest tests pass, including 31 added tests and expanded launcher arguments. Controlled file/consent/recovery checks and real loopback-only yt-dlp/FFmpeg conversions/decode pass; native terminal approvals and rejection preserve the expected config/backup state without media work. No new online-service acceptance or GitHub CI result is implied.

- Implemented concise workflow guides for installation/use, development and troubleshooting, with mode-specific commands/paths, expected outcomes, safe recovery and a privacy-aware problem-report checklist. Shortened README to task entry points; README and AGENTS now require ongoing guide expansion alongside process changes. Current behaviour remains separate from planned CLI/build/source features; historical evidence and acceptance limits are preserved.
- Include the three workflow guides and their basic reference documents in the installer's explicit copy allowlist, with a regression checking the copied content and continued exclusion of settings/secrets/runtime files. No CLI, dependency, version or release changes. The initial documentation plan is archived as complete; future build/platform/recognition acceptance stays outstanding.
- Documentation verification: 49 relevant unittest tests pass; 98 repository and 25 installed-document links/anchors resolve. Actual checkout/native launcher help/version, debug-help without logs, malformed-config help and non-writing configuration examples pass in isolated contexts without media/service requests. These checks do not establish new online or fresh-system acceptance.

- Planned a modest documentation expansion organized around installation/use, development, diagnosis and build workflows. Defined concise guide ownership, practical examples, safe troubleshooting and acceptance, with internal architecture deliberately outside the main focus. Planning only; no guides, commands, application behaviour or build tooling were implemented.

- Organized plan records by completion status: moved the completed source-options research report to `plans/done/`, repaired its cross-references and added a concise `plans/README.md` overview. Integration plans and unresolved recognition, terminal and platform acceptance remain outstanding; no application behaviour or acceptance status changed.

- Planned standalone folder packaging, a single Windows setup executable, shared local/GitHub Actions build and verification steps, and a contributor guide for repeating the process. Coordinated the existing installer and future frozen path/configuration handling; documented tooling decisions, target acceptance and release boundaries. Planning only: no build tools, dependencies, workflow, binaries or releases were added.

- Integrated current `main` into the Windows-installer PR, resolving overlapping instructions/changelog edits and the Git-workflow plan rename. Preserved the newer size-based delivery policy, all planning documents and installer acceptance evidence; application code and dependencies are unchanged by this integration.

- Added the first Windows x64 user installer with checksum-pinned uv/yt-dlp/Deno/Gyan FFmpeg provisioning, private managed Python and locked packages, final-path environments, real import/MP3 encoder checks, rollback of failed activation and a native extensionless `sd` launcher. Installed settings/log paths are separate from replaceable application files; development startup remains unchanged. Explicit settings override managed tools. No dependencies, application version or release objects changed.
- Added consent-gated, inventory-based Windows uninstall that preserves settings, music, unknown files and Python/cache. Setup/uninstall reject piped approval, inspect ownership/path conflicts and retain sources/prior versions on failure. Checkout settings still require manual review/import; fresh-system/OS-version/PATH-restart acceptance and other platforms remain open.
- Audited all four outstanding plans. Archived the Git-workflow plan after verifying existing PR merges and the published annotated 0.5.0 tag/release. Terminal implementation is already complete; the original Codex panel acceptance remains open. Reused both original recognition MP3s read-only: Low Gravity Judo returned conflicting identities, the second recording returned HTTP 429, and the probe stopped. Original hashes and Picard compatibility are preserved.
- Verification on Windows: all 118 unittest tests pass, including 14 new installer/launcher checks. Isolated real installation/update and source-independent startup, a native PowerShell bootstrap with minimal PATH, and production uninstall preserving unknown/settings files pass. The source-file allowlist excludes settings, secrets and runtime artifacts even inside code directories. Registry operations were isolated rather than changing the developer's user PATH. These checks are not GitHub CI, fresh-device or general online-recognition acceptance.
- Documented general, workstation-independent planning and omission of unnecessary computer/tool inventory details. Changed delivery rules to require draft PRs for large changes, with checked direct delivery for documentation and small changes. Selected SoundCloud direct downloads and Spotify-link-to-YouTube matching as planning directions and added separate integration plans; no application behaviour, dependencies, or media were changed.

- Planned per-run CLI overrides, persistent configuration read/write commands, selectable MP3 quality, safe filing presets/templates, and layered offline help/manual/examples. Added a detailed source-options report covering public SoundCloud/Bandcamp/Audius tracks and alternative Spotify-metadata/YouTube-audio architectures. The user confirmed MP3 and persistent settings; platform choices remain open. Documentation only: no application changes, new dependencies, or online download tests.

## 0.5.0 — 9 December 2026

- Refactored shared immutable metadata/source models into `models.py`, preserving imports through `metadata.py`. Separated iTunes record conversion, candidate evidence and bounded album-artist supplementation from request orchestration; extracted CLI preview diagnostics and shared ANSI cleanup. Selection, consent, safe working-copy publication, prompts and retained Picard compatibility remain unchanged.
- Corrected the stale iTunes User-Agent to use the application version. No dependencies were added or upgraded.
- Coordinated application/project/README version 0.5.0 and uv-generated metadata. This release includes the source-selection, filing and terminal changes recorded below since 0.4.0; recognition correctness and the original movable Codex side-panel resize case remain open.
- Verification on Windows: all 104 unittest tests pass through uv, including native-console and launcher regressions; lock validation, both CLI version entry points, Python 3.11 grammar for 27 Python files and 33 local documentation links pass. New regressions cover ambiguous/unrelated collection responses, invalid optional tags and the versioned User-Agent. No new online-recognition acceptance was performed.

### Development history since 0.4.0

- Completed broad application verification on the merged terminal-output tree: all 102 unittest tests and the lock check pass; ten new official Pop/Rock video downloads produced seven confirmed filings, two rejections and one cancellation. All ten VBR MP3s decode fully; five debug runs match selected preview paths/tags. Real launcher/startup, unavailable-video failure, ambiguous input, hash-preserving rejection/cancellation, Browser and Mp3tag UI checks are recorded in `plans/done/REPORT_APPLICATION_TEST_2026-12-08.md`. Seven live recognitions had three agreeing samples, two conflicted, and one received HTTP 429; general online correctness, exact-master identification and the original movable side-panel renderer remain unverified. No application behaviour or dependencies changed.

- Completed the remaining terminal-output implementation on top of the filing/source-selection change: one stdout stream for progress and choices, actual output-stream width, resize-bounded padding, a single completion record, and explicit lossless wrapping of context/source/destination lines. Preserve readable warning continuations and actionable causes even when later tool chatter fills the bounded tail; download errors/cancellation identify the retained folder. Normal warning output strips terminal control sequences; debug diagnostics and consent/file safety remain intact.
- Added offline native Windows-console regression for CMD and Windows PowerShell using direct project Python, uv, and a copied launcher with a fixture entry point. Resize during progress and after preview, separate/combined application-stream captures and console-cell snapshots verify one choice emission, stable launcher output, safe rejection and exactly one approved tag/save. The user clarified the original issue was in the movable Codex side window; that renderer/clipboard case remains unverified, with an optional synthetic panel fixture provided. No new services, dependencies, retries, version or release.
- Terminal verification: all 102 unittest tests pass; `uv lock --check`, Python 3.11 grammar checks and all 32 local documentation links pass. An additional real PTY fixture retained its byte-identical source after rejection, with one preview and no save; its application stream contained no escape characters, while the PTY transport supplied cursor sequences. This does not establish the original app-panel renderer fixed.
- Replaced unchanged inWork filing with exactly two outcomes: explicitly select a usable metadata proposal for tagged filing at its previewed path, or retain the unchanged download. Incomplete title/artist identity is rejected by the path/save library; `w` and an unbacked `y` never approve a fallback move.
- Preserve distinct Shazam identities with sample evidence and uncertainty warnings, including matches received before a later failure. Independent iTunes releases and structured YouTube metadata have stable source keys and immutable previews; conflicts have no main recommendation. iTunes uses one song lookup/search capped at 25 records and at most one uniquely suitable collection lookup; raw video title/channel are not promoted to song tags.
- Default future downloads to lowercase `<output>/downloads`, respecting explicit legacy/custom paths and project-relative configuration. Existing downloads, inWork contents and local settings are neither migrated nor deleted.
- Added static source-comparison tables and quiet normal tool/phase output with bounded actionable failure details. Missing fields, managed-tag removals, source errors, exact paths and partial saves remain visible. Diagnostics record actual candidate/decision; historical logs/releases and retained Picard code remain intact. Controlled source/synthetic MP3 and configuration tests cover selection, consent, cancellation, collisions and save failures; online recognition and console-host resize/copy acceptance remain open.
- Verification: all 93 unittest tests pass through uv, `uv lock --check` passes, and all 32 local documentation links resolve. No new online-recognition acceptance or personal-file migration was performed.
- Activated the branch/PR workflow in AGENTS.md: task isolation from current `origin/main`, selective commits and branch pushes, draft PR delivery, separate merge approval, and explicit immutable version/tag/release tasks. This activation is the first documentation task on `codex/docs-activate-git-workflow`; merge and release execution remain separately gated. Updated contributor guidance and recorded scenario checks; no application version, repository settings, or release history changes.
- Sorted plans into `plans/done/` (five completed/historical records) and `plans/outstanding/` (six pending/partially completed plans), updating relative links and project instructions. Recognition acceptance and final Picard removal remain outstanding; moving documents does not change feature or workflow status.
- Planned removal of the inWork outcome: explicitly selected metadata is tagged/filed at its previewed destination; rejection or missing usable metadata retains the unchanged download. Set the future default to `<output>/downloads`, preserve explicit configuration and existing media, and align source-selection/terminal plans with the reported conflicting-recognition case. The user confirmed terminal resizing caused the earlier repeated lines. Planning only; no runtime, configuration, or filesystem changes.
- Planned minimal non-debug terminal output and a field-row selection table, preserving warnings, tag effects, exact paths, errors, and existing consent rules. Recorded the user's Endless Sunset live proposal/rejection and investigated duplicated transcript lines: isolated preview emits each field once; the initially unconfirmed display issue was later traced by the user to resizing. Planning/documentation only, with no application changes or new online tests.
- Consolidated essential usage and recognition guidance in README; removed the two standalone documents and README's closing link/plan index. Moved plans to root-level `plans/`, translated German filenames, and updated internal references and project instructions.
- Reorganized `AGENTS.md` around scope, collaboration, implementation, data safety, verification, and delivery. Restored context where terse rules were ambiguous, especially application consent versus authorized repository work; existing approvals and workflow status remain unchanged.
- Removed the obsolete instruction redirect and its references. Reorganized `AGENTS.md` into concise, version-independent bullet lists; detailed product behaviour remains in the usage guide and plans. Git/GitHub content now uses English, including commit messages. The proposed branch workflow remains inactive.
- Previously shortened README and moved detailed instructions to a standalone guide, subsequently consolidated back into README. Translated the existing v0.1.0/v0.2.0 GitHub release notes into English and published English releases for the existing v0.3.1/v0.4.0 tags; v0.4.0 is latest. Existing tag targets and release assets remain unchanged.
- Planned task branches and draft PRs with separate user merge approval, plus explicit version/tag/release tasks. Recorded existing tags versus published GitHub releases; no workflow activation, merge, new tag, or release publication in this planning task.
- Multiple source proposals remain planned: `y` for an explained main recommendation, unambiguous keys for alternatives, and visible missing metadata/source failures. Planning and documentation only; the current single-proposal interaction is unchanged.

## 0.4.0 — 8 December 2026

- Implemented the uv migration: non-package `pyproject.toml`, generated `uv.lock`, Python 3.14.10 development pin, and explicit existing aiohttp-retry dependency. Removed `requirements.txt` and active pip setup instructions.
- Windows launcher now uses `uv run --locked` against its own checkout, preserving arguments, exit codes, caller directory, and project-relative configuration/diagnostics. Missing uv produces installation guidance without an interpreter fallback.
- Verified a fresh environment before syncing the existing `.venv`; also verified a project-local uv-downloaded Python with no system/PATH/registry changes. Direct and transitive library versions match the previous environment; obsolete installed SongDownloader 0.1 metadata was removed by synchronization.
- Translated all project Markdown documentation into English, retaining existing filenames and historical release/plan evidence. Application messages and confirmation behaviour retain their existing language.
- Added offline Windows launcher integration checks. The uv migration does not implement source selection, a global `sd` installer, media-tool provisioning, or cross-platform support. Online recognition acceptance and eventual Picard removal remain open.
- Verification: the original 68 tests passed before migration; the final suite has 75 passing tests including seven launcher/console checks. Fresh environments, uv-downloaded CPython 3.14.10, local interactive synthetic audio, offline startup, and documentation links are recorded in the migration report.
- Fixed the existing Windows NUL-input loophole discovered during verification: isatty alone treated NUL as interactive, so four launcher checks reached media work before the guard was corrected to require a real console. Logged results included HTTP 429 and unverified Gare Good / DJ Beatbox matches for a speech video; both logged runs ended on EOF without consent and retained their MP3. Corrected empty-pipe checks do not start media work. Online correctness acceptance remains open.

## 0.3.1 — 8 December 2026

- Implemented the previously deferred diagnostics plan after an explicit follow-up request: optional `-d`/`--debug`, unique local run folders, and separate records for tools, Shazam, iTunes, confirmation, and tag/file operations. Sanitization, bounded fields, immediate flushing, and isolated later log failures; no extra service requests or dependencies. Online recognition acceptance remained open.
- Consolidated authoritative instructions in `AGENTS.md`; an older compatibility redirect was retained at that time.
- Added the standing rule to document, test, specifically stage, commit with Codex attribution, and push completed work.
- Recorded uv and cross-device GitHub/sd setup as plans at that time and linked them from README.
- Updated the uv planning baseline to the ShazamIO/Mutagen 0.3.0 workflow. Later, the uv plan was revised for 0.3.1, diagnostics, explicit direct imports, fresh-environment verification, rollback, and separate follow-up plans. Those plan edits did not implement uv.

## 0.3.0 — 8 December 2026 (local migration; online acceptance open)

- CLI recognition switched from Picard to ShazamIO using up to three twelve-second samples. HTTP 429 and network failures are reported without internal retries.
- iTunes supplements a matching release; ambiguity or outages leave album information open.
- Added readable metadata/destination preview. Only explicit consent permits tagging or filing; Enter, rejection, and EOF preserve the download unchanged.
- Mutagen writes ID3 on a working copy. Album artist / album or `single` / optional track prefix and title reproduce the user's filing rules. Without a reliable identity, unchanged `inWork` filing is offered with explicit consent.
- Existing destinations are never overwritten. The download source is removed only after successful publication.
- At that release, songdl.cmd used the local venv and approved dependencies were in requirements.txt; diagnostics were not implemented yet.
- Actual Shazam acceptance was blocked by HTTP 429. Unused Picard code remained until a successful online test by explicit user decision.

## 0.2.1 — 8 December 2026

- Single-line ASCII download bar; concise completion output when redirected, with tool messages retained.
- Normalize YouTube links to a video ID and discard radio/playlist/time/tracking context; support common short, Music, mobile, and Shorts links.
- Distinguish a successful scan without a match from fingerprint/service/network failures; retain downloaded MP3s.
- Configure Picard naming at startup and eliminate the avoidable preset warning.
- Accept final Picard errors even if shutdown hangs after a fingerprint failure.
- Added radio-link/progress/Picard regressions and actual save/fingerprint-failure checks.

## 0.2.0 — 8 December 2026

- Direct terminal script: one URL, one download, one Picard run.
- yt-dlp downloads audio and converts through FFmpeg to MP3-V0 in one invocation with visible progress/messages.
- Picard directly names, tags, and moves into artist / album / title; its plugin reports absent/ambiguous identification and save failures.
- Removed SQLite, workers, queues, URL history, review lists, management commands, extra FFprobe/full decoding checks, custom ID3 reader, checksums, and separate Python file publication.
- Removed the custom package builder; direct songdl.cmd/python songdl.py checkout use.
- Optional paths in songdl.local.json; no automatic initialization or migration of old runtime data.
- Errors identify the step and retained MP3 path. Ctrl+C and exit statuses remain supported.

## 0.1.0 — 7 December 2026

- URL CLI with a persistent background queue; yt-dlp/Deno audio download and FFmpeg MP3-V0 conversion.
- Format/full decoding validation and reading Picard's MusicBrainz UFID.
- Isolated Picard 3 plugin with job-specific readiness/completion feedback.
- Conservative identity/release/fingerprint/duration/source checks; uncertain results deferred for review.
- Picard artist / album / title profile; status, manual review, targeted retry, and resume after restart.
- Prevent duplicate active jobs for the same video and protect existing music destinations.
- Destination-filesystem staging and crash recovery around publication.
- Tool diagnostics, bounded retries, size/time limits, rotating worker logs.
- Dependency-free custom package builder and tests with standard library plus installed media tools.

Historical 0.1 limitations included incomplete automatic working-file cleanup and no automatic resolution of multiple releases. README describes current behaviour and limits.
