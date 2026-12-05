#!/usr/bin/env python3
"""Compile and run the reusable sparse tint row capacity regression."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "engine"
SOURCES = (
    ENGINE / "SparseTintRowBuffer.java",
    ENGINE / "TintMaskValueWriter.java",
    ENGINE / "SparseTintRowBufferTest.java",
)

with tempfile.TemporaryDirectory(prefix="sparse-tint-row-capacity-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.SparseTintRowBufferTest"],
        check=True,
    )
