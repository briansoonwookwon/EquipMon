"""Monthly page: per machine and position (Upper, Center, Final), the month's scheduled and
unscheduled cutter changes, and the last cutter and module changes (see history.py)."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from src import config, theme
from src.data import display_name, format_number, natural_key
from src.history import POSITIONS
from src.widgets import CellDelegate

DATE_FORMAT = "%m/%d/%Y %H:%M"
HEADS = ("Scheduled", "Unscheduled", "Previous change\ncutter", "Previous change\nmodule")
HEAD_ROWS = 2
ROW_H, HEAD_H, SUB_H = 30, 32, 46
COUNT_W, LINES_W = 100, 84
HEAD_BG, TOTAL_BG, EMPTY_BG = QColor(theme.RAISED), QColor(theme.RAISED), QColor("#d9dee6")
CENTER = Qt.AlignmentFlag.AlignCenter


def line_name(equip):
    """"LAM #3-3" -> "3-3"."""
    return display_name(equip).split("#")[-1].strip()


def line_order(equip):
    """Numbered lines first ("1-1" ... "5-3"), then the others ("H-1", "H-2"), as on the paper report."""
    name = line_name(equip)
    return (not name[:1].isdigit(), natural_key(name))


def has_position(equip, top_address):
    return top_address not in config.NOT_USED.get(equip, ())


class MonthlyPage(QFrame):
    def __init__(self, history):
        super().__init__(objectName="card")
        self.history = history
        now = datetime.now()
        self.year, self.month = now.year, now.month
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 14, 18, 16)
        col.setSpacing(12)

        # Title, explanation, and the month: ‹ December 2026 › and "This month".
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(QLabel("Monthly cutter changes", objectName="panelTitle"))
        top.addSpacing(8)
        self.note = QLabel(objectName="subtle")
        top.addWidget(self.note)
        top.addStretch()
        self.prev = QPushButton("‹", objectName="dialogButton")
        self.next = QPushButton("›", objectName="dialogButton")
        self.title = QLabel(objectName="groupTitle", alignment=CENTER)
        self.title.setMinimumWidth(130)
        self.current = QPushButton("This month", objectName="dialogButton")
        for widget in (self.prev, self.title, self.next, self.current):
            top.addWidget(widget)
        for button, step in ((self.prev, -1), (self.next, 1)):
            button.setToolTip("Previous month" if step < 0 else "Next month")
            button.clicked.connect(lambda _=False, s=step: self.go(s))
        self.current.clicked.connect(lambda: self.go(0))
        for button in (self.prev, self.next, self.current):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
        col.addLayout(top)

        self.table = QTableWidget(objectName="summaryTable")
        self.table.setItemDelegate(CellDelegate(self.table))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setWordWrap(True)
        self.table.horizontalHeader().hide()
        self.table.verticalHeader().hide()
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        col.addWidget(self.table, 1)
        col.addStretch()
        self.positions = [p for name in config.MONTHLY_POSITIONS for p in POSITIONS if p[0] == name]
        self.positions += [p for p in POSITIONS if p not in self.positions]  # ones not listed: at the end
        self._f_bold = QFont(self.font())
        self._f_bold.setBold(True)
        self.refresh()

    def go(self, step):
        """step months back (-1) or ahead (1); 0: this month."""
        now = datetime.now()
        if step == 0:
            self.year, self.month = now.year, now.month
        else:
            n = self.year * 12 + self.month - 1 + step
            self.year, self.month = n // 12, n % 12 + 1
        self.refresh()

    def _item(self, row, column, text="", bold=False, background=None, tip=""):
        item = QTableWidgetItem(text)
        item.setTextAlignment(CENTER)
        if bold:
            item.setFont(self._f_bold)
        if background is not None:
            item.setBackground(background)
        if tip:
            item.setToolTip(tip)
        self.table.setItem(row, column, item)
        return item

    def refresh(self):
        now = datetime.now()
        this_month = (self.year, self.month) == (now.year, now.month)
        first = self.history.first_month() or (now.year, now.month)
        self.title.setText(datetime(self.year, self.month, 1).strftime("%B %Y"))
        self.next.setEnabled((self.year, self.month) < (now.year, now.month))
        self.prev.setEnabled((self.year, self.month) > first)
        self.current.setEnabled(not this_month)
        self.note.setText(f"Scheduled: changed at or above {format_number(config.CUTTER_ALARM_COUNT)} "
                          "· Unscheduled: changed before · Top and bottom changed together count once")
        if self.history.error:
            self.note.setText(f'<span style="color:#a4221c">{self.history.error}</span>')
        elif self.history.path == ":memory:":
            self.note.setText(self.note.text() + " · demo data, not saved")

        cells = self.history.month(self.year, self.month)
        equips = sorted(self.history.equips(), key=line_order)
        t = self.table
        t.clearSpans()
        t.clear()
        columns = 1 + len(HEADS) * len(self.positions)
        total = HEAD_ROWS + len(equips)
        t.setColumnCount(columns)
        t.setRowCount(total + 2)

        # Header: "Lines", then each position over its four columns.
        t.setSpan(0, 0, HEAD_ROWS, 1)
        self._item(0, 0, "Lines", True, HEAD_BG)
        for i, (position, *_rest) in enumerate(self.positions):
            first_col = 1 + i * len(HEADS)
            t.setSpan(0, first_col, 1, len(HEADS))
            self._item(0, first_col, position, True, HEAD_BG)
            for j, head in enumerate(HEADS):
                self._item(1, first_col + j, head, True, HEAD_BG)

        # A row per machine; the positions it doesn't have are grey.
        sums = {}
        for r, equip in enumerate(equips, start=HEAD_ROWS):
            self._item(r, 0, line_name(equip), True).setToolTip(display_name(equip))
            for i, (position, top, *_rest) in enumerate(self.positions):
                c0 = 1 + i * len(HEADS)
                if not has_position(equip, top):
                    for j in range(len(HEADS)):
                        self._item(r, c0 + j, background=EMPTY_BG)
                    continue
                cell = cells.get((equip, position))
                scheduled = cell.scheduled if cell else 0
                unscheduled = cell.unscheduled if cell else 0
                s = sums.setdefault(position, [0, 0])
                s[0] += scheduled
                s[1] += unscheduled
                for j, (count, kind) in enumerate(((scheduled, True), (unscheduled, False))):
                    tip = "\n".join(f"{when:{DATE_FORMAT}}  {detail}"
                                    for when, sched, detail in (cell.changes if cell else ()) if sched == kind)
                    self._item(r, c0 + j, str(count), tip=tip)
                for j, last in ((2, cell and cell.last_cutter), (3, cell and cell.last_module)):
                    if last:
                        self._item(r, c0 + j, f"{last[0]:{DATE_FORMAT}}", tip=last[1])
                    else:
                        self._item(r, c0 + j)

        # Total: scheduled and unscheduled, and under them both added up.
        t.setSpan(total, 0, 2, 1)
        self._item(total, 0, "Total", True, TOTAL_BG)
        for i, (position, *_rest) in enumerate(self.positions):
            c0 = 1 + i * len(HEADS)
            scheduled, unscheduled = sums.get(position, (0, 0))
            self._item(total, c0, str(scheduled), True, TOTAL_BG)
            self._item(total, c0 + 1, str(unscheduled), True, TOTAL_BG)
            t.setSpan(total + 1, c0, 1, 2)
            self._item(total + 1, c0, str(scheduled + unscheduled), True, TOTAL_BG)
            t.setSpan(total, c0 + 2, 2, 2)
            self._item(total, c0 + 2, background=EMPTY_BG)

        header = t.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        t.setColumnWidth(0, LINES_W)
        for i in range(len(self.positions)):
            c0 = 1 + i * len(HEADS)
            t.setColumnWidth(c0, COUNT_W)
            t.setColumnWidth(c0 + 1, COUNT_W)
            header.setSectionResizeMode(c0 + 2, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(c0 + 3, QHeaderView.ResizeMode.Stretch)
        for r in range(t.rowCount()):
            t.setRowHeight(r, HEAD_H if r == 0 else SUB_H if r == 1 else ROW_H)
        t.setMaximumHeight(sum(t.rowHeight(r) for r in range(t.rowCount())) + 2 * t.frameWidth())
