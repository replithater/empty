#!/usr/bin/env python3
"""Compile and run the V38 worker-result fairness policy regression."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "ci/engine/WorkerResultInstallPolicy.java"
TEST = ROOT / "ci/engine/WorkerResultInstallPolicyTest.java"

if not SOURCE.is_file() or not TEST.is_file():
    raise SystemExit("V38 worker-result policy source/test files are missing")

with tempfile.TemporaryDirectory(prefix="worker-result-policy-") as temp_dir:
    subprocess.run(["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
                    str(SOURCE), str(TEST)], check=True)
    subprocess.run(["java", "-cp", temp_dir,
                    "net.minecraft.client.renderer.chunk.WorkerResultInstallPolicyTest"], check=True)
