"""Pieces shared by the pages: table setup, its cell delegate, and a fixed card grid."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGridLayout,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from src.status import paint_status

STATUS_ROLE = Qt.ItemDataRole.UserRole + 1  # colour name of a cell drawn as a pill
BACKGROUND_ROLE = Qt.ItemDataRole.BackgroundRole
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def pixel_font(base, pixels, bold=False):
    font = QFont(base)
    font.setPixelSize(pixels)
    font.setBold(bold)
    return font


class CellDelegate(QStyledItemDelegate):
    """Paints a cell's background (the stylesheet's ::item rule would hide it) and pill cells."""

    def paint(self, painter, option, index):
        background = index.data(BACKGROUND_ROLE)
        if background is not None:
            painter.fillRect(option.rect, background)
        name = index.data(STATUS_ROLE)
        if name is None:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        paint_status(painter, QRectF(option.rect).adjusted(12, 0, -4, 0),
                     index.data(Qt.ItemDataRole.DisplayRole), name, opt.font)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        if index.data(STATUS_ROLE) is not None:
            size.setWidth(size.width() + 14)  # room for the pill
        return size


def make_table(model, row_height=36):
    """A read-only, row-selecting table in the app's style."""
    table = QTableView()
    table.setModel(model)
    table.setItemDelegate(CellDelegate(table))
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(row_height)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(True)
    header.setDefaultAlignment(LEFT)
    header.setHighlightSections(False)
    return table


class CardGrid(QWidget):
    """Cards in a fixed grid: `columns` wide and at least `rows` tall, filled left to right, top to
    bottom. The columns share the width equally; a slot without a card (None) stays empty."""

    relayouted = Signal()

    def __init__(self, columns, rows, cell_width, cell_height, spacing=12):
        super().__init__()
        self.cards = []
        self._cols = columns
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        for c in range(columns):
            self._grid.setColumnStretch(c, 1)
            self._grid.setColumnMinimumWidth(c, cell_width)
        for r in range(rows):
            self._grid.setRowMinimumHeight(r, cell_height)

    def columns(self):
        return self._cols

    def set_cell_height(self, height):
        for r in range(self._grid.rowCount()):
            self._grid.setRowMinimumHeight(r, height if self._grid.rowMinimumHeight(r) else 0)

    def set_cards(self, cards):
        for card in self.cards:
            if card is not None:
                self._grid.removeWidget(card)
        self.cards = list(cards)
        for i, card in enumerate(self.cards):
            if card is not None:
                self._grid.addWidget(card, i // self._cols, i % self._cols)
        self.relayouted.emit()
