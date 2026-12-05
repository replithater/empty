#!/usr/bin/env python3
"""Guard the immutable V37 baseline cache lifecycle used by paired qualification."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "v37-qualification.yml").read_text()
AUDIO_PREPARER = (ROOT / "ci" / "prepare_v37_audio.py").read_text()

checks = {
    "restores a checksum-addressed immutable baseline": (
        "uses: actions/cache/restore@v4" in WORKFLOW
        and "id: restore-v37-baseline" in WORKFLOW
        and "eaglercraft-26.2-v37-baseline.html.sha256" in WORKFLOW
    ),
    "cache key is pinned to handoff and baseline preparation scripts": (
        "handoff-73881a17354e4553" in WORKFLOW
        and "hashFiles('.github/workflows/patch-v37-inline-epk.py', 'ci/prepare_v37_audio.py', 'ci/apply_v38_gameplay_probe.py', 'ci/patches/v37-fix-mesh-worker-block-model-lighter-import.patch', 'ci/patches/v37-add-audio-epk-tasks.patch')" in WORKFLOW
    ),
    "cache restore runs before the paired build": (
        WORKFLOW.index("Restore immutable V37 baseline standalone HTML")
        < WORKFLOW.index("Build paired V37 baseline and V38 optimized standalone HTML")
    ),
    "cache hit validates the baseline hash before use": (
        'EXPECTED_BASELINE_SHA="$(cat "$BASELINE.sha256")"' in WORKFLOW
        and 'ACTUAL_BASELINE_SHA="$(sha256sum "$BASELINE" | awk \'{print $1}\')"' in WORKFLOW
        and 'if [ "$EXPECTED_BASELINE_SHA" = "$ACTUAL_BASELINE_SHA" ]; then' in WORKFLOW
    ),
    "invalid or missing cache falls back to a full V37 build": (
        'if [ "$BASELINE_CACHE_HIT" != true ]; then' in WORKFLOW
        and 'bash "$HANDOFF/BUILD/build-standalone.sh" > qualification-logs/full-build-v37-baseline.log' in WORKFLOW
        and 'python3 .github/workflows/patch-v37-inline-epk.py "$OUTPUT"' in WORKFLOW
    ),
    "successful baseline build persists an independent checksum sidecar": (
        'sha256sum "$BASELINE" | awk \'{print $1}\' > "$BASELINE.sha256"' in WORKFLOW
    ),
    "baseline cache is saved after the build and before browser setup": (
        WORKFLOW.index("Save immutable V37 baseline standalone HTML")
        > WORKFLOW.index("Build paired V37 baseline and V38 optimized standalone HTML")
        and WORKFLOW.index("Save immutable V37 baseline standalone HTML")
        < WORKFLOW.index("Cache Playwright Chromium")
    ),
    "restore and save use the exact same cache key": (
        len([line for line in WORKFLOW.splitlines() if line.strip().startswith("key: v37-baseline-html-")]) == 2
        and len(set(line.strip() for line in WORKFLOW.splitlines() if line.strip().startswith("key: v37-baseline-html-"))) == 1
    ),
    "audio object cache restores before official object preparation": (
        WORKFLOW.index("Restore official 26.2 audio object cache")
        < WORKFLOW.index("Fetch and verify official 26.2 audio objects")
        and ".ci-audio/object-cache" in WORKFLOW
    ),
    "audio cache key is pinned to the official index and preparation script": (
        "asset32-" in WORKFLOW
        and "hashFiles('ci/prepare_v37_audio.py')" in WORKFLOW
        and "49da57a9512de46382d2fe4b68af047fea7a16f9" in WORKFLOW
    ),
    "audio cache is saved only after successful preparation and cache misses": (
        "steps.prepare-v37-audio.outcome == 'success'" in WORKFLOW
        and "steps.restore-v37-audio-objects.outputs.cache-hit != 'true'" in WORKFLOW
        and "uses: actions/cache/save@v4" in WORKFLOW
        and "Save verified official 26.2 audio object cache" in WORKFLOW
    ),
    "audio cache saving is non-blocking and has no duplicate YAML keys": (
        WORKFLOW[WORKFLOW.index("Save verified official 26.2 audio object cache"):WORKFLOW.index("Check browser gameplay and FPS harness syntax")].count("continue-on-error: true") == 1
    ),
    "audio cache restore and save use the same asset-index key": (
        len([line for line in WORKFLOW.splitlines() if line.strip().startswith("key: v37-audio-objects-")]) == 2
        and len(set(line.strip() for line in WORKFLOW.splitlines() if line.strip().startswith("key: v37-audio-objects-"))) == 1
    ),
    "audio preparer validates cached bytes and evicts invalid objects": (
        "sha1_hex(data) == digest" in AUDIO_PREPARER
        and "cached.unlink()" in AUDIO_PREPARER
        and "len(data) == expected_size" in AUDIO_PREPARER
        and "ASSET_INDEX_SHA1 = \"49da57a9512de46382d2fe4b68af047fea7a16f9\"" in AUDIO_PREPARER
    ),
    "cache save does not overwrite a previously restored cache": (
        "steps.restore-v37-baseline.outputs.cache-hit != 'true'" in WORKFLOW
        and "uses: actions/cache/save@v4" in WORKFLOW
        and "continue-on-error: true" in WORKFLOW
    ),
}

for label, passed in checks.items():
    if not passed:
        raise AssertionError(label)
    print("PASS:", label)

print("V37 baseline cache workflow regression PASS checks=" + str(len(checks)))
