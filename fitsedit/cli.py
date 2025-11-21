from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from . import core


def load_spec(path: Path) -> Dict[str, Any]:
    raw = path.read_text()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:
            import yaml  # type: ignore
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(f"Failed to parse spec as JSON and no YAML available: {exc}")
        return yaml.safe_load(raw)


def parse_operations(spec: Dict[str, Any]) -> List[core.EditOperation]:
    edits = []
    for entry in spec.get("edits", []):
        edits.append(
            core.EditOperation(
                key=entry["key"],
                value=entry.get("value"),
                comment=entry.get("comment"),
                action=entry.get("action", "set"),
            )
        )
    return edits


def run_batch(spec_path: Path) -> int:
    spec = load_spec(spec_path)
    files = [Path(p) for p in spec.get("files", [])]
    if not files:
        print("No files specified in spec.")
        return 1

    operations = parse_operations(spec)
    if not operations:
        print("No edits specified in spec.")
        return 1

    hdu_index = int(spec.get("hdu_index", 0))
    headers = core.load_many(files, hdu_index=hdu_index)
    updated = core.apply_bulk_edits(headers, operations)
    saved = core.write_headers(updated, backup=bool(spec.get("backup", True)))

    errors = [row.error for row in saved if row.error]
    if errors:
        print(f"Completed with errors: {errors}")
        return 2

    print(f"Applied {len(operations)} edits to {len(saved)} files (HDU {hdu_index}).")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch apply FITS tag edits.")
    parser.add_argument("spec", type=Path, help="Path to JSON or YAML spec file.")
    args = parser.parse_args()
    raise SystemExit(run_batch(args.spec))


if __name__ == "__main__":
    main()

