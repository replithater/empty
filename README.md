# Eaglercraft 26.2 — V37 qualification

This repository is the CI intake point for the V37 handoff. It is intentionally kept separate from the source workspace until the exact handoff archive is committed.

## Add the handoff archive

Place the original file at the repository root with this exact name:

`V37-26.2-Handoff-20261202.zip`

Expected SHA-256:

`73881a17354e4553e4f3f27600735b81ddc20cf597bb750b98e32edab9515be1`

The workflow verifies that hash, extracts the archive, verifies all 54,123 project-manifest entries and the seven delivery checksums, replays the V31–V37 source regression suites, and then runs the full standalone HTML build with JDK 25 and Node 22.

From a local clone, the intake step is:

```sh
git clone https://github.com/replithater/empty.git
cd empty
cp /path/to/V37-26.2-Handoff-20261202.zip .
git add V37-26.2-Handoff-20261202.zip
git commit -m "Add V37 26.2 handoff archive"
git push origin main
```

Pushing the archive triggers **V37 qualification** automatically. A manual run is also available under the repository's Actions tab.

## Runner and output

The workflow uses the standard `ubuntu-24.04` GitHub-hosted runner. For a public repository, GitHub documents this runner as 4 CPU / 16 GB RAM / 14 GB SSD, which matches the handoff's 16 GiB recommendation and its 13 GiB build process-tree cap. The workflow checks the actual memory limit before starting.

On success, the Actions run retains the standalone client HTML, source-test log, build log and SHA-256 metadata as a 30-day workflow artifact.

## Qualification boundary

A successful CI build does not by itself establish browser gameplay correctness or an FPS improvement. The handoff still requires a browser boot, single-player world entry, save/reload and the controlled eight-chunk A/B measurements described in the archived `PLAN/` files.
