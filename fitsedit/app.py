from __future__ import annotations

import json
from pathlib import Path
from typing import List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableView,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QComboBox,
)

from . import core
from .models import ColumnSpec, HeaderSortFilterProxyModel, HeaderTableModel, default_tag_columns


class ColumnDialog(QDialog):
    """Simple dialog to set tag columns as a comma-separated list."""

    def __init__(self, parent: QWidget | None, current: List[ColumnSpec]):
        super().__init__(parent)
        self.setWindowTitle("Configure Columns")

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Enter FITS keywords separated by commas"))
        self.edit = QLineEdit(self)
        self.edit.setText(", ".join(col.key for col in current))
        layout.addWidget(self.edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def columns(self) -> List[ColumnSpec]:
        raw = [part.strip().upper() for part in self.edit.text().split(",") if part.strip()]
        return [ColumnSpec(key=r, label=r) for r in raw]


class BulkEditDialog(QDialog):
    """Dialog to set or delete a header key for all selected rows."""

    def __init__(self, parent: QWidget | None):
        super().__init__(parent)
        self.setWindowTitle("Bulk Edit")
        layout = QFormLayout(self)

        self.key_edit = QLineEdit(self)
        self.value_edit = QLineEdit(self)
        self.action_box = QComboBox(self)
        self.action_box.addItems(["set", "delete"])

        layout.addRow("Key", self.key_edit)
        layout.addRow("Value (ignored for delete)", self.value_edit)
        layout.addRow("Action", self.action_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def operation(self) -> core.EditOperation | None:
        key = self.key_edit.text().strip()
        if not key:
            return None
        action = "delete" if self.action_box.currentText() == "delete" else "set"
        value = None if action == "delete" else self.value_edit.text()
        return core.EditOperation(key=key, value=value, action=action)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FITS Tag Editor")
        self.resize(900, 600)

        self.model = HeaderTableModel(tag_columns=default_tag_columns())
        self.proxy = HeaderSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(True)

        self.table = QTableView(self)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.ExtendedSelection)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.addWidget(self.table)
        self.setCentralWidget(central)

        self._setup_toolbar()

    # Toolbar wiring ------------------------------------------------------
    def _setup_toolbar(self) -> None:
        bar = QToolBar("Main", self)
        bar.setMovable(False)
        self.addToolBar(Qt.TopToolBarArea, bar)

        load_btn = QPushButton("Add FITS files…", self)
        load_btn.clicked.connect(self.load_files)
        bar.addWidget(load_btn)

        cols_btn = QPushButton("Columns…", self)
        cols_btn.clicked.connect(self.configure_columns)
        bar.addWidget(cols_btn)

        bulk_btn = QPushButton("Bulk edit…", self)
        bulk_btn.clicked.connect(self.bulk_edit_selection)
        bar.addWidget(bulk_btn)

        save_btn = QPushButton("Save dirty", self)
        save_btn.clicked.connect(self.save_dirty)
        bar.addWidget(save_btn)

    # Actions -------------------------------------------------------------
    def load_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Select FITS files", "", "FITS files (*.fits *.fts)")
        if not paths:
            return
        headers = core.load_many([Path(p) for p in paths])
        self.model.set_rows(headers)

    def configure_columns(self) -> None:
        dialog = ColumnDialog(self, self.model.tag_columns())
        if dialog.exec() == QDialog.Accepted:
            self.model.set_tag_columns(dialog.columns())

    def _selected_row_indices(self) -> List[int]:
        selection = self.table.selectionModel().selectedRows()
        return [self.proxy.mapToSource(idx).row() for idx in selection]

    def bulk_edit_selection(self) -> None:
        dialog = BulkEditDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        op = dialog.operation()
        if not op:
            QMessageBox.warning(self, "Bulk edit", "No key provided.")
            return
        indices = self._selected_row_indices()
        self.model.apply_bulk([op], selection=indices or None)

    def save_dirty(self) -> None:
        rows = self.model.rows()
        updated = core.write_headers(rows, backup=True)
        errors = [r.error for r in updated if r.error]
        self.model.set_rows(updated)
        if errors:
            QMessageBox.critical(self, "Save", f"Errors while saving:\n{json.dumps(errors, indent=2)}")
        else:
            QMessageBox.information(self, "Save", "Saved dirty headers (backups created).")


def main() -> None:
    app = QApplication([])
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()

