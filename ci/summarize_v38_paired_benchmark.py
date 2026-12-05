#!/usr/bin/env python3
"""Render a concise, uncertainty-aware summary of paired V37/V38 benchmark results."""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
from pathlib import Path
from typing import Any

EXPECTED_MODES = ("nomesh", "meshworkers=1", "meshworkers=2", "adaptive")
MODE_LABELS = {
    "nomesh": "No mesh workers",
    "meshworkers=1": "1 mesh worker",
    "meshworkers=2": "2 mesh workers",
    "adaptive": "Adaptive",
}
RESOURCE_METRICS = (
    ("terrainReadyMsReductionPct", "Boot to terrain-ready"),
    ("uploadCpuP95ReductionPct", "Upload CPU p95"),
    ("pendingUploadPeakReductionPct", "Peak pending upload bytes"),
    ("usedHeapPeakReductionPct", "Peak used heap"),
)


def nested(value: dict[str, Any], dotted_key: str) -> Any:
    current: Any = value
    for key in dotted_key.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def numeric(values: list[Any]) -> list[float]:
    result: list[float] = []
    for value in values:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = float(value)
            if math.isfinite(number):
                result.append(number)
    return result


def format_pct(values: list[Any]) -> str:
    numbers = numeric(values)
    if not numbers:
        return "n/a"
    median = statistics.median(numbers)
    low = min(numbers)
    high = max(numbers)
    wins = sum(number > 0 for number in numbers)
    return f"{median:+.2f}% ({low:+.2f}% to {high:+.2f}%; {wins}/{len(numbers)} positive)"


def is_complete_pair(pair: dict[str, Any], minimum_samples: int) -> bool:
    if pair.get("complete") is not True:
        return False
    if (pair.get("baselinePageErrors", 0) or 0) != 0 or (pair.get("optimizedPageErrors", 0) or 0) != 0:
        return False
    mode = pair.get("mode")
    if mode != "nomesh" and (
        pair.get("baselineWorkerModeConfirmed") is not True
        or pair.get("optimizedWorkerModeConfirmed") is not True
    ):
        return False
    frame_samples = pair.get("frameSamples")
    if not isinstance(frame_samples, dict):
        return False
    for variant in ("baseline", "optimized"):
        variant_samples = frame_samples.get(variant)
        if not isinstance(variant_samples, dict):
            return False
        for phase in ("stationary", "movement"):
            count = variant_samples.get(phase)
            if not isinstance(count, (int, float)) or isinstance(count, bool) or count < minimum_samples:
                return False
    return True


