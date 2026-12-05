#!/usr/bin/env python3
"""Compile and run sparse worker tint-row compact/dense equivalence tests."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = (
    ROOT / "engine" / "TintMaskValueReader.java",
    ROOT / "engine" / "TintMaskValueRow.java",
    ROOT / "engine" / "TintMaskValueRowTest.java",
)

with tempfile.TemporaryDirectory(prefix="tint-mask-value-row-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.TintMaskValueRowTest"],
        check=True,
    )
