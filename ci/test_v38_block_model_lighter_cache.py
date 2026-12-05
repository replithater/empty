#!/usr/bin/env python3
"""Compile and run the unified BlockModelLighter position-cache regression."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = (
    ROOT / "engine" / "BlockModelLighterPositionCache.java",
    ROOT / "engine" / "BlockModelLighterPositionCacheTest.java",
)

with tempfile.TemporaryDirectory(prefix="block-model-lighter-position-cache-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.minecraft.client.renderer.block.BlockModelLighterPositionCacheTest"],
        check=True,
    )
