#!/usr/bin/env python3
"""Compile and run the center-section fluid lookup bounds regression."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = (
    ROOT / "engine" / "WorkerFluidLookupPolicy.java",
    ROOT / "engine" / "WorkerFluidLookupPolicyTest.java",
)

with tempfile.TemporaryDirectory(prefix="worker-fluid-lookup-policy-") as temp_dir:
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, *(str(path) for path in SOURCES)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "net.lax1dude.eaglercraft.v1_8.mesh.WorkerFluidLookupPolicyTest"],
        check=True,
    )
