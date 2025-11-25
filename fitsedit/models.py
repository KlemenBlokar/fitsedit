from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QSortFilterProxyModel

from .core import EditOperation, HeaderRow, apply_bulk_edits, header_value


@dataclass
class ColumnSpec:
    key: str
    label: str
    editable: bool = True

    def normalized_key(self) -> str:
        return self.key.strip().upper()


def default_tag_columns() -> List[ColumnSpec]:
    return [
        ColumnSpec("OBSERVER", "OBSERVER"),
        ColumnSpec("DATE-OBS", "DATE-OBS"),
        ColumnSpec("FILTER", "FILTER"),
    ]


class HeaderTableModel(QAbstractTableModel):
    """Qt table model exposing HeaderRow objects with configurable tag columns."""

    def __init__(self, rows: Sequence[HeaderRow] | None = None, tag_columns: Sequence[ColumnSpec] | None = None):
        super().__init__()
        self._rows: List[HeaderRow] = list(rows or [])
        self._tag_columns: List[ColumnSpec] = list(tag_columns or default_tag_columns())
        self._fixed_columns = [
            ColumnSpec("file", "File", editable=False),
            ColumnSpec("hdu", "HDU", editable=False),
            ColumnSpec("status", "Status", editable=False),
        ]

    # Basic structure -----------------------------------------------------
    def rowCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent and parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent and parent.isValid() else len(self._fixed_columns) + len(self._tag_columns)

    # Column helpers ------------------------------------------------------
    def _column_spec(self, column: int) -> ColumnSpec:
        if column < len(self._fixed_columns):
            return self._fixed_columns[column]
        return self._tag_columns[column - len(self._fixed_columns)]

    # Data + editing ------------------------------------------------------
    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):  # noqa: N802
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        spec = self._column_spec(index.column())

        if role in (Qt.DisplayRole, Qt.EditRole):
            if spec.key == "file":
                return row.path.name
            if spec.key == "hdu":
                return row.hdu_index
            if spec.key == "status":
                return "error" if row.error else ("dirty" if row.dirty else "")
            return header_value(row.header, spec.normalized_key())

        if role == Qt.ToolTipRole and row.error:
            return row.error

        if role == Qt.UserRole:
            return row

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):  # noqa: N802
        if role != Qt.DisplayRole or orientation != Qt.Horizontal:
            return None
        return self._column_spec(section).label

    def flags(self, index: QModelIndex):  # noqa: N802
        if not index.isValid():
            return Qt.NoItemFlags
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if self._column_spec(index.column()).editable and not self._rows[index.row()].error:
            return base | Qt.ItemIsEditable
        return base

    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole):  # noqa: N802
        if role != Qt.EditRole or not index.isValid():
            return False

        spec = self._column_spec(index.column())
        if spec.key in ("file", "hdu", "status"):
            return False

        row = self._rows[index.row()]
        op = EditOperation(key=spec.normalized_key(), value=value, action="set")
        updated = apply_bulk_edits([row], [op])[0]
        self._rows[index.row()] = updated
        self.dataChanged.emit(index, index, [Qt.DisplayRole, Qt.EditRole])
        return True

    # Row management ------------------------------------------------------
    def set_rows(self, rows: Sequence[HeaderRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def rows(self) -> List[HeaderRow]:
        return list(self._rows)

    def set_tag_columns(self, columns: Sequence[ColumnSpec]) -> None:
        self.beginResetModel()
        self._tag_columns = list(columns)
        self.endResetModel()

    def tag_columns(self) -> List[ColumnSpec]:
        return list(self._tag_columns)

    def apply_bulk(self, operations: Sequence[EditOperation], selection: Sequence[int] | None = None) -> None:
        """Apply edits to a subset of rows by index (or all if selection None)."""
        target_rows = [self._rows[i] for i in (selection or range(len(self._rows)))]
        updated_subset = apply_bulk_edits(target_rows, operations)

        self.beginResetModel()
        if selection is None:
            self._rows = updated_subset
        else:
            for idx, row_index in enumerate(selection):
                self._rows[row_index] = updated_subset[idx]
        self.endResetModel()

    def remove_indices(self, indices: Sequence[int]) -> None:
        """Remove rows at the given indices."""
        if not indices:
            return
        to_remove = sorted(set(indices), reverse=True)
        self.beginResetModel()
        for idx in to_remove:
            if 0 <= idx < len(self._rows):
                del self._rows[idx]
        self.endResetModel()

    def available_keywords(self) -> List[str]:
        """Return sorted list of unique header keywords across loaded rows."""
        keys: set[str] = set()
        for row in self._rows:
            keys.update(row.header.keys())
        return sorted(keys)


class HeaderSortFilterProxyModel(QSortFilterProxyModel):
    """Sorts based on stringified DisplayRole."""

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:  # noqa: N802
        ldata = left.data(Qt.DisplayRole)
        rdata = right.data(Qt.DisplayRole)
        return str(ldata) < str(rdata)
