# Project instructions

## Scope and sources of truth

- These instructions govern work on this repository. Keep them focused on durable working rules rather than release history or detailed feature specifications.
- Use [README.md](README.md) as the concise entry point, workflow guides in `docs/` for usage, development and diagnosis, and [CHANGELOG.md](CHANGELOG.md) for changes. Document current constraints where they affect the reader's task.
- Plans live in `plans/done/` for completed or superseded historical work and `plans/outstanding/` for pending or partially completed work. Preserve stated acceptance limits when classifying plans. A plan describes intended work; implementing it requires an implementation request. Do not treat documentation updates as permission to build unrelated planned features.
- Preserve documented migration constraints and compatibility code until the agreed acceptance conditions are met. Unused code is not automatically authorized for removal.

## Collaboration and task boundaries

- Carry out authorized work through implementation, suitable checks, documentation, and delivery. Make routine implementation decisions without repeatedly asking for permission.
- Ask when an uncertainty materially changes behaviour, dependencies, data handling, or scope. Do not invent additional requirements or assume approval for unrelated actions.
- Explain meaningful findings and blockers briefly. Distinguish completed work from proposals and unresolved limitations.
- Follow the user's language in conversation. Repository documentation and Git/GitHub content use English; do not translate existing application prompts without a request.

## Implementation and environment

- Prefer small, readable changes using Python's standard library and existing dependencies. Avoid speculative abstractions, infrastructure, and management features.
- Preserve existing behaviour outside the requested change. Application code belongs in `songdownloader/`, tests in `tests/`, plans in `plans/`, and detailed workflow documentation in `docs/`; keep essential user instructions in README.
- Use `uv sync --locked` for setup and `uv run --locked` for execution. Keep `pyproject.toml`, `.python-version`, and the generated `uv.lock` consistent.
- Keep `package = false`. Do not introduce custom builds, duplicate dependency lists, or manual lockfile edits. Make dependency upgrades a separate, deliberate change.
- Declare directly imported external packages explicitly. Obtain agreement before introducing new libraries or services; install/update external executables only within authorized scope.
- Preserve existing environments while checking migrations. Resolve application/configuration paths consistently and preserve the caller's working directory.
- Pass external-tool arguments without shell evaluation of user input, URLs, titles, or paths.

## Application decisions and data safety

- Before the application writes or moves user data, show the proposed changes, missing information, and exact destination. Approval applies to that displayed proposal.
- Require explicit application consent. Rejection, Enter, EOF, and noninteractive input never count as approval. This runtime rule does not require renewed permission for repository edits the user already requested.
- Preserve user files and settings. Do not overwrite existing destinations or migrate/delete unrelated data. Use working copies for risky file changes and retain the source until successful completion.
- Errors should identify the failed step, available cause, and retained file path. Handle cancellation without losing data or reporting incomplete work as success.
- Keep diagnostics opt-in, local, bounded, sanitized, and untracked. Exclude credentials, audio, and sensitive request data. Logging must not change decisions, hide the original error, or authorize writes.

## Verification and documentation

- Run checks appropriate to the change. Cover decisions, cancellation, failure paths, and actual file operations where relevant; avoid tests that merely repeat implementation details.
- Use the project's unittest suite through uv for relevant code changes. For documentation-only work, check links and consistency instead of running unnecessary audio/network tests.
- Inspect the final diff and run `git diff --check`. Report failures and remaining limitations accurately; controlled/local tests do not establish online correctness or platform support.
- Update affected documentation and `CHANGELOG.md` in the same task. Clearly distinguish planned, implemented, and verified behaviour; preserve historical release evidence.
- Keep essential user documentation concise in README, without a closing link/plan index. Prefer clear headings and short bullets; include enough context to avoid ambiguity.
- Maintain and progressively expand the workflow guides as the product evolves. Update the affected usage, development, troubleshooting and future build procedures, examples and help in the same task as a process change. Focus on prerequisites, actions, expected outcomes and safe recovery; add internal implementation detail only when the reader needs it. Keep planned features distinct from working instructions.
- Keep secrets, local configuration, environments, logs, downloaded media, and runtime test data out of Git.
- Keep documentation free of details about an individual computer, installed programs, PATH contents, executable locations, and locally observed tool versions unless they are essential to explain a reproducible requirement or failure. Document project requirements and compatibility constraints instead of workstation inventories.
- Formulate plans and ideas for the application and its supported environments generally, using placeholders and portable examples. Do not tailor designs to the current computer. Preserve essential historical release/test evidence; include environment details only to the minimum necessary extent.

