#!/usr/bin/env python3
"""Repair the inline EPK transport in a generated V37 standalone HTML.

TeaVMFetchJS chooses XMLHttpRequest when __eaglerAssetDownloadProgress is truthy.
Chromium cannot issue XHR requests for eagler-inline-payload:// URLs. This patch
keeps the progress callback internally while returning null to the native XHR
feature probe, causing TeaVMFetchJS to use the existing window.fetch shim.
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from pathlib import Path

FIRST_OLD = (
    b'  window.__eaglerInlinePayloadCacheBytes = 0;\n'
    b'\n'
    b'  window.fetch = function (input, init) {'
)
FIRST_NEW = (
    b'  window.__eaglerInlinePayloadCacheBytes = 0;\n'
    b'\n'
    b'  // Native XMLHttpRequest cannot access the private eager-inline-payload scheme.\n'
    b'  // Keep the shell progress callback privately, while making TeaVMFetchJS use\n'
    b'  // the fetch shim below for inline EPKs.\n'
    b'  var inlineAssetProgress = null;\n'
    b'  Object.defineProperty(window, "__eaglerAssetDownloadProgress", {\n'
    b'    configurable: true,\n'
    b'    get: function () { return null; },\n'
    b'    set: function (handler) {\n'
    b'      inlineAssetProgress = typeof handler === "function" ? handler : null;\n'
    b'    }\n'
    b'  });\n'
    b'\n'
    b'  window.fetch = function (input, init) {'
)
SECOND_OLD = (
    b'      return decodePayloadAsync(id).then(function (raw) {\n'
    b'        return new Response(raw, { status: 200, headers: { "Content-Type": "application/octet-stream" } });\n'
    b'      });'
)
SECOND_NEW = (
    b'      return decodePayloadAsync(id).then(function (raw) {\n'
    b'        window.__eaglerInlineEPKLoaded = window.__eaglerInlineEPKLoaded || Object.create(null);\n'
    b'        window.__eaglerInlineEPKLoaded[name] = raw.byteLength;\n'
    b'        if (inlineAssetProgress) {\n'
    b'          try { inlineAssetProgress(url, raw.byteLength); } catch (ex) {}\n'
    b'        }\n'
    b'        return new Response(raw, { status: 200, headers: { "Content-Type": "application/octet-stream" } });\n'
    b'      });'
)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch-v37-inline-epk.py <standalone-html>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.is_file():
        raise FileNotFoundError(path)

    original = path.read_bytes()
    if b"var inlineAssetProgress = null;" in original:
        if b"window.__eaglerInlineEPKLoaded[name] = raw.byteLength;" not in original:
            raise RuntimeError("HTML has a partial inline-EPK patch; refusing to continue")
        print("Inline EPK fetch patch already present.")
        print(f"HTML bytes: {len(original)}")
        print(f"HTML SHA-256: {hashlib.sha256(original).hexdigest()}")
        return 0

    first_count = original.count(FIRST_OLD)
    second_count = original.count(SECOND_OLD)
    if first_count != 1 or second_count != 1:
        raise RuntimeError(
            f"expected exactly one copy of each inline shim marker; "
            f"found first={first_count}, second={second_count}"
        )

    patched = original.replace(FIRST_OLD, FIRST_NEW, 1).replace(SECOND_OLD, SECOND_NEW, 1)
    if b"eagler-inline-payload://" not in patched:
        raise RuntimeError("patched document lost the inline payload scheme")
    if b"window.__eaglerInlineEPKLoaded[name] = raw.byteLength;" not in patched:
        raise RuntimeError("EPK success instrumentation was not inserted")

    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(patched)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise

    print("Applied browser-compatible inline EPK fetch patch.")
    print(f"Original HTML bytes: {len(original)}")
    print(f"Patched HTML bytes: {len(patched)}")
    print(f"Patched HTML SHA-256: {hashlib.sha256(patched).hexdigest()}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"inline EPK patch ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
