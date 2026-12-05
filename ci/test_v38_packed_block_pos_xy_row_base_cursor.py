#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "PackedBlockPosXYRowBaseCursorTest.java"

with tempfile.TemporaryDirectory(prefix="packed-block-pos-xy-row-base-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "PackedBlockPosXYRowBaseCursorTest"],
        check=True,
    )
