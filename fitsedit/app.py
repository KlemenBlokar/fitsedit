from __future__ import annotations

import json
from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, QModelIndex, QItemSelectionModel
from PySide6.QtGui import QKeySequence, QShortcut, QImage, QPixmap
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
    QSizePolicy,
    QStyledItemDelegate,
    QSlider,
    QTextEdit,
    QTableView,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QComboBox,
)
from astropy.io import fits

from . import core
from .models import ColumnSpec, HeaderSortFilterProxyModel, HeaderTableModel, default_tag_columns


def load_preview_array(path: Path, hdu_index: int = 0):
    """Load image data for preview, retrying without memmap when scaling keywords block mmap."""
    try:
        import numpy as np
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Numpy unavailable: {exc}") from exc

    last_error: Exception | None = None
    for memmap in (True, False):
        try:
            with fits.open(path, memmap=memmap) as hdul:
                data = hdul[hdu_index].data
                if data is None:
                    return None
                return np.array(data, copy=True)
        except ValueError as exc:
            last_error = exc
            msg = str(exc).lower()
            if memmap and ("memmap" in msg or "memory-mapped" in msg):
                continue
            raise
    if last_error:
        raise last_error
    return None


def stretch_to_uint8(arr, clip_percentiles: tuple[float, float] = (1.0, 99.0), gamma: float = 1.0):
    """Normalize array to 0-255 uint8 with percentile clipping and gamma."""
    import numpy as np

    data = np.asarray(arr)
    if data.ndim != 2:
        raise ValueError("stretch_to_uint8 expects 2D array")

    finite = np.isfinite(data)
    if not finite.any():
        return np.zeros_like(data, dtype="uint8")

    finite_vals = data[finite]
    lo, hi = np.percentile(finite_vals, clip_percentiles)
    if hi <= lo:
        return np.zeros_like(data, dtype="uint8")

    norm = (data - lo) / (hi - lo)
    norm = np.clip(norm, 0, 1)
    if gamma > 0 and gamma != 1.0:
        norm = np.power(norm, 1.0 / gamma)
    return (norm * 255).astype("uint8")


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


class PreviewWidget(QWidget):
    """Simple image preview for the currently selected FITS file."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._current_array = None

        layout = QVBoxLayout(self)
        self.label = QLabel("No preview")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.label)

        controls = QHBoxLayout()
        self.gamma_slider = QSlider(Qt.Horizontal, self)
        self.gamma_slider.setRange(20, 300)  # 0.2x .. 3.0x
        self.gamma_slider.setValue(100)
        self.gamma_slider.valueChanged.connect(self._render_cached)
        controls.addWidget(QLabel("Gamma"))
        controls.addWidget(self.gamma_slider)
        self.gamma_value_label = QLabel("1.0")
        controls.addWidget(self.gamma_value_label)
        layout.addLayout(controls)

    def show_message(self, text: str) -> None:
        self.label.setText(text)
        self.label.setPixmap(QPixmap())
        self._current_array = None

    def show_fits(self, path: Path, hdu_index: int = 0) -> None:
        try:
            arr = load_preview_array(path, hdu_index=hdu_index)
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Failed to load preview:\n{exc}")
            return

        if arr is None:
            self.show_message("No image data in HDU")
            return

        if arr.ndim > 2:
            arr = arr[0]
        if arr.ndim != 2:
            self.show_message("Unsupported image shape")
            return

        self._current_array = arr
        self._render_cached()

    def _gamma(self) -> float:
        return self.gamma_slider.value() / 100.0

    def _render_cached(self) -> None:
        if self._current_array is None:
            return
        gamma = self._gamma()
        self.gamma_value_label.setText(f"{gamma:.2f}")
        try:
            img8 = stretch_to_uint8(self._current_array, gamma=gamma)
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Failed to render:\n{exc}")
            return

        h, w = img8.shape
        image = QImage(img8.data, w, h, img8.strides[0], QImage.Format_Grayscale8)
        pixmap = QPixmap.fromImage(image.copy())
        scaled = pixmap.scaled(self.label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.label.setPixmap(scaled)
        self.label.setText("")

    def resizeEvent(self, event):  # noqa: D401, N802
        if not self.label.pixmap():
            super().resizeEvent(event)
            return
        pm = self.label.pixmap()
        if pm:
            scaled = pm.scaled(self.label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.label.setPixmap(scaled)
        super().resizeEvent(event)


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
        self.table.selectionModel().selectionChanged.connect(self._update_preview_from_selection)
        self.table.selectionModel().currentChanged.connect(lambda *_: self._update_preview_from_selection())

        self.preview = PreviewWidget(self)

        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.addWidget(self.table)
        layout.addWidget(self.preview)
        layout.setStretch(0, 3)
        layout.setStretch(1, 2)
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

        clear_btn = QPushButton("Clear selection", self)
        clear_btn.clicked.connect(self.clear_selection)
        bar.addWidget(clear_btn)

        save_btn = QPushButton("Save dirty", self)
        save_btn.clicked.connect(self.save_dirty)
        bar.addWidget(save_btn)

        QShortcut(QKeySequence("Ctrl+Shift+Q"), self, activated=self.move_to_quarantine)
        QShortcut(QKeySequence("Ctrl+Shift+A"), self, activated=self.clear_selection)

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
        if not self.table.selectionModel().hasSelection() and self.model.rowCount() > 0:
            self.table.selectRow(0)
        self._update_preview_from_selection()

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

    def _current_row_for_preview(self) -> core.HeaderRow | None:
        sm = self.table.selectionModel()
        if not sm:
            return None

        source_row: int | None = None

        current = sm.currentIndex()
        if current.isValid():
            source_row = self.proxy.mapToSource(current).row()
        else:
            selection = sm.selectedRows()
            if selection:
                source_row = self.proxy.mapToSource(selection[-1]).row()

        rows = self.model.rows()
        if source_row is not None and 0 <= source_row < len(rows):
            return rows[source_row]
        return None

    def _update_preview_from_selection(self) -> None:
        row = self._current_row_for_preview()
        if not row:
            self.preview.show_message("No selection")
            return
        if not row.path.exists():
            self.preview.show_message(f"File not found:\n{row.path}")
            return
        self.preview.show_fits(row.path, hdu_index=row.hdu_index)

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
            self._update_preview_from_selection()
        if failures:
            errors = "\n".join(f"{p}: {err}" for p, err in failures)
            QMessageBox.critical(self, "Quarantine", f"Failed to move some files:\n{errors}")

    def clear_selection(self) -> None:
        sm = self.table.selectionModel()
        if not sm:
            return
        sm.clearSelection()
        sm.setCurrentIndex(QModelIndex(), QItemSelectionModel.Clear | QItemSelectionModel.Rows)
        self._update_preview_from_selection()


def main() -> None:
    app = QApplication([])
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
