"""Overview page: one card per machine (status, cutter counts, time left per part group), and below
them the detail panel of the selected machine."""
import html
import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from src import config, theme
from src.data import cutter_due, cutter_hours_left, format_minutes, format_number, predicted_change, status_codes
from src.detail_panel import WORN, DetailPanel
from src.status import COLORS, LEVEL_COLORS, paint_pill, paint_swatch, pill_width
from src.widgets import LEFT, RIGHT, CardGrid, pixel_font

ROW = 19
PARTS_TOP = 88
# What each part group shows on a card, and in how many rows:
#   electrodes and SRS: the two in use (see config.IN_USE); a group of one or two parts (PET): all
#   of them; any other group: the part with the least time left.
GROUP_MODES = ["in_use" if any(a in config.IN_USE_PARTS for a, _ in parts) else "all" if len(parts) <= 2
               else "soonest" for _, parts in config.PART_GROUPS]
GROUP_ROWS = [1 if mode == "soonest" else 2 if mode == "in_use" else len(parts)
              for mode, (_, parts) in zip(GROUP_MODES, config.PART_GROUPS)]
CARD_H = PARTS_TOP + ROW * sum(GROUP_ROWS) + 9
CARD_MIN_W = 186
COLUMNS, ROWS = 6, 3  # fixed card grid; more machines than that add rows (scrolled)
SPACING = 12
INK, INK_2, MUTED = QColor(theme.INK), QColor(theme.INK_2), QColor(theme.MUTED)
COLOR_RANK = {"red": 3, "orange": 2, "blue": 1, "green": 1}  # the first machine shown in detail needs attention most
CUTTER_ALARM_COLOR = COLORS["red"]
LEGEND = "legend"  # the legend's place in config.LAYOUTS


def arrange(machines):
    """What goes in each place of the card grid, by config.LAYOUT: an EquipID, LEGEND or None (empty)."""
    equips = [m.equip for m in machines]
    layout = config.LAYOUTS[config.LAYOUT - 1][1]
    if layout is None or not machines:
        return equips
    by_name = {}
    for m in machines:
        by_name.setdefault(m.name.rpartition("#")[2], m.equip)  # "LAM #3-3" -> "3-3"
    slots = [LEGEND if name == LEGEND else by_name.get(name) for name in layout]
    return slots + [equip for equip in equips if equip not in slots]


def _mix(a, b, t):
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def short_name(name):
    """"Upper 2" -> "U2", "Center 1" -> "C1", "Lower" -> "L": for cards too narrow for the full name."""
    return "".join(word if word.isdigit() else word[0] for word in name.split())


def _frame(p, widget, border, width, fill):
    box = QRectF(widget.rect()).adjusted(width / 2, width / 2, -width / 2, -width / 2)
    p.setPen(QPen(border, width))
    p.setBrush(fill)
    p.drawRoundedRect(box, 8, 8)


def tooltip(m, now=None):
    """Hover text of a card: the predicted change time of each cutter."""
    now = now or datetime.now()
    rows = []
    for _, name, count in m.counts:
        hours, when = cutter_hours_left(count), predicted_change(count, now)
        change = "–" if when is None else "now" if hours == 0 else f"{when:%Y-%m-%d %H:%M}"
        colour = f' style="color:{COLORS["red"].name()}"' if cutter_due(count) else ""
        rows.append(f'<tr><td style="padding:1px 14px 1px 0">{html.escape(name)}</td>'
                    f"<td><b{colour}>{change}</b></td></tr>")
    return f"<b>Predicted cutter change</b><table style='margin-top:4px'>{''.join(rows)}</table>"


