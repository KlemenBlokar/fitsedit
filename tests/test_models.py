import os
from pathlib import Path

import pytest
from astropy.io import fits

pyqt = pytest.importorskip("PySide6")
from PySide6.QtCore import QItemSelectionModel  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit, QTableView  # noqa: E402

from fitsedit import core, models  # noqa: E402
from fitsedit.app import MultiRowEditDelegate  # noqa: E402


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


def test_remove_indices():
    rows = [
        core.HeaderRow(path=Path("a.fits"), hdu_index=0, header=fits.Header({"OBSERVER": "Jane"})),
        core.HeaderRow(path=Path("b.fits"), hdu_index=0, header=fits.Header({"OBSERVER": "Bob"})),
    ]
    model = models.HeaderTableModel(rows=rows, tag_columns=[models.ColumnSpec("OBSERVER", "OBSERVER")])
    assert len(model.rows()) == 2
    model.remove_indices([0])
    assert len(model.rows()) == 1
    assert model.rows()[0].path.name == "b.fits"


def test_delegate_applies_to_selected_rows(app):  # noqa: ARG001
    rows = [
        core.HeaderRow(path=Path("a.fits"), hdu_index=0, header=fits.Header({"OBSERVER": "Jane"})),
        core.HeaderRow(path=Path("b.fits"), hdu_index=0, header=fits.Header({"OBSERVER": "Bob"})),
    ]
    model = models.HeaderTableModel(rows=rows, tag_columns=[models.ColumnSpec("OBSERVER", "OBSERVER")])
    proxy = models.HeaderSortFilterProxyModel()
    proxy.setSourceModel(model)

    view = QTableView()
    view.setModel(proxy)
    view.setSelectionBehavior(QTableView.SelectRows)
    view.setSelectionMode(QTableView.ExtendedSelection)
    delegate = MultiRowEditDelegate(view)
    view.setItemDelegate(delegate)

    sm = view.selectionModel()
    sm.select(proxy.index(0, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
    sm.select(proxy.index(1, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)

    idx_proxy = proxy.index(0, 3)
    editor = QLineEdit()
    editor.setText("Alex")
    delegate.setModelData(editor, proxy, idx_proxy)

    assert model.rows()[0].header["OBSERVER"] == "Alex"
    assert model.rows()[1].header["OBSERVER"] == "Alex"
