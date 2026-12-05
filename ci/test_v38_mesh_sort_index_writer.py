#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine" / "native-index-test-stubs/org/lwjgl/system/MemoryUtil.java",
    ROOT / "engine" / "MeshSortIndexWriter.java",
    ROOT / "engine" / "MeshSortIndexWriterTest.java",
]

with tempfile.TemporaryDirectory(prefix="mesh-sort-index-writer-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "com.mojang.blaze3d.vertex.MeshSortIndexWriterTest"],
        check=True,
    )
