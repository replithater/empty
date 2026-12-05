#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "TintSourceIdentityCacheTest.java"

with tempfile.TemporaryDirectory(prefix="tint-source-cache-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "TintSourceIdentityCacheTest"], check=True)
