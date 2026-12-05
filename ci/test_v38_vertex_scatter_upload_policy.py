#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
POLICY = ROOT / "engine" / "VertexScatterUploadPolicy.java"
TEST = ROOT / "engine" / "VertexScatterUploadPolicyTest.java"

with tempfile.TemporaryDirectory(prefix="vertex-scatter-upload-policy-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(POLICY), str(TEST)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.minecraft.client.renderer.VertexScatterUploadPolicyTest"],
        check=True,
    )
