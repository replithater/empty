#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine/state-id-test-stubs/net/minecraft/world/level/block/state/BlockState.java",
    ROOT / "engine/state-id-test-stubs/net/minecraft/world/level/block/Block.java",
    ROOT / "engine/BlockStateIdRunCacheTest.java",
]

with tempfile.TemporaryDirectory(prefix="block-state-id-run-cache-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "BlockStateIdRunCacheTest"], check=True)
