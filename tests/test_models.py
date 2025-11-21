import os
from pathlib import Path

import pytest
from astropy.io import fits

pyqt = pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from fitsedit import core, models  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _force_offscreen():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def test_model_roundtrip_edit(app):  # noqa: ARG001
    row = core.HeaderRow(path=Path(pyqt.QtCore.QDir.tempPath()), hdu_index=0, header=fits.Header({"OBSERVER": "Jane"}))
    model = models.HeaderTableModel(rows=[row], tag_columns=[models.ColumnSpec("OBSERVER", "OBSERVER")])

    idx = model.index(0, 3)  # file, hdu, status, observer
    assert idx.data() == "Jane"

    model.setData(idx, "Alex")
    assert model.rows()[0].header["OBSERVER"] == "Alex"
