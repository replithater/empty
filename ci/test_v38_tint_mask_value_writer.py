#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine" / "TintMaskValueWriter.java",
    ROOT / "engine" / "TintMaskValueWriterTest.java",
]

with tempfile.TemporaryDirectory(prefix="tint-mask-value-writer-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "net.lax1dude.eaglercraft.v1_8.mesh.TintMaskValueWriterTest"],
        check=True,
    )
