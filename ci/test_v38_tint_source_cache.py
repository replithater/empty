#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine" / "tint-test-stubs/net/minecraft/world/level/ColorResolver.java",
    ROOT / "engine" / "tint-test-stubs/net/minecraft/world/level/block/state/BlockState.java",
    ROOT / "engine" / "tint-test-stubs/net/minecraft/client/color/block/BlockTintSource.java",
    ROOT / "engine" / "TintSourceMetadataCache.java",
    ROOT / "engine" / "TintSourceMetadataCacheTest.java",
    ROOT / "engine" / "TintSourceIdentityCacheTest.java",
]

with tempfile.TemporaryDirectory(prefix="tint-source-cache-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    classpath = temp_dir
    subprocess.run(
        ["java", "-cp", classpath,
         "net.lax1dude.eaglercraft.v1_8.mesh.TintSourceMetadataCacheTest"],
        check=True,
    )
    subprocess.run(["java", "-cp", classpath, "TintSourceIdentityCacheTest"], check=True)