class EquipmentCard(QWidget):
    clicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.machine, self.selected, self._hover = None, False, False
        self.setFixedHeight(CARD_H)
        self.setMinimumWidth(CARD_MIN_W)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        f = self.font()
        self._f_name = pixel_font(f, 16, True)
        self._f_status = pixel_font(f, 13)
        self._f_label = pixel_font(f, 11)
        self._f_small = pixel_font(f, 12)
        self._f_pill = pixel_font(f, 12, True)

    def set_machine(self, machine):
        self.machine = machine
        self.setToolTip(tooltip(machine))
        self.update()

    def set_selected(self, selected):
        if selected != self.selected:
            self.selected = selected
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.machine:
            self.clicked.emit(self.machine.equip)

    def paintEvent(self, event):
        m = self.machine
        if m is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        label, colour = m.status
        alarm = bool(m.cutters_due)
        fill = QColor(theme.RAISED if self.selected else theme.SURFACE)
        if alarm:
            fill = _mix(fill, CUTTER_ALARM_COLOR, 0.08)
            border, width = CUTTER_ALARM_COLOR, 3 if self.selected else 2
        elif self.selected:
            border, width = QColor(theme.ACCENT), 2
        else:
            border, width = QColor(theme.BORDER_HOVER if self._hover else theme.BORDER), 1
        _frame(p, self, border, width, fill)

        # Header: the name in a box of its status colour; the status name on the right.
        x, right = 12, w - 14
        fm = QFontMetricsF(self._f_status)
        label_w = min(fm.horizontalAdvance(label), w * 0.4)
        p.setFont(self._f_status)
        p.setPen(INK_2)
        p.drawText(QRectF(right - label_w - 1, 10, label_w + 2, 26), RIGHT,
                   fm.elidedText(label, Qt.TextElideMode.ElideRight, label_w + 1))
        paint_pill(p, QRectF(x, 10, right - label_w - 12 - x, 26), m.name, colour, self._f_name)

        # The cutter counts side by side, each in its own column on every card (a cutter the machine
        # doesn't have leaves its column empty); a count at the limit is in a red box.
        x = 14
        col_w = (right - x) / len(config.CUTTERS)
        column = {address: i for i, (address, _) in enumerate(config.CUTTERS)}
        texts = ["–" if v is None else format_number(v) for _, _, v in m.counts]
        size = 15
        while size > 10 and max((pill_width(t, pixel_font(self.font(), size, True), 5 if cutter_due(v) else 0)
                                 for t, (_, _, v) in zip(texts, m.counts)), default=0) > col_w - 4:
            size -= 1
        font = pixel_font(self.font(), size, True)
        for (address, name, value), text in zip(m.counts, texts):
            cx = x + column[address] * col_w
            p.setFont(self._f_label)
            p.setPen(MUTED)
            p.drawText(QRectF(cx, 42, col_w, 16), LEFT, name.removesuffix(" Cutter"))
            if cutter_due(value):
                paint_pill(p, QRectF(cx - 5, 59, pill_width(text, font, 5), 21), text, "red", font, 5)
            else:
                p.setFont(font)
                p.setPen(INK)
                p.drawText(QRectF(cx, 58, col_w, 23), LEFT, text)

        # Part groups (see GROUP_MODES): the electrodes and SRS in use, all PET parts; and their times.
        name_x = x + 70
        y = PARTS_TOP
        fm = QFontMetricsF(self._f_small)
        for g, rows, mode in zip(m.groups, GROUP_ROWS, GROUP_MODES):
            p.setFont(self._f_small)
            p.setPen(INK_2)
            p.drawText(QRectF(x, y, 70, ROW), LEFT, g.name)
            shown = (g.in_use[:rows] if mode == "in_use" else g.parts[:rows] if mode == "all" else []) or [g.soonest]
            lines = []  # (part, time text, worn, room left for the name)
            for part in shown:
                text = format_minutes(part.minutes) if part else "–"
                worn = part is not None and part.level in WORN
                time_w = pill_width(text, self._f_pill, 6) if worn else fm.horizontalAdvance(text)
                lines.append((part, text, worn, right - time_w - name_x - 6))
            # Names in full, or all short ("U2") when one of them doesn't fit.
            full = all(part is None or fm.horizontalAdvance(part.name) <= room for part, _, _, room in lines)
            for part, text, worn, room in lines:
                if worn:
                    pw = pill_width(text, self._f_pill, 6)
                    paint_pill(p, QRectF(right - pw, y + 1, pw, ROW - 2), text, LEVEL_COLORS[part.level],
                               self._f_pill, 6)
                else:
                    p.setFont(self._f_small)
                    p.setPen(INK)
                    p.drawText(QRectF(x, y, right - x, ROW), RIGHT, text)
                if part is not None:
                    name = part.name if full else short_name(part.name)
                    if fm.horizontalAdvance(name) <= room:
                        p.setFont(self._f_small)
                        p.setPen(MUTED)
                        p.drawText(QRectF(name_x, y, room, ROW), LEFT, name)
                y += ROW
            y += ROW * (rows - len(shown))
        p.end()