def render_summary(data: dict[str, Any], input_note: str | None = None) -> str:
    config = data.get("configuration") if isinstance(data.get("configuration"), dict) else {}
    repeats_raw = config.get("repeats", 3)
    expected_repeats = repeats_raw if isinstance(repeats_raw, int) and repeats_raw > 0 else 3
    min_samples_raw = config.get("minFrameSamples", 8)
    minimum_samples = min_samples_raw if isinstance(min_samples_raw, int) and min_samples_raw > 0 else 8
    pairs_raw = data.get("pairedComparisons")
    pairs = pairs_raw if isinstance(pairs_raw, list) else []
    runs_raw = data.get("runs")
    runs = runs_raw if isinstance(runs_raw, list) else []
    disclaimer = data.get("disclaimer") or "Renderer type and measurement limits were not recorded in the input."
    renderer_mode = config.get("rendererMode", "not recorded")

    by_mode: dict[str, list[dict[str, Any]]] = {mode: [] for mode in EXPECTED_MODES}
    for pair in pairs:
        if isinstance(pair, dict):
            mode = pair.get("mode")
            if mode in by_mode:
                by_mode[mode].append(pair)

    expected_total = expected_repeats * len(EXPECTED_MODES)
    complete_total = sum(
        1 for mode in EXPECTED_MODES for pair in by_mode[mode]
        if is_complete_pair(pair, minimum_samples)
    )
    all_complete = complete_total == expected_total and all(
        len(by_mode[mode]) == expected_repeats
        and all(is_complete_pair(pair, minimum_samples) for pair in by_mode[mode])
        for mode in EXPECTED_MODES
    )
    status = "COMPLETE" if all_complete else ("PARTIAL" if complete_total else "INCOMPLETE")

    lines = [
        "# Paired V37 / V38 renderer performance",
        "",
        f"**Measurement status: {status}** — {complete_total}/{expected_total} complete pairs across four worker modes.",
    ]
    if input_note:
        lines.extend(["", f"Input note: {input_note}"])
    lines.extend([
        "",
        f"- Renderer: '{renderer_mode}'",
        f"- Completed benchmark runs recorded: {len(runs)}",
        f"- Configured repeats per mode: {expected_repeats}",
        f"- Minimum stationary and movement samples per build: {minimum_samples}",
        f"- Maximum retained frame interval: {config.get('maxValidFrameMs', 30000)} ms",
        f"- Comparison: '{data.get('comparisonMethod', 'not recorded')}'",
        "",
        "Positive percentages mean improvement in V38: higher FPS / 1% lows, or lower frame times / resource values.",
        "Each percentage summarizes the median of completed paired repeats; the range shows the observed minimum and maximum. This is descriptive evidence, not a confidence interval.",
        "",
        "## Runtime results by worker mode",
        "",
        "| Mode | Complete pairs | Stationary FPS | Stationary 1% low | Movement FPS | Movement 1% low | Stationary p99 | Movement p99 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])

    for mode in EXPECTED_MODES:
        mode_pairs = by_mode[mode]
        complete = [pair for pair in mode_pairs if is_complete_pair(pair, minimum_samples)]
        lines.append(
            "| " + " | ".join([
                MODE_LABELS[mode],
                f"{len(complete)}/{expected_repeats}",
                format_pct([nested(pair, "stationary.medianFpsImprovementPct") for pair in complete]),
                format_pct([nested(pair, "stationary.onePercentLowImprovementPct") for pair in complete]),
                format_pct([nested(pair, "movement.medianFpsImprovementPct") for pair in complete]),
                format_pct([nested(pair, "movement.onePercentLowImprovementPct") for pair in complete]),
                format_pct([nested(pair, "stationary.p99FrameTimeReductionPct") for pair in complete]),
                format_pct([nested(pair, "movement.p99FrameTimeReductionPct") for pair in complete]),
            ]) + " |"
        )

    lines.extend([
        "",
        "## Boot and resource indicators",
        "",
        "| Mode | " + " | ".join(label for _, label in RESOURCE_METRICS) + " |",
        "|---|" + "|".join(["---:"] * len(RESOURCE_METRICS)) + "|",
    ])
    for mode in EXPECTED_MODES:
        complete = [pair for pair in by_mode[mode] if is_complete_pair(pair, minimum_samples)]
        lines.append(
            "| " + " | ".join([
                MODE_LABELS[mode],
                *[format_pct([nested(pair, key) for pair in complete]) for key, _ in RESOURCE_METRICS],
            ]) + " |"
        )

    lines.extend([
        "",
        "## Qualification boundary",
        "",
        str(disclaimer),
        "",
        "GitHub-hosted headless Chromium uses SwiftShader/software rendering in this workflow. Results compare these two builds on that runner only; they are not physical-GPU or target-device FPS claims.",
    ])
    if not all_complete:
        lines.extend([
            "",
            "**Do not interpret missing pairs as zero change.** The result is incomplete; failed or unstarted runs must be investigated from the raw JSON and workflow logs.",
        ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="gameplay-results/fps-v37-v38-paired.json")
    parser.add_argument("--output", default="gameplay-results/fps-v37-v38-summary.md")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    note = None
    try:
        loaded = json.loads(input_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
        else:
            note = "benchmark JSON root was not an object"
    except FileNotFoundError:
        note = f"benchmark JSON not found: {input_path}"
    except (OSError, json.JSONDecodeError) as error:
        note = f"could not read benchmark JSON: {error}"

    markdown = render_summary(data, note)
    output_path.write_text(markdown, encoding="utf-8")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary_file:
            summary_file.write(markdown)
    print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
