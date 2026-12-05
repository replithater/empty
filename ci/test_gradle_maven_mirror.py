#!/usr/bin/env python3
"""Guard the CI-only Gradle mirror routing and its real-wrapper smoke test."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
init_script = ROOT / "ci/gradle/maven-central-mirror.init.gradle"
workflow = ROOT / ".github/workflows/v37-qualification.yml"

source = init_script.read_text()
yaml = workflow.read_text()

required_script_markers = (
    "https://maven-central.storage-download.googleapis.com/maven2/",
    "repositories.addFirst(mirror)",
    "gradle.beforeSettings",
    "gradle.settingsEvaluated",
    "gradle.beforeProject",
    "gradle.afterProject",
    'settings.pluginManagement.repositories',
    'repositories.gradlePluginPortal()',
    'Gradle Central Plugin Repository',
    'settings.dependencyResolutionManagement.repositories',
    'project.buildscript.repositories',
    'project.repositories',
)
for marker in required_script_markers:
    if marker not in source:
        raise SystemExit(f"Gradle mirror init script is missing {marker!r}")

if "repositories.clear()" in source or "repositories.removeAll" in source:
    raise SystemExit("mirror init script must preserve existing repositories as fallbacks")

required_workflow_markers = (
    'ci/gradle/**',
    'ci/gradle/maven-central-mirror.init.gradle',
    '00-ci-maven-central-mirror.init.gradle',
    'Smoke test CI Gradle Maven Central mirror',
    'verifyMirrorOrder',
    '[ci-maven-mirror-smoke] firstProjectRepository=GoogleMavenCentralMirror',
)
for marker in required_workflow_markers:
    if marker not in yaml:
        raise SystemExit(f"qualification workflow is missing {marker!r}")

print("GradleMirrorInitTest PASS gcsFirst=true pluginPortalFallbackPreserved=true settingsAndProjectScopes=true")
