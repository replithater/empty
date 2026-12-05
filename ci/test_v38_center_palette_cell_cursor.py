#!/usr/bin/env python3
"""Compile and exhaustively verify the worker center-palette cell cursor."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = (
    ROOT / "engine" / "center-palette-test-stubs" / "net" / "lax1dude" / "eaglercraft"
    / "v1_8" / "mesh" / "SectionSnapshot.java",
    ROOT / "engine" / "CenterPaletteCellCursor.java",
    ROOT / "engine" / "CenterPaletteCellCursorTest.java",
)

with tempfile.TemporaryDirectory(prefix="center-palette-cell-cursor-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.CenterPaletteCellCursorTest"],
        check=True,
    )
