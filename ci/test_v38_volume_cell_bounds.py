#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "VolumeCellBoundsTest.java"

with tempfile.TemporaryDirectory(prefix="volume-cell-bounds-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "net.lax1dude.eaglercraft.v1_8.mesh.VolumeCellBoundsTest"],
        check=True,
    )
