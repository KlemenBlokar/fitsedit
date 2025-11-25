from __future__ import annotations

import json
from pathlib import Path
from typing import List

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStyledItemDelegate,
    QTextEdit,
    QTableView,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QComboBox,
)

from . import core
from .models import ColumnSpec, HeaderSortFilterProxyModel, HeaderTableModel, default_tag_columns


class MultiRowEditDelegate(QStyledItemDelegate):
    """If multiple rows are selected, apply the edited value to all of them for the same column."""

    def setModelData(self, editor, model, index):  # noqa: D401, N802
        super().setModelData(editor, model, index)
        view = self.parent()
        if not isinstance(view, QTableView):
            return
        selected_rows = [idx.row() for idx in view.selectionModel().selectedRows()]
        if len(selected_rows) <= 1:
            return

        value = getattr(editor, "text", lambda: index.data(Qt.EditRole))()
        for row in selected_rows:
            if row == index.row():
                continue
            target = model.index(row, index.column())
            model.setData(target, value, Qt.EditRole)


class ColumnDialog(QDialog):
    """Dialog to set tag columns via checkbox list of discovered keywords."""

    def __init__(self, parent: QWidget | None, current: List[ColumnSpec], available: list[str]):
        super().__init__(parent)
        self.setWindowTitle("Configure Columns")

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select keywords to show as columns"))
        self.list_widget = QListWidget(self)
        current_keys = {c.normalized_key() for c in current}
        all_keys = sorted(set(key.upper() for key in available) | current_keys)
        for key in all_keys:
            item = QListWidgetItem(key, self.list_widget)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if key.upper() in current_keys else Qt.Unchecked)
        layout.addWidget(self.list_widget)

        layout.addWidget(QLabel("Add keywords (comma-separated)"))
        self.extra_edit = QLineEdit(self)
        layout.addWidget(self.extra_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def columns(self) -> List[ColumnSpec]:
        cols: List[str] = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.checkState() == Qt.Checked:
                key = item.text().strip().upper()
                cols.append(key)

        extra_raw = [part.strip().upper() for part in self.extra_edit.text().split(",") if part.strip()]
        cols.extend(extra_raw)

        seen = set()
        unique_cols = []
        for key in cols:
            if key in seen:
                continue
            seen.add(key)
            unique_cols.append(ColumnSpec(key=key, label=key))
        return unique_cols


class BulkEditDialog(QDialog):
    """Dialog to set or delete header keys for all selected rows (supports multiple lines)."""

    def __init__(self, parent: QWidget | None):
        super().__init__(parent)
        self.setWindowTitle("Bulk Edit")
        layout = QVBoxLayout(self)

        hint = QLabel("Enter one edit per line:\n"
                      "KEY=VALUE to set\n"
                      "KEY= (empty value) to delete\n"
                      "Example:\nOBSERVER=Alex\nFILTER=R\nTARGET=")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.text = QTextEdit(self)
        layout.addWidget(self.text)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def operations(self) -> list[core.EditOperation]:
        ops: list[core.EditOperation] = []
        for line in self.text.toPlainText().splitlines():
            if not line.strip():
                continue
            if "=" in line:
                key, value = line.split("=", 1)
            else:
                key, value = line, ""
            key = key.strip()
            if not key:
                continue
            value = value.strip()
            if value == "":
                ops.append(core.EditOperation(key=key, action="delete"))
            else:
                ops.append(core.EditOperation(key=key, value=value, action="set"))
        return ops


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FITS Tag Editor")
        self.resize(900, 600)
        self.quarantine_dir: Path | None = None

        self.model = HeaderTableModel(tag_columns=default_tag_columns())
        self.proxy = HeaderSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(True)

        self.table = QTableView(self)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.MultiSelection)
        self.table.setItemDelegate(MultiRowEditDelegate(self.table))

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

        dir_btn = QPushButton("Add folder…", self)
        dir_btn.clicked.connect(self.load_directory)
        bar.addWidget(dir_btn)

        quarantine_btn = QPushButton("Set quarantine…", self)
        quarantine_btn.clicked.connect(self.set_quarantine_dir)
        bar.addWidget(quarantine_btn)

        move_btn = QPushButton("Send to quarantine", self)
        move_btn.clicked.connect(self.move_to_quarantine)
        bar.addWidget(move_btn)

        cols_btn = QPushButton("Columns…", self)
        cols_btn.clicked.connect(self.configure_columns)
        bar.addWidget(cols_btn)

        bulk_btn = QPushButton("Bulk edit…", self)
        bulk_btn.clicked.connect(self.bulk_edit_selection)
        bar.addWidget(bulk_btn)

        save_btn = QPushButton("Save dirty", self)
        save_btn.clicked.connect(self.save_dirty)
        bar.addWidget(save_btn)

        QShortcut(QKeySequence("Ctrl+Shift+Q"), self, activated=self.move_to_quarantine)

    # Actions -------------------------------------------------------------
    def _load_paths(self, paths: List[Path]) -> None:
        if not paths:
            return
        existing_rows = self.model.rows()
        existing_keys = {(r.path.resolve(), r.hdu_index) for r in existing_rows}
        new_paths = [Path(p) for p in paths if (Path(p).resolve(), 0) not in existing_keys]
        if not new_paths:
            return
        headers = core.load_many(new_paths)
        self.model.set_rows(existing_rows + headers)

    def load_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Select FITS files", "", "FITS files (*.fits *.fts)")
        self._load_paths([Path(p) for p in paths])

    def load_directory(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select directory with FITS files")
        if not directory:
            return
        dir_path = Path(directory)
        fits_paths = list(dir_path.glob("*.fits")) + list(dir_path.glob("*.fts"))
        self._load_paths(fits_paths)

    def configure_columns(self) -> None:
        keywords = self.model.available_keywords()
        dialog = ColumnDialog(self, self.model.tag_columns(), keywords)
        if dialog.exec() == QDialog.Accepted:
            self.model.set_tag_columns(dialog.columns())

    def _selected_row_indices(self) -> List[int]:
        selection = self.table.selectionModel().selectedRows()
        return [self.proxy.mapToSource(idx).row() for idx in selection]

    def bulk_edit_selection(self) -> None:
        dialog = BulkEditDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        ops = dialog.operations()
        if not ops:
            QMessageBox.warning(self, "Bulk edit", "No edits provided.")
            return
        indices = self._selected_row_indices()
        self.model.apply_bulk(ops, selection=indices or None)

    def save_dirty(self) -> None:
        rows = self.model.rows()
        updated = core.write_headers(rows, backup=True)
        errors = [r.error for r in updated if r.error]
        self.model.set_rows(updated)
        if errors:
            QMessageBox.critical(self, "Save", f"Errors while saving:\n{json.dumps(errors, indent=2)}")
        else:
            QMessageBox.information(self, "Save", "Saved dirty headers (backups created).")

    def set_quarantine_dir(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select quarantine directory")
        if directory:
            self.quarantine_dir = Path(directory)
            QMessageBox.information(self, "Quarantine", f"Quarantine directory set to:\n{directory}")

    def move_to_quarantine(self) -> None:
        indices = self._selected_row_indices()
        if not indices:
            QMessageBox.information(self, "Quarantine", "No rows selected.")
            return
        if not self.quarantine_dir:
            QMessageBox.warning(self, "Quarantine", "Set a quarantine directory first.")
            return

        rows = [self.model.rows()[i] for i in indices]
        moved, failures = core.move_rows_to_quarantine(rows, self.quarantine_dir)

        if moved:
            self.model.remove_indices(indices)
            QMessageBox.information(self, "Quarantine", f"Moved {len(moved)} file(s) to {self.quarantine_dir}")
        if failures:
            errors = "\n".join(f"{p}: {err}" for p, err in failures)
            QMessageBox.critical(self, "Quarantine", f"Failed to move some files:\n{errors}")


def main() -> None:
    app = QApplication([])
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
