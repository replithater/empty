#!/usr/bin/env python3
"""Static guard for the worker-region snapshot-array view overlay."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
OVERLAY = ROOT / "apply_v38_progressive_uploads.py"
source = OVERLAY.read_text()

required = (
    "private int[] blockStateIndices;",
    "private byte[] blockLightNibbles;",
    "private byte[] skyLightNibbles;",
    "private int[][] tintValues;",
    "this.blockStateIndices = snap.blockStateIndices;",
    "this.blockLightNibbles = snap.blockLightNibbles;",
    "this.skyLightNibbles = snap.skyLightNibbles;",
    "this.tintValues = snap.tints;",
    "this.blockStateIndices = null;",
    "this.blockLightNibbles = null;",
    "this.skyLightNibbles = null;",
    "this.tintValues = null;",
    'worker_region = worker_region.replace("this.snap.blockStateIndices", "this.blockStateIndices")',
    'worker_region = worker_region.replace("this.snap.blockLightNibbles", "this.blockLightNibbles")',
    'worker_region = worker_region.replace("this.snap.skyLightNibbles", "this.skyLightNibbles")',
    'worker_region = worker_region.replace("this.snap.tints", "this.tintValues")',
    'print("V38-AN worker region binds snapshot index, light, and tint arrays once per load and releases them on clear.")',
)

missing = [token for token in required if token not in source]
if missing:
    raise SystemExit("worker snapshot array-view overlay is incomplete: " + "; ".join(missing))

print("WorkerSnapshotArrayViewsOverlayTest PASS bindings=4 releases=4 hotDereferencesRemoved=true")
