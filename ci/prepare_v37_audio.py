#!/usr/bin/env python3
"""Fetch exact Minecraft 26.2 audio objects and stage reproducible EPK inputs.

Every OGG is selected from Mojang asset index 32 and checked against the
index's byte length and SHA-1 before it enters the build tree. No re-encoding
or transcoding is performed.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ASSET_INDEX_SHA1 = "49da57a9512de46382d2fe4b68af047fea7a16f9"
ASSET_INDEX_URL = (
    "https://piston-meta.mojang.com/v1/packages/"
    f"{ASSET_INDEX_SHA1}/32.json"
)
OBJECT_BASE_URL = "https://resources.download.minecraft.net"
USER_AGENT = "Eaglercraft-26.2-V37-CI-Audio-Builder/1.0"
WEB_UNREACHABLE = (
    "assets/minecraft/textures/gui/sprites/icon/new_realm.png",
    "assets/minecraft/textures/gui/sprites/realm_status/closed.png",
    "assets/minecraft/textures/gui/sprites/realm_status/expired.png",
    "assets/minecraft/textures/gui/sprites/realm_status/expires_soon.png",
    "assets/minecraft/textures/gui/sprites/realm_status/expires_soon.png.mcmeta",
    "assets/minecraft/textures/gui/sprites/realm_status/open.png",
)


def request_bytes(url: str, expected_size: int | None = None) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, 5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as response:
                data = response.read()
            if expected_size is not None and len(data) != expected_size:
                raise ValueError(
                    f"size mismatch for {url}: got {len(data)}, expected {expected_size}"
                )
            return data
        except (OSError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_error = exc
            if attempt < 4:
                time.sleep(attempt * 1.5)
    raise RuntimeError(f"failed to fetch {url} after 4 attempts: {last_error}")


def sha1_hex(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()

    project = args.project.resolve()
    resource_root = project / "game" / "src" / "main" / "resources"
    stage_root = project / ".ci-audio"
    sound_stage = stage_root / "sounds"
    music_stage = stage_root / "music"
    cache_root = stage_root / "object-cache"

    if not resource_root.is_dir():
        raise RuntimeError(f"source resource root is missing: {resource_root}")
    if not 1 <= args.workers <= 32:
        raise ValueError("--workers must be between 1 and 32")

    print(f"[audio] fetching official asset index 32: {ASSET_INDEX_URL}", flush=True)
    index_bytes = request_bytes(ASSET_INDEX_URL)
    index_sha1 = sha1_hex(index_bytes)
    if index_sha1 != ASSET_INDEX_SHA1:
        raise RuntimeError(
            f"asset index SHA-1 mismatch: got {index_sha1}, expected {ASSET_INDEX_SHA1}"
        )
    index = json.loads(index_bytes)
    objects = index.get("objects")
    if not isinstance(objects, dict):
        raise RuntimeError("asset index has no valid objects map")

    selected: list[tuple[str, str, int, str]] = []
    for name, meta in sorted(objects.items()):
        if not name.startswith("minecraft/sounds/") or not name.endswith(".ogg"):
            continue
        if not isinstance(meta, dict):
            raise RuntimeError(f"invalid asset metadata for {name}")
        digest = str(meta.get("hash", "")).lower()
        size = meta.get("size")
        if len(digest) != 40 or any(c not in "0123456789abcdef" for c in digest):
            raise RuntimeError(f"invalid SHA-1 for {name}: {digest!r}")
        if not isinstance(size, int) or size < 0:
            raise RuntimeError(f"invalid size for {name}: {size!r}")
        category = "music" if (
            name.startswith("minecraft/sounds/music/")
            or name.startswith("minecraft/sounds/records/")
        ) else "sounds"
        selected.append((name, digest, size, category))

    sound_items = [item for item in selected if item[3] == "sounds"]
    music_items = [item for item in selected if item[3] == "music"]
    if not sound_items or not music_items:
        raise RuntimeError(
            f"asset index audio split unexpected: sounds={len(sound_items)}, music={len(music_items)}"
        )

    unique: dict[str, int] = {}
    for _, digest, size, _ in selected:
        previous = unique.setdefault(digest, size)
        if previous != size:
            raise RuntimeError(f"asset index assigns conflicting sizes to {digest}")

    cache_root.mkdir(parents=True, exist_ok=True)

    def fetch_object(entry: tuple[str, int]) -> tuple[str, int]:
        digest, expected_size = entry
        cached = cache_root / digest[:2] / digest
        cached.parent.mkdir(parents=True, exist_ok=True)
        if cached.is_file():
            data = cached.read_bytes()
            if len(data) == expected_size and sha1_hex(data) == digest:
                return digest, len(data)
            cached.unlink()
        url = f"{OBJECT_BASE_URL}/{digest[:2]}/{digest}"
        data = request_bytes(url, expected_size)
        actual = sha1_hex(data)
        if actual != digest:
            raise RuntimeError(f"SHA-1 mismatch for object {digest}: got {actual}")
        cached.write_bytes(data)
        return digest, len(data)

    print(
        f"[audio] {len(selected)} OGG paths, {len(unique)} unique objects; "
        f"{len(sound_items)} sound-effect paths, {len(music_items)} music/record paths",
        flush=True,
    )
    total = len(unique)
    completed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(fetch_object, item) for item in sorted(unique.items())]
        for future in concurrent.futures.as_completed(futures):
            future.result()
            completed += 1
            if completed % 100 == 0 or completed == total:
                print(f"[audio] verified official objects: {completed}/{total}", flush=True)

    for stage in (sound_stage, music_stage):
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        # EPKPackagerMain requires these six known web-unreachable resource paths
        # to exist, then excludes all six from the generated EPK.
        for rel in WEB_UNREACHABLE:
            src = resource_root / rel
            if not src.is_file():
                raise RuntimeError(f"required packager guard asset missing: {src}")
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)

    for name, digest, _, category in selected:
        cache = cache_root / digest[:2] / digest
        dest = (sound_stage if category == "sounds" else music_stage) / "assets" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cache, dest)

    def stage_stats(stage: Path) -> tuple[int, int]:
        files = [p for p in stage.rglob("*") if p.is_file() and p.suffix == ".ogg"]
        return len(files), sum(p.stat().st_size for p in files)

    sound_count, sound_bytes = stage_stats(sound_stage)
    music_count, music_bytes = stage_stats(music_stage)
    if sound_count != len(sound_items) or music_count != len(music_items):
        raise RuntimeError("staged audio path count does not match the pinned asset index")

    manifest_lines = [
        f"{name}\t{digest}\t{size}\t{category}"
        for name, digest, size, category in sorted(selected)
    ]
    manifest = ("\n".join(manifest_lines) + "\n").encode("utf-8")
    manifest_sha256 = hashlib.sha256(manifest).hexdigest()
    (args.report.parent / "official-audio-object-manifest.tsv").write_bytes(manifest)

    report = {
        "minecraft_version": "26.2",
        "asset_index_id": 32,
        "asset_index_sha1": index_sha1,
        "object_base_url": OBJECT_BASE_URL,
        "downloaded_unique_objects": len(unique),
        "ogg_paths": len(selected),
        "sounds_epk_input": {"files": sound_count, "bytes": sound_bytes},
        "music_epk_input": {"files": music_count, "bytes": music_bytes},
        "object_manifest_sha256": manifest_sha256,
        "transcoding": "none; original SHA-1-verified Mojang OGG objects copied verbatim",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[audio] ERROR: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
