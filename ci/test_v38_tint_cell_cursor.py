#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine" / "TintCellCursor.java",
    ROOT / "engine" / "TintCellCursorTest.java",
]

with tempfile.TemporaryDirectory(prefix="tint-cell-cursor-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.TintCellCursorTest"],
        check=True,
    )