## Task branches and isolation

- Follow the active Git workflow in the primary repository (`plans/done/PLAN_GIT_WORKFLOW.md`), including for documentation tasks. Inspect branch, remote, upstream, worktree state, and matching PRs. Refresh the remote base before Git changes.
- Use a descriptive `codex/` branch from current `origin/main` for large changes and whenever isolation is needed. Reuse an existing task branch for corrections and identify deliberate dependencies on unmerged work. Documentation additions/updates and small changes may be committed and pushed to `main` after appropriate checks, without a PR; use a clean isolated checkout when necessary.
- Preserve unrelated changes; do not silently stash, reset, discard, or carry them into another task. If isolation is needed, create a worktree in the configured Codex worktree area and attach it to the chat.
- Do not force-push or rewrite published history. Integrate divergence safely; never overwrite unclear conflicting work.

## Checks, documentation, and delivery

- Complete authorized implementation, appropriate checks, affected documentation, and changelog before delivery. Stage only own task files or hunks.
- Commit and push completed work. Create/update a draft PR targeting `main` only for large changes, such as substantial features, broad refactors, or consequential behaviour/data-handling changes. Documentation additions/updates and small focused changes do not require a PR. Judge application impact rather than document length or line count; do not split a large change to avoid review. This preparation and checked direct delivery of small/documentation changes are authorized, subject to technical permission requirements.
- Keep required PRs draft until separate merge approval. The small-change route never authorizes merging an existing PR, bypassing remote protections, or publishing a release. If direct delivery is blocked by required repository protections, preserve the checked commit and report the block rather than bypassing it or silently creating an unwanted PR.
- Use English for Git/GitHub content and meaningful commit messages. Include `Co-authored-by: Codex <noreply@openai.com>` in every own commit.
- For a required PR, describe resulting behaviour, checks, tested head SHA, and remaining limits; verify remote base/head and diff. For direct delivery, verify the pushed commit and remote `main`. Local checks do not establish passing GitHub CI. Do not add reviewer requests, assignments, or unrelated notifications without instruction.

## Merge authorization

- Merge only after separate user approval referring to the concrete PR. Verify repository, base `main`, current head, scope, reviews, and checks; meaningful changes since review require presenting the updated result.
- Respect required CI/reviews and run appropriate local checks. Integrate changed `main` safely and rerun affected checks. No CI is not passing CI; pending/failing required checks block merge.
- Prefer squash merge, constrain it to the tested head where supported, and preserve a meaningful English subject and Codex co-author trailer. Approval includes making that reviewed draft ready. Never use admin bypass or enable unattended auto-merge without instruction.
- Verify the merged SHA and `origin/main`; fast-forward only a clean local checkout. Delete a merged task branch only when exclusively task-owned with no unmerged work; preserve dirty/shared/unclear checkouts and branches.

## Versions, immutable tags, and releases

- Keep ordinary work under `Unreleased`. Create versions, tags, or releases only for explicit tasks. Apply the same size-based delivery rules to preparation; whenever a PR is required, its merge needs separate approval. A small version/documentation change alone does not require a PR.
- Inspect existing versions, tags, and releases. Use matching application versions and `vMAJOR.MINOR.PATCH` tags; during `0.x`, use patch for compatible fixes and minor for new behaviour or deliberate breakage. Update version files, README, changelog, and uv-generated metadata together.
- Annotate and push only the specific verified release commit on `main`; verify the remote peeled target SHA. Never move, overwrite, force-push, or automatically delete version tags. Historical tags must retain their actual commits.
- A tag request does not authorize GitHub publication. For a version-only request, make publication intent explicit. An explicit release task authorizes publication after checks and any separate merge approval, without redundant publication approval.
- Verify the existing remote tag before release creation; preserve existing releases, repository visibility, intended draft/prerelease/latest state, and tested assets. Do not backfill history, publish package indexes, or change repository settings without instruction. Preserve documented online-recognition limits.

## Failure and final reporting

- Preserve work on failure and report only stages actually reached: local commit, branch push, draft PR awaiting approval, approved merged SHA, verified tag, draft release, or published release.
- Verify remote synchronization and working-tree state after pushing. Report branch, commit, PR URL, checks/limits, remaining changes, and failed steps. Verify release URL, target commit, publication state, and assets when requested; a tag push is separate from release publication.
