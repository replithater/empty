#!/usr/bin/env python3
"""Regression tests for the V37/V38 paired benchmark summary."""
import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("summarize_v38_paired_benchmark.py")
SPEC = importlib.util.spec_from_file_location("paired_summary", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class PairedBenchmarkSummaryTest(unittest.TestCase):
    def _pair(self, mode, repeat, fps_delta, complete=True):
        return {
            "mode": mode,
            "repeat": repeat,
            "complete": complete,
            "stationary": {
                "medianFpsImprovementPct": fps_delta,
                "onePercentLowImprovementPct": fps_delta - 1,
                "p99FrameTimeReductionPct": fps_delta + 2,
            },
            "movement": {
                "medianFpsImprovementPct": fps_delta + 1,
                "onePercentLowImprovementPct": fps_delta,
                "p99FrameTimeReductionPct": fps_delta + 3,
            },
            "terrainReadyMsReductionPct": fps_delta - 2,
            "uploadCpuP95ReductionPct": fps_delta - 3,
            "pendingUploadPeakReductionPct": fps_delta - 4,
            "usedHeapPeakReductionPct": fps_delta - 5,
            "frameSamples": {
                "baseline": {"stationary": 24, "movement": 24},
                "optimized": {"stationary": 24, "movement": 24},
            },
            "baselinePageErrors": 0,
            "optimizedPageErrors": 0,
            "baselineWorkerModeConfirmed": True,
            "optimizedWorkerModeConfirmed": True,
        }

    def test_complete_summary_uses_median_and_range_of_paired_repeats(self):
        pairs = []
        for mode in MODULE.EXPECTED_MODES:
            pairs.extend([
                self._pair(mode, 1, 1.0),
                self._pair(mode, 2, 3.0),
                self._pair(mode, 3, 2.0),
            ])
        summary = MODULE.render_summary({
            "configuration": {"repeats": 3, "rendererMode": "SwiftShader/software"},
            "disclaimer": "same-runner comparison only",
            "comparisonMethod": "alternating paired builds",
            "runs": [{} for _ in range(24)],
            "pairedComparisons": pairs,
        })
        self.assertIn("Measurement status: COMPLETE", summary)
        self.assertIn("12/12", summary)
        self.assertIn("+2.00% (+1.00% to +3.00%; 3/3 positive)", summary)
        self.assertIn("same-runner comparison only", summary)
        self.assertIn("not a confidence interval", summary)

    def test_missing_or_incomplete_pairs_never_report_complete(self):
        pairs = [self._pair(mode, 1, 4.0) for mode in MODULE.EXPECTED_MODES]
        pairs.append(self._pair("nomesh", 2, 5.0, complete=False))
        summary = MODULE.render_summary({
            "configuration": {"repeats": 3},
            "pairedComparisons": pairs,
        })
        self.assertIn("Measurement status: PARTIAL", summary)
        self.assertIn("Do not interpret missing pairs as zero change", summary)
        self.assertIn("1/3", summary)

    def test_zero_frame_pairs_are_not_complete_even_when_marked_complete(self):
        pairs = []
        for mode in MODULE.EXPECTED_MODES:
            pair = self._pair(mode, 1, 6.0)
            pair["frameSamples"]["optimized"]["stationary"] = 0
            pairs.append(pair)
        summary = MODULE.render_summary({
            "configuration": {"repeats": 1, "minFrameSamples": 8},
            "pairedComparisons": pairs,
        })
        self.assertIn("Measurement status: INCOMPLETE", summary)
        self.assertIn("0/4 complete pairs", summary)
        self.assertIn("Minimum stationary and movement samples per build: 8", summary)
        self.assertIn("n/a", summary)

    def test_page_errors_and_unconfirmed_worker_modes_are_rejected(self):
        pairs = []
        for mode in MODULE.EXPECTED_MODES:
            pair = self._pair(mode, 1, 5.0)
            if mode == "meshworkers=2":
                pair["optimizedWorkerModeConfirmed"] = False
            if mode == "adaptive":
                pair["baselinePageErrors"] = 1
            pairs.append(pair)
        summary = MODULE.render_summary({
            "configuration": {"repeats": 1, "minFrameSamples": 8},
            "pairedComparisons": pairs,
        })
        self.assertIn("Measurement status: PARTIAL", summary)
        self.assertIn("2/4 complete pairs", summary)

    def test_empty_results_are_incomplete(self):
        summary = MODULE.render_summary({}, "benchmark JSON not found")
        self.assertIn("Measurement status: INCOMPLETE", summary)
        self.assertIn("benchmark JSON not found", summary)
        self.assertIn("n/a", summary)


if __name__ == "__main__":
    unittest.main()
