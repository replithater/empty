#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "SectionCenterIndexTest.java"

with tempfile.TemporaryDirectory(prefix="section-center-index-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "SectionCenterIndexTest"], check=True)
