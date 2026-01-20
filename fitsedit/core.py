from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, List, Literal
import shutil
import itertools

from astropy.io import fits


@dataclass
class HeaderRow:
    """Represents one FITS file + HDU header in memory."""

    path: Path
    hdu_index: int
    header: fits.Header
    dirty: bool = False
    error: str | None = None

    def clone(self) -> "HeaderRow":
        return HeaderRow(
            path=self.path,
            hdu_index=self.hdu_index,
            header=self.header.copy(strip=False),
            dirty=self.dirty,
            error=self.error,
        )


@dataclass
class EditOperation:
    """Single edit operation applied across headers."""

    key: str
    value: Any | None = None
    comment: str | None = None
    action: Literal["set", "delete"] = "set"

    def normalized_key(self) -> str:
        return self.key.strip().upper()


def load_header(path: Path, hdu_index: int = 0, preserve_comments: bool = True) -> HeaderRow:
    """Load header for a path and hdu_index."""
    try:
        with fits.open(path, mode="readonly") as hdul:
            header = hdul[hdu_index].header.copy(strip=not preserve_comments)
        return HeaderRow(path=Path(path), hdu_index=hdu_index, header=header)
    except Exception as exc:  # noqa: BLE001
        return HeaderRow(path=Path(path), hdu_index=hdu_index, header=fits.Header(), error=str(exc))


def load_many(paths: Iterable[Path], hdu_index: int = 0) -> List[HeaderRow]:
    """Load multiple headers."""
    return [load_header(Path(p), hdu_index=hdu_index) for p in paths]


def _apply_set(header: fits.Header, key: str, value: Any, comment: str | None) -> None:
    if value is None:
        header[key] = (None, comment)
        return

    if isinstance(value, str):
        value = value.strip()

    existing_comment = header.comments[key] if key in header.comments else None
    header[key] = (value, comment if comment is not None else existing_comment)


def apply_bulk_edits(rows: Iterable[HeaderRow], operations: Iterable[EditOperation]) -> List[HeaderRow]:
    """Apply edit operations to headers, returning new rows with dirty flags set when changed."""
    updated: List[HeaderRow] = []
    for row in rows:
        new_row = row.clone()
        if new_row.error:
            updated.append(new_row)
            continue

        for op in operations:
            key = op.normalized_key()
            if op.action == "delete":
                if key in new_row.header:
                    del new_row.header[key]
                    new_row.dirty = True
                continue

            before = new_row.header.get(key)
            _apply_set(new_row.header, key, op.value, op.comment)
            after = new_row.header.get(key)
            if before != after:
                new_row.dirty = True

        updated.append(new_row)
    return updated


def write_headers(rows: Iterable[HeaderRow], backup: bool = True) -> List[HeaderRow]:
    """Persist headers back to disk for rows marked dirty. Returns rows with updated error field on failure."""
    result: List[HeaderRow] = []
    for row in rows:
        if not row.dirty:
            result.append(row)
            continue

        try:
            if backup:
                backup_path = row.path.with_suffix(row.path.suffix + ".bak")
                shutil.copy2(row.path, backup_path)

            with fits.open(row.path, mode="update") as hdul:
                # Use strip=False so astropy keeps reserved keywords (e.g., BZERO/BSCALE) when copying.
                hdul[row.hdu_index].header.clear()
                hdul[row.hdu_index].header.extend(row.header, strip=False)
                hdul.flush()
            result.append(HeaderRow(path=row.path, hdu_index=row.hdu_index, header=row.header, dirty=False))
        except Exception as exc:  # noqa: BLE001
            result.append(HeaderRow(path=row.path, hdu_index=row.hdu_index, header=row.header, dirty=True, error=str(exc)))
    return result


def header_value(header: fits.Header, key: str) -> Any:
    """Return header value or empty string for missing keys (safe for UI display)."""
    return header.get(key, "")


def _unique_path(dest_dir: Path, name: str) -> Path:
    candidate = dest_dir / name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for i in itertools.count(1):
        alt = dest_dir / f"{stem}_{i}{suffix}"
        if not alt.exists():
            return alt


def move_rows_to_quarantine(rows: Iterable[HeaderRow], dest_dir: Path) -> tuple[list[Path], list[tuple[Path, str]]]:
    """Move backing files for rows into dest_dir, returning (moved_paths, failures)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    moved: list[Path] = []
    failures: list[tuple[Path, str]] = []
    for row in rows:
        try:
            target = _unique_path(dest_dir, row.path.name)
            shutil.move(str(row.path), str(target))
            moved.append(target)
        except Exception as exc:  # noqa: BLE001
            failures.append((row.path, str(exc)))
    return moved, failures
