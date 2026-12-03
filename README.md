# Eaglercraft 26.2 — V37 qualification

This repository is the CI intake point for the V37 handoff. The source archive is carried as a GitHub Release asset rather than a Git-tracked file because browser uploads to repository contents are limited to 25 MiB.

## Upload the handoff using GitHub.com only

The handoff archive is approximately 60 MB, and its expected SHA-256 is:

`73881a17354e4553e4f3f27600735b81ddc20cf597bb750b98e32edab9515be1`

1. Download `V37-26.2-Handoff-20261202.zip` from the ChatGPT conversation.
2. Open [Releases](https://github.com/replithater/empty/releases).
3. Click **Draft a new release**.
4. Under **Choose a tag**, type `v37-handoff-intake` and create that tag. Set the target to `main`.
5. Set the title to `V37 26.2 handoff intake`.
6. In the binaries/attachments area, choose or drag in `V37-26.2-Handoff-20261202.zip`.
7. Publish the release.

Do not upload the ZIP through **Add file → Upload files**. GitHub browser uploads to repository contents are limited to 25 MiB. A release asset supports files under 2 GiB, so the 60 MB handoff fits.

Publishing the `v37-handoff-intake` release automatically starts the **V37 qualification** workflow. No terminal, Git command, personal access token, or local development tool is needed. A manual retry is also available under [Actions](https://github.com/replithater/empty/actions) → **V37 qualification** → **Run workflow**.

## What the workflow does

- Downloads the release asset and verifies its SHA-256.
- Extracts the handoff and verifies all 54,123 source-manifest entries.
- Verifies the seven delivery checksums.
- Checks for JDK 25, Node 22+, and sufficient cgroup memory.
- Replays the V31–V37 source regression suites on the pristine source and after the minimal CI compiler correction.
- Downloads Minecraft 26.2 asset index 32, verifies its pinned SHA-1, downloads the official `.ogg` objects, and checks every object against its indexed SHA-1 and byte size.
- Builds separate `sounds.epk` and `music.epk` archives from those verified audio objects; the EPK packager round-trip verifies archive membership and CRCs.
- Runs the handoff's actual `BUILD/build-standalone.sh` production build script.
- Retains the standalone HTML, optional music resource-pack ZIP, logs, and SHA-256 metadata as a 30-day Actions artifact.

The build preflight will stop the job if the hosted runner is below the handoff's minimum 10 GiB memory budget. The observed runner limit is recorded in the Actions log. Audio objects are not stored in Git: CI stages them in the ephemeral runner workspace from the pinned official index and verifies each download before packaging. No audio transcoding is performed.

## Qualification boundary

A successful CI build does not by itself establish browser gameplay correctness or an FPS improvement. The handoff still requires a browser boot, single-player world entry, save/reload, and the controlled eight-chunk A/B measurements described in the archived `PLAN/GAMEPLAY-AB-TEST.md`.

The handoff also calls out a source-provenance caveat: preserve `SOURCE/project/receipt.json` and confirm the source/binary lineage before distributing a rebuilt client as a drop-in replacement for the separate standalone HTML.
