from pathlib import Path

import pytest
from astropy.io import fits

from fitsedit import core


def make_fits(tmp_path: Path) -> Path:
    path = tmp_path / "sample.fits"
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

