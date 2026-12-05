#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = [
    ROOT / "engine" / "StagedUploadQueueWalkPolicy.java",
    ROOT / "engine" / "StagedUploadQueueWalkPolicyTest.java",
]

with tempfile.TemporaryDirectory(prefix="staged-upload-queue-walk-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(p) for p in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "com.mojang.blaze3d.vertex.StagedUploadQueueWalkPolicyTest"],
        check=True,
    )
