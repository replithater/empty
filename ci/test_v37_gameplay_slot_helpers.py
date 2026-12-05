#!/usr/bin/env python3
"""Prevent async declarations on inventory slot finders used synchronously."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / "v37-gameplay-inventory.mjs").read_text()

for name in ("findSlot", "findEmptySlot"):
    declaration = re.compile(r"(?m)^function " + re.escape(name) + r"\(")
    async_declaration = re.compile(r"(?m)^async function " + re.escape(name) + r"\(")
    assert declaration.search(SOURCE), name + " must be a synchronous function"
    assert not async_declaration.search(SOURCE), name + " must not return a Promise"
    start = declaration.search(SOURCE).start()
    next_function = re.search(r"(?m)^(?:async )?function ", SOURCE[start + 1:])
    end = start + 1 + next_function.start() if next_function else len(SOURCE)
    body = SOURCE[start:end]
    assert "await " not in body, name + " must remain a pure in-memory slot lookup"

assert "await findSlot(" not in SOURCE
assert "await findEmptySlot(" not in SOURCE
assert "source.index" in SOURCE
print("V37 gameplay slot helper regression PASS findSlotSync=true findEmptySlotSync=true")
