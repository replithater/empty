#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "engine" / "SparseTintRowBuffer.java"
TEST = ROOT / "engine" / "SparseTintRowBufferTest.java"

with tempfile.TemporaryDirectory(prefix="sparse-tint-row-buffer-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(SOURCE), str(TEST)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "SparseTintRowBufferTest"], check=True)
