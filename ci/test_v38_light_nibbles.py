#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "PackedLightNibbles.java"
TEST = ROOT / "engine" / "PackedLightNibblesTest.java"

with tempfile.TemporaryDirectory(prefix="packed-light-nibbles-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE), str(TEST)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "PackedLightNibblesTest"], check=True)
