"""The cutters predicted to need changing today, or in the next hours: in the detail panel (right
side), or at the right of the equipment boxes (see config.CUTTER_CHANGES_PLACE)."""
from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src import config, theme
from src.data import cutter_changes, cutter_changes_end, cutter_due, display_name, format_number
from src.status import COLORS, paint_pill, paint_swatch, pill_width
from src.widgets import LEFT, RIGHT, pixel_font

MIN_W = 330  # narrowest the cutter changes can be: room for a row's machine, cutter and count
NARROW_MIN_W = 260  # the same with the heading on two lines (long cutter names are shortened)
ROW_H = 56
INK, INK_2, MUTED = QColor(theme.INK), QColor(theme.INK_2), QColor(theme.MUTED)
RED = COLORS["red"]


def format_wait(hours):
    """Time until a change: "in 45 min", "in 3 h 05 min"."""
    minutes = max(0, round(hours * 60))
    return f"in {minutes} min" if minutes < 60 else f"in {minutes // 60} h {minutes % 60:02d} min"


class ChangeList(QWidget):
    """One row per cutter change: time and time left, then the machine, cutter and count. A click
    selects the machine; its rows are highlighted."""

    clicked = Signal(str)  # EquipID

    def __init__(self):
        super().__init__()
        self.changes, self.selected, self._hover = [], None, -1
        self.day, self.empty = None, ""  # today's date (other days get a tag); text when there are no changes
        self.setMouseTracking(True)
        f = self.font()
        self._f_time, self._f_pill = pixel_font(f, 16, True), pixel_font(f, 13, True)
        self._f_small, self._f_name = pixel_font(f, 13), pixel_font(f, 13, True)
        self._f_tag = pixel_font(f, 11, True)

    def set_changes(self, changes, selected, day, empty):
        self.changes, self.selected, self.day, self.empty = changes, selected, day, empty
        self.setMinimumHeight(len(changes) * ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor if changes else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_selected(self, selected):
        if selected != self.selected:
            self.selected = selected
            self.update()

    def _row_at(self, y):
        i = int(y // ROW_H)
        return i if 0 <= i < len(self.changes) else -1

    def mouseMoveEvent(self, event):
        i = self._row_at(event.position().y())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()

    def mousePressEvent(self, event):
        i = self._row_at(event.position().y())
        if event.button() == Qt.MouseButton.LeftButton and i >= 0:
            self.clicked.emit(self.changes[i].machine.equip)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        if not self.changes:
            p.setFont(self._f_small)
            p.setPen(MUTED)
            p.drawText(QRectF(16, 0, w - 32, self.height()), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       self.empty)
            p.end()
            return
        x, right = 16, w - 16
        fm = QFontMetricsF(self._f_small)
        for i, c in enumerate(self.changes):
            top = i * ROW_H
            if c.machine.equip == self.selected:
                p.fillRect(QRectF(0, top, w, ROW_H), QColor(theme.SELECTED_ROW))
            elif i == self._hover:
                p.fillRect(QRectF(0, top, w, ROW_H), QColor(theme.RAISED))

            # Line 1: when (a red "Now" box when the life count is reached), and how long until then.
            y1, h1 = top + 6, 24
            if c.hours == 0:
                paint_pill(p, QRectF(x, y1 + 1, pill_width("Now", self._f_pill, 9), h1 - 2), "Now", "red",
                           self._f_pill, 9)
                wait = "life count reached"
            else:
                p.setFont(self._f_time)
                p.setPen(INK)
                clock = f"{c.when:%H:%M}"
                p.drawText(QRectF(x, y1, right - x, h1), LEFT, clock)
                if self.day is not None and c.when.date() != self.day:  # past midnight (see the look-ahead)
                    tag = "tomorrow" if c.when.date() == self.day + timedelta(days=1) else f"{c.when:%a %d}"
                    tag_x = x + QFontMetricsF(self._f_time).horizontalAdvance(clock) + 8
                    paint_pill(p, QRectF(tag_x, y1 + 3, pill_width(tag, self._f_tag, 6), h1 - 6), tag,
                               "gray", self._f_tag, 6)
                wait = format_wait(c.hours)
            p.setFont(self._f_small)
            p.setPen(MUTED)
            p.drawText(QRectF(x, y1, right - x, h1), RIGHT, wait)

            # Line 2: the machine (with a square of its status colour) and cutter; the count on the right.
            y2, h2 = top + 30, 20
            count = format_number(c.count)
            due = cutter_due(c.count)
            count_font = self._f_name if due else self._f_small
            count_w = QFontMetricsF(count_font).horizontalAdvance(count)
            p.setFont(count_font)
            p.setPen(RED if due else INK_2)
            p.drawText(QRectF(x, y2, right - x, h2), RIGHT, count)
            paint_swatch(p, QPointF(x + 4, y2 + h2 / 2), c.machine.status[1], 9)
            name_x = x + 14
            name_w = QFontMetricsF(self._f_name).horizontalAdvance(c.machine.name)
            p.setFont(self._f_name)
            p.setPen(INK)
            p.drawText(QRectF(name_x, y2, name_w + 2, h2), LEFT, c.machine.name)
            room = right - count_w - 10 - (name_x + name_w + 8)
            p.setFont(self._f_small)
            p.setPen(INK_2)
            p.drawText(QRectF(name_x + name_w + 8, y2, max(0, room), h2), LEFT,
                       fm.elidedText(c.name, Qt.TextElideMode.ElideRight, max(0, room)))

            p.setPen(QColor(theme.BORDER))
            p.drawLine(QPointF(0, top + ROW_H - 0.5), QPointF(w, top + ROW_H - 0.5))
        p.end()


class CutterChanges(QWidget):
    """"Cutter changes": every cutter whose predicted change (see
    data.predicted_change) is before midnight ("Today") or in the next config.CUTTER_LOOKAHEAD_HOURS
    ("Next 12 h"), of all machines; soonest first."""

    clicked = Signal(str)  # EquipID of a clicked row
    TODAY, AHEAD = range(2)  # the two buttons

    def __init__(self):
        super().__init__()
        self._machines, self._selected = [], None  # last shown, to redraw when a button is pressed
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        # Heading: title, date, how many, and "Today" / "Next 12 h" side by side in one box; on one
        # line, or on three when narrow (see set_narrow).
        self.title = QLabel("Cutter changes", objectName="panelTitle")
        self.note = QLabel(objectName="subtle")
        self.count = QLabel(objectName="badge")
        self.segment = segment = QFrame(objectName="segment")
        buttons = QHBoxLayout(segment)
        buttons.setContentsMargins(2, 2, 2, 2)
        buttons.setSpacing(2)
        self.range = QButtonGroup(self)
        for mode, text in ((self.TODAY, "Today"), (self.AHEAD, f"Next {config.CUTTER_LOOKAHEAD_HOURS:g} h")):
            button = QPushButton(text, objectName="segButton", checkable=True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setChecked(mode == self.TODAY)
            self.range.addButton(button, mode)
            buttons.addWidget(button)
        self.range.idClicked.connect(lambda _: self.show_machines(self._machines, self._selected))
        self.heads = (QHBoxLayout(), QHBoxLayout(), QHBoxLayout())  # lines of the heading
        for head in self.heads:
            head.setSpacing(8)
            col.addLayout(head)
        self.narrow = None
        self.set_narrow(False)

        # The list, in a box; as tall as the detail panel lets it be (it scrolls).
        self.list = ChangeList()
        self.list.clicked.connect(self.clicked)
        scroll = QScrollArea(objectName="changeBox")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        scroll.setMinimumHeight(2 * ROW_H)
        scroll.viewport().setObjectName("scrollViewport")
        scroll.setWidget(self.list)
        col.addWidget(scroll, 1)

    def set_narrow(self, narrow):
        """The heading on one line (wide, in the detail panel), or on three: title and how many,
        the buttons, the date (narrow, at the right of the equipment boxes)."""
        if narrow == self.narrow:
            return
        self.narrow = narrow
        self.setMinimumWidth(NARROW_MIN_W if narrow else MIN_W)
        for head in self.heads:
            while head.count():
                head.takeAt(0)  # the widgets stay; only their places are cleared
        vcenter = Qt.AlignmentFlag.AlignVCenter
        first, second, third = self.heads
        if narrow:
            first.addWidget(self.title)
            first.addStretch()
            first.addWidget(self.count, 0, vcenter)
            second.addWidget(self.segment)
            second.addStretch()
            third.addWidget(self.note)
        else:
            first.addWidget(self.title)
            first.addWidget(self.note)
            first.addStretch()
            first.addWidget(self.count, 0, vcenter)
            first.addWidget(self.segment)
        self.layout().invalidate()

    def show_machines(self, machines, selected, now=None):
        self._machines, self._selected = machines, selected
        now = now or datetime.now()
        if self.range.checkedId() == self.AHEAD:
            hours = config.CUTTER_LOOKAHEAD_HOURS
            self.note.setText(f"Now until {cutter_changes_end(now, hours):%a %H:%M}")
            empty = f"No cutter changes predicted\nin the next {hours:g} hours"
        else:
            hours = None
            self.note.setText(f"{now:%a %d %b} · until midnight")
            empty = "No cutter changes predicted\nfor the rest of today"
        changes = cutter_changes(machines, now, hours)
        self.list.set_changes(changes, selected, now.date(), empty)
        overdue = sum(c.hours == 0 for c in changes)
        self.count.setText(str(len(changes)) if not overdue else
                           f'{len(changes)}&nbsp;&nbsp;<span style="color:{RED.name()}">({overdue} now)</span>')
        rates = ", ".join([f"{config.CUTTER_RATE:g}"] + [f"{display_name(e)} {r:g}" for e, r in config.CUTTER_RATES.items()])
        self.note.setToolTip(
            f"Predicted change = now + (life count {format_number(config.CUTTER_LIFE_COUNT)} − count)"
            f" ÷ {config.CUTTER_FACTOR:g} ÷ rate ({rates}) per minute.\n"
            f"Counts in red are at or above {format_number(config.CUTTER_ALARM_COUNT)}.\n"
            "Click a row to open its machine.")

    def set_selected(self, selected):
        self._selected = selected
        self.list.set_selected(selected)
