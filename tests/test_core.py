from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from fitsedit import core


def make_fits(tmp_path: Path) -> Path:
    path = tmp_path / "sample.fits"
    path.parent.mkdir(parents=True, exist_ok=True)
    hdu = fits.PrimaryHDU()
    hdu.header["OBSERVER"] = "Jane"
    hdu.header["FILTER"] = "R"
    hdu.writeto(path)
    return path


def test_load_and_apply_edits(tmp_path: Path):
    path = make_fits(tmp_path)
    rows = core.load_many([path])
    assert rows[0].header["OBSERVER"] == "Jane"

    edits = [core.EditOperation(key="OBSERVER", value="Alex"), core.EditOperation(key="NEWKEY", value=42)]
    updated = core.apply_bulk_edits(rows, edits)
    assert updated[0].dirty is True
    assert updated[0].header["OBSERVER"] == "Alex"
    assert updated[0].header["NEWKEY"] == 42


def test_delete_and_write_back(tmp_path: Path):
    path = make_fits(tmp_path)
    rows = core.load_many([path])
    edits = [core.EditOperation(key="FILTER", action="delete")]
    updated = core.apply_bulk_edits(rows, edits)
    saved = core.write_headers(updated, backup=True)

    assert (tmp_path / "sample.fits.bak").exists()
    with fits.open(path) as hdul:
        assert "FILTER" not in hdul[0].header

    assert saved[0].dirty is False
    assert saved[0].error is None


def test_move_rows_to_quarantine(tmp_path: Path):
    path1 = make_fits(tmp_path / "a")
    path2 = make_fits(tmp_path / "b")
    rows = core.load_many([path1, path2])

    dest = tmp_path / "quarantine"
    moved, failures = core.move_rows_to_quarantine(rows, dest)
    assert not failures
    assert len(moved) == 2
    assert all(p.parent == dest for p in moved)
    assert not path1.exists() and not path2.exists()


def test_preserve_unsigned_scaling_keywords(tmp_path: Path):
    data_path = tmp_path / "u16.fits"
    data = np.array([[0, 1], [2, 3]], dtype=np.uint16)
    fits.PrimaryHDU(data=data).writeto(data_path)

    rows = core.load_many([data_path])
    edits = [core.EditOperation(key="OBSERVER", value="Alex")]
    updated = core.apply_bulk_edits(rows, edits)
    saved = core.write_headers(updated, backup=False)

    assert saved[0].error is None
    with fits.open(data_path) as hdul:
        hdr = hdul[0].header
        assert hdr.get("BZERO") == 32768
        assert hdr.get("BSCALE") == 1
        data = hdul[0].data
        assert data.min() == 0 and data.max() == 3
