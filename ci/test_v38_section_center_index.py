#!/usr/bin/env python3
"""Compile and run the worker center-palette cached-origin equivalence test."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "SectionCenterIndexTest.java"

if not SOURCE.is_file():
    raise SystemExit(f"required Java regression source missing: {SOURCE}")

with tempfile.TemporaryDirectory(prefix="section-center-index-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "SectionCenterIndexTest"],
        check=True,
    )
