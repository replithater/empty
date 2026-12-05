#!/usr/bin/env python3
"""Compile and run the bounded asynchronous block-entity position buffer pool test."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = (
    ROOT / "engine" / "BlockEntityPositionBufferPool.java",
    ROOT / "engine" / "BlockEntityPositionBufferPoolTest.java",
)

with tempfile.TemporaryDirectory(prefix="block-entity-position-pool-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.BlockEntityPositionBufferPoolTest"],
        check=True,
    )
