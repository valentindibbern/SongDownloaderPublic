# Publish reviewed source snapshots

The primary SongDownloader repository is the development source. SongDownloaderPublic receives independent snapshots on its `main` branch. Set up this workflow in the primary checkout.

```powershell
git remote add public https://github.com/valentindibbern/SongDownloaderPublic.git
git fetch origin
uv sync --locked
```

If `public` already exists, check both URLs with `git remote get-url --all public` and `git remote get-url --push --all public`. The script requires them to match `publish.config.json`. Keep the configuration in the primary repository. It allows more literal repository-relative exclusions alongside the fixed exclusions for plans, publication tooling and the workflow that uploads internal binaries.

## Preview a selected commit

Use a commit hash, branch, tag or `HEAD`. A tag here selects source files. It does not create a public tag. Use an English public commit message. Replace `SOURCE_REF` with the intended committed revision.

```powershell
$sourceRef = 'SOURCE_REF'
$message = 'Publish SongDownloader source snapshot'
uv run --locked -- python scripts/publish_snapshot.py $sourceRef --message $message
```

Record the full source commit, filtered tree and public parent from the output. Use the full source commit for publication so the selection stays fixed. The preview stops on an unreachable remote, an unapproved file type or a recognized sensitive pattern. It does not write to GitHub.

## Review the exact file tree

Replace the placeholders with the values from that preview.

```powershell
$sourceCommit = 'SOURCE_COMMIT_SHA'
$tree = 'FILTERED_TREE_SHA'
git ls-tree -r --name-only $tree
git diff --name-status $sourceCommit $tree
$reviewArchive = Join-Path $env:TEMP ("SongDownloader-review-" + $tree + ".zip")
git archive --format=zip --output=$reviewArchive $tree
```

Use a fresh location for the review archive and keep it out of Git. Inspect the files and commit message for credentials, profile paths, device names, personal configuration, test data, private links and indirect references. Automated checks cover specific patterns. Open the expanded archive and run the relevant application tests when the snapshot changes runtime behaviour. In particular, check that installation, local build scripts and relative documentation links work without `plans/`.

## Publish the reviewed tree

For the first snapshot, when the preview reports no public parent, run the first command. For later snapshots, use the second form with the full parent SHA. Review again if the source, exclusions or public parent change.

```powershell
uv run --locked -- python scripts/publish_snapshot.py $sourceCommit --message $message --publish $tree
uv run --locked -- python scripts/publish_snapshot.py $sourceCommit --message $message --publish $tree --parent PUBLIC_PARENT_SHA
```

The helper packs only the filtered tree into a temporary Git repository. It creates a new root commit or appends one commit to the verified public branch. It uses the configured GitHub account name and noreply address for the new metadata. It verifies the remote branch after the push. An identical file tree on the public tip produces no new commit. A competing update stops publication.

```powershell
git ls-remote --heads --tags public
```

Check that the public branch points to the printed commit. Each snapshot contains the entire chosen file state, including changes that survived unpublished intermediate commits. Files deleted or excluded in a later snapshot disappear from its tree. Previously published versions of those files are still reachable through public history.

The publication step uses a temporary Git index and a separate bare repository. It sends one branch ref and leaves private branches, tags, existing releases, the normal index and working files alone. GitHub Releases, release assets, Actions artifacts, PRs and issues are outside this workflow. Create any future public release as a separate task.