class LegendCard(QWidget):
    """What the colours mean, as large as an equipment card."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(CARD_H)
        self.setMinimumWidth(CARD_MIN_W)
        f = self.font()
        self._f_title = pixel_font(f, 14, True)
        self._f_label = pixel_font(f, 11)
        self._f_small = pixel_font(f, 12)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _frame(p, self, QColor(theme.BORDER), 1, QColor(theme.SURFACE))
        x, right = 14, self.width() - 14
        fm = QFontMetricsF(self._f_small)

        def heading(y, text):
            p.setFont(self._f_label)
            p.setPen(MUTED)
            p.drawText(QRectF(x, y, right - x, 16), LEFT, text)

        def entry(left, y, width, colour, text, value=""):
            paint_swatch(p, QPointF(left + 5, y + ROW / 2), colour)
            p.setFont(self._f_small)
            p.setPen(INK)
            p.drawText(QRectF(left, y, width, ROW), RIGHT, value)
            room = width - 16 - (fm.horizontalAdvance(value) + 6 if value else 0)
            p.setPen(INK_2)
            p.drawText(QRectF(left + 16, y, room + 1, ROW), LEFT,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, room))

        p.setFont(self._f_title)
        p.setPen(INK)
        p.drawText(QRectF(x, 10, right - x, 20), LEFT, "Legend")
        heading(36, "Equipment status")
        y, half = 53, (right - x) / 2
        codes = status_codes()
        for i, (_, label, colour) in enumerate(codes):  # two per row
            entry(x + i % 2 * half, y + i // 2 * ROW, half - 4, colour, label)
        y += math.ceil(len(codes) / 2) * ROW + 10
        heading(y, "Limits")
        y += 17
        for colour, text, value in (
            (LEVEL_COLORS["soon"], "Replace soon", f"≤ {format_minutes(config.REPLACE_SOON_MINUTES)}"),
            (LEVEL_COLORS["now"], "Replace now", f"≤ {format_minutes(config.REPLACE_NOW_MINUTES)}"),
            ("red", "Cutter", f"≥ {format_number(config.CUTTER_ALARM_COUNT)}"),
        ):
            entry(x, y, right - x, colour, text, value)
            y += ROW
        p.end()


class OverviewPage(QWidget):
    def __init__(self, events):
        super().__init__()
        self.cards = {}       # EquipID -> EquipmentCard
        self.slots = []       # what is in each place of the grid, see arrange()
        self.machines = {}
        self.selected = None
        self.grid = CardGrid(COLUMNS, ROWS, CARD_MIN_W, CARD_H, spacing=SPACING)
        self.grid.setObjectName("scrollContent")
        self.grid.relayouted.connect(self._fit)
        self.legend = LegendCard(self.grid)
        self.legend.hide()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Never narrower than six cards (plus room for a vertical scrollbar).
        self.scroll.setMinimumWidth(COLUMNS * CARD_MIN_W + (COLUMNS - 1) * SPACING + 14)
        self.scroll.viewport().setObjectName("scrollViewport")
        self.scroll.setWidget(self.grid)
        self.detail = DetailPanel(events)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(SPACING)
        col.addWidget(self.scroll)
        col.addWidget(self.detail)
        col.addStretch(1)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # arrow keys move the selection

    def show_machines(self, machines):
        self.machines = {m.equip: m for m in machines}
        slots = arrange(machines)
        if slots != self.slots:
            for equip in set(self.cards) - set(self.machines):
                self.cards.pop(equip).deleteLater()
            for equip in self.machines:
                if equip not in self.cards:
                    card = EquipmentCard()
                    card.clicked.connect(self.select)
                    self.cards[equip] = card
            self.slots = slots
            self.grid.set_cards([self.legend if slot == LEGEND else self.cards.get(slot) for slot in slots])
            self.legend.setVisible(LEGEND in slots)
        self.legend.update()  # the limits may have changed
        for m in machines:
            self.cards[m.equip].set_machine(m)
        if self.selected not in self.machines and machines:
            # Start on the machine that needs attention most.
            self.selected = max(machines, key=lambda m: (COLOR_RANK.get(m.status[1], 0),
                                                         sum(p.level in WORN for p in m.parts))).equip
            self._show_selection(scroll=False)
        else:
            self.detail.show_machine(self.machines.get(self.selected))
        self._fit()

    def select(self, equip):
        if equip in self.machines:
            self.selected = equip
            self._show_selection()
            self.setFocus()

    def _show_selection(self, scroll=True):
        for equip, card in self.cards.items():
            card.set_selected(equip == self.selected)
        self.detail.show_machine(self.machines.get(self.selected))
        if scroll and self.selected in self.cards:
            self.scroll.ensureWidgetVisible(self.cards[self.selected], 0, 0)

    def _fit(self):
        """Grid as tall as its rows (at least three), but leave room for the detail panel; scroll if
        they don't fit."""
        rows = max(ROWS, math.ceil(len(self.grid.cards) / COLUMNS))
        content = rows * CARD_H + (rows - 1) * SPACING
        room = self.height() - self.detail.sizeHint().height() - SPACING
        self.scroll.setFixedHeight(max(min(content, room), min(content, CARD_H)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def keyPressEvent(self, event):
        cols = self.grid.columns()
        moves = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -cols, Qt.Key.Key_Down: cols}
        key = event.key()
        if key in moves and self.selected in self.slots:
            i = self.slots.index(self.selected) + moves[key]
            while 0 <= i < len(self.slots) and self.slots[i] not in self.machines:
                i += moves[key]  # skip the legend and empty places
            if 0 <= i < len(self.slots):
                self.select(self.slots[i])
            return
        super().keyPressEvent(event)
