#!/usr/bin/env python3
"""Pure-Python GNU gettext .po -> .mo compiler (no external msgfmt required)."""

from __future__ import annotations

import ast
import struct
import sys
from pathlib import Path


def parse_po(po_path: Path) -> dict[str, str]:
    """Parse a standard UTF-8 .po file into a {msgid: msgstr} mapping."""
    catalog: dict[str, str] = {}
    section: str | None = None
    cur_id: list[str] = []
    cur_str: list[str] = []

    def flush() -> None:
        nonlocal cur_id, cur_str
        if cur_id or cur_str:
            key = "".join(cur_id)
            val = "".join(cur_str)
            if val:
                catalog[key] = val
        cur_id = []
        cur_str = []

    for raw_line in po_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("msgid "):
            flush()
            section = "id"
            cur_id.append(ast.literal_eval(line[6:].strip()))
        elif line.startswith("msgstr "):
            section = "str"
            cur_str.append(ast.literal_eval(line[7:].strip()))
        elif line.startswith('"') and section == "id":
            cur_id.append(ast.literal_eval(line))
        elif line.startswith('"') and section == "str":
            cur_str.append(ast.literal_eval(line))

    flush()
    return catalog


def write_mo(catalog: dict[str, str], mo_path: Path) -> None:
    """Write a binary little-endian GNU gettext .mo file."""
    items = sorted(
        ((k.encode("utf-8"), v.encode("utf-8")) for k, v in catalog.items()),
        key=lambda pair: pair[0],
    )
    count = len(items)
    header_size = 7 * 4
    orig_table_offset = header_size
    trans_table_offset = orig_table_offset + count * 8
    strings_offset = trans_table_offset + count * 8

    orig_entries: list[tuple[int, int]] = []
    trans_entries: list[tuple[int, int]] = []
    blob = bytearray()

    for orig_b, _trans_b in items:
        orig_entries.append((len(orig_b), strings_offset + len(blob)))
        blob.extend(orig_b)
        blob.append(0)

    for _orig_b, trans_b in items:
        trans_entries.append((len(trans_b), strings_offset + len(blob)))
        blob.extend(trans_b)
        blob.append(0)

    out = bytearray()
    out.extend(
        struct.pack(
            "<Iiiiiii",
            0x950412DE,  # GNU gettext MO magic
            0,  # format revision
            count,
            orig_table_offset,
            trans_table_offset,
            0,  # hash table size
            0,  # hash table offset
        )
    )
    for length, offset in orig_entries:
        out.extend(struct.pack("<ii", length, offset))
    for length, offset in trans_entries:
        out.extend(struct.pack("<ii", length, offset))
    out.extend(blob)

    mo_path.parent.mkdir(parents=True, exist_ok=True)
    mo_path.write_bytes(bytes(out))


def compile_all(repo_root: Path, out_locale_dir: Path) -> int:
    po_dir = repo_root / "po"
    compiled = 0
    for po_file in sorted(po_dir.glob("*.po")):
        lang = po_file.stem
        catalog = parse_po(po_file)
        mo_path = out_locale_dir / lang / "LC_MESSAGES" / "aexpack.mo"
        write_mo(catalog, mo_path)
        print(f"Compiled {po_file.name} -> {mo_path} ({len(catalog)} entries)")
        compiled += 1
    return compiled


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (repo_root / "po" / "locale")
    count = compile_all(repo_root, out_dir)
    return 0 if count > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
