#!/usr/bin/env python3
"""Compile and run active-palette-prefix serialization equivalence tests."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "PalettePrefixTest.java"

with tempfile.TemporaryDirectory(prefix="palette-prefix-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "PalettePrefixTest"], check=True)
