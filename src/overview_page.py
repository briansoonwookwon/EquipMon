"""Overview page: one card per machine (status; top, bottom and module cutter counts; Sepa Vulkollan
counts), and below them the detail panel: the selected machine, and the cutter changes of all (or
those at the right of the cards: config.CUTTER_CHANGES_PLACE)."""
import html
import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLayout, QScrollArea, QVBoxLayout, QWidget

from src import config, theme
from src.data import count_due, cutter_hours_left, format_number, predicted_change, status_codes
from src.detail_panel import WORN, DetailPanel
from src.status import COLORS, paint_pill, paint_swatch, pill_width
from src.today_card import NARROW_MIN_W
from src.widgets import LEFT, RIGHT, CardGrid, pixel_font

class Metrics:
    """Text and spacing on a card for a text size in percent (config.CARD_TEXT_SIZE; 100 = normal)."""

    def __init__(self, percent):
        self.percent = percent
        k = percent / 100

        def px(v):
            return max(1, round(v * k))

        self.name, self.status, self.label, self.small, self.count, self.title = (
            px(19), px(16), px(13), px(14), px(22), px(17))
        self.pill_y, self.pill_h = 8, px(30)                              # name box
        self.label_h = px(17)    # legend: a heading line
        # Rows of counts: each a line with its name ("Top", "Bottom", ...; the first one also with the
        # column names), and the numbers under it.
        self.head, self.head_h = px(12), px(16)
        self.count_h = px(25)
        self.block = self.head_h + self.count_h
        self.rows_y = self.pill_y + self.pill_h + px(4)
        self.divider_y = self.rows_y + self.block * len(config.COUNT_ROWS) + px(3)
        self.sepa_y = self.divider_y + px(3)  # Sepa Vulkollan, under a line
        self.row = px(20)        # legend: one entry
        self.heading = px(18)    # legend: a heading's height with the gap under it
        self.height = self.sepa_y + self.block + 6


_metrics = Metrics(100)


def metrics():
    """Card sizes for the text size in use (it can change in Settings)."""
    global _metrics
    if _metrics.percent != config.CARD_TEXT_SIZE:
        _metrics = Metrics(config.CARD_TEXT_SIZE)
    return _metrics


CARD_MIN_W = 186
COLUMNS, ROWS = 6, 3  # fixed card grid; more machines than that add rows (scrolled)
SPACING = 12
INK, INK_2, MUTED = QColor(theme.INK), QColor(theme.INK_2), QColor(theme.MUTED)
COLOR_RANK = {"red": 3, "orange": 2, "blue": 1, "green": 1}  # the first machine shown in detail needs attention most
CUTTER_ALARM_COLOR = COLORS["red"]
SIDE_W = 380       # width of the cutter changes at the right of the cards, when there is room
SIDE_PAD = 14      # padding inside their card
QWIDGETSIZE_MAX = 16777215  # Qt's "no maximum size"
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


COUNT_PAD = 4      # padding of the red box around a cutter count at the limit
COUNT_GAP = 4      # between two count columns' red boxes
COUNT_MARGIN = 10  # card edge to the first and last red box (numbers then end at the text edge)
ROW_LINE = QColor("#edf0f4")  # faint line between two rows of counts


def widest_count(machines, base):
    """The count text, over all machines and all rows, that takes the most room (sizes the counts on
    every card alike)."""
    fm = QFontMetricsF(pixel_font(base, 20, True))
    texts = [format_number(v) for m in machines
             for v in [v for _, _, v in m.counts] + list((m.more or {}).values()) if v is not None]
    return max(texts, key=fm.horizontalAdvance, default="–")


def count_box_width(card_w):
    """Width of one count column (Center, Upper, Final) on a card: the room for a red box."""
    n = len(config.CUTTERS)
    return (card_w - 2 * COUNT_MARGIN - (n - 1) * COUNT_GAP) / n


def count_font(base, box_w, sample):
    """The largest font (up to the Metrics size) in which `sample` fits a count column in a red box,
    so any count fits whether it is red or not. Cards are equally wide, so all of them get the same."""
    size = metrics().count
    while size > 10 and pill_width(sample, pixel_font(base, size, True), COUNT_PAD) > box_w:
        size -= 1
    return pixel_font(base, size, True)


def _frame(p, widget, border, width, fill):
    box = QRectF(widget.rect()).adjusted(width / 2, width / 2, -width / 2, -width / 2)
    p.setPen(QPen(border, width))
    p.setBrush(fill)
    p.drawRoundedRect(box, 8, 8)


def tooltip(m, now=None):
    """Hover text of a card: the predicted change time of each cutter, top and bottom."""
    now = now or datetime.now()
    rows = []
    for address, name, count in m.cutter_counts:
        hours, when = cutter_hours_left(count, m.equip), predicted_change(count, now, m.equip)
        change = "–" if when is None else "now" if hours == 0 else f"{when:%Y-%m-%d %H:%M}"
        colour = f' style="color:{COLORS["red"].name()}"' if count_due(address, count) else ""
        rows.append(f'<tr><td style="padding:1px 14px 1px 0">{html.escape(name)}</td>'
                    f"<td><b{colour}>{change}</b></td></tr>")
    return f"<b>Predicted cutter change</b><table style='margin-top:4px'>{''.join(rows)}</table>"


class EquipmentCard(QWidget):
    clicked = Signal(str)
    count_sample = "8,888,888"  # the widest count of all machines, set by OverviewPage.show_machines

    def __init__(self):
        super().__init__()
        self.machine, self.selected, self._hover = None, False, False
        self.setFixedHeight(metrics().height)
        self.setMinimumWidth(CARD_MIN_W)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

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
        M = metrics()
        f = self.font()
        self._f_status, self._f_label = pixel_font(f, M.status), pixel_font(f, M.label)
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
        p.drawText(QRectF(right - label_w - 1, M.pill_y, label_w + 2, M.pill_h), RIGHT,
                   fm.elidedText(label, Qt.TextElideMode.ElideRight, label_w + 1))
        room = right - label_w - 12 - x
        size = M.name  # smaller on narrow cards, so the name is never cut off
        while size > 12 and pill_width(m.name, pixel_font(self.font(), size, True)) > room:
            size -= 1
        paint_pill(p, QRectF(x, M.pill_y, room, M.pill_h), m.name, colour, pixel_font(self.font(), size, True))

        # The counts as a table: a column each for Center, Upper and Final across the whole card, and
        # a row each for Top, Bottom and Module (config.COUNT_ROWS), its name on a line above the
        # numbers; a value the machine doesn't have leaves its place empty. Numbers are right-aligned
        # so their digits line up; a count at its limit (see data.count_limit) is in a red box. One text size on
        # every card, sized for the widest count of all machines (see count_font) on the narrowest
        # card (they can differ by a pixel).
        x = 14
        narrowest = min((c.width() for c in getattr(self.parentWidget(), "cards", ()) if c is not None), default=w)
        font = count_font(f, count_box_width(min(w, narrowest)), self.count_sample)
        plain = pixel_font(f, font.pixelSize())
        f_head, f_row = pixel_font(f, M.head), pixel_font(f, M.head)  # column names; row names, semi-bold
        f_row.setWeight(QFont.Weight.DemiBold)
        fm_head, fm_row = QFontMetricsF(f_head), QFontMetricsF(f_row)
        box_w = count_box_width(w)
        values = {address: v for address, _, v in m.counts} | (m.more or {})

        def column(i):  # left edge of column i
            return COUNT_MARGIN + i * (box_w + COUNT_GAP)

        def head_line(y, name, heads):
            """The row's name on the left; `heads` (column, text) right-aligned in their columns."""
            start = min((column(i) + box_w - COUNT_PAD - fm_head.horizontalAdvance(t) for i, t in heads), default=w)
            room = max(0, start - x - 6)
            p.setFont(f_row)
            p.setPen(INK_2)
            p.drawText(QRectF(x, y, room, M.head_h), LEFT, fm_row.elidedText(name, Qt.TextElideMode.ElideRight, room))
            p.setFont(f_head)
            p.setPen(MUTED)
            for i, text in heads:
                p.drawText(QRectF(column(i), y, box_w - COUNT_PAD, M.head_h), RIGHT, text)

        def numbers(y, counts, first=0, bold=False):
            for i, (address, _) in enumerate(counts, start=first):
                if address not in values:
                    continue
                value = values[address]
                text = "–" if value is None else format_number(value)
                if count_due(address, value):
                    pw = pill_width(text, font, COUNT_PAD)
                    paint_pill(p, QRectF(column(i) + box_w - pw, y + 2, pw, M.count_h - 4), text, "red", font,
                               COUNT_PAD)
                else:
                    p.setFont(font if bold else plain)
                    p.setPen(INK)
                    p.drawText(QRectF(column(i), y, box_w - COUNT_PAD, M.count_h), RIGHT, text)

        y = M.rows_y
        for r, (row, counts) in enumerate(config.COUNT_ROWS):
            if r:
                p.setPen(ROW_LINE)
                p.drawLine(QPointF(x, y), QPointF(right, y))
            heads = [(i, name.removesuffix(" Cutter")) for i, (_, name) in enumerate(config.CUTTERS)] if r == 0 else []
            head_line(y, row, heads)
            numbers(y + M.head_h, counts, bold=True)  # cutter counts (top, bottom, module) in bold
            y += M.block

        # Sepa Vulkollan under a line, OP and MC in the last columns.
        p.setPen(QColor(theme.BORDER))
        p.drawLine(QPointF(x, M.divider_y), QPointF(right, M.divider_y))
        first = max(0, len(config.CUTTERS) - len(config.SEPA_VULKOLLAN))
        head_line(M.sepa_y, "Sepa Vulkollan",
                  [(first + i, name.removeprefix("Sepa Vulkollan").strip())
                   for i, (_, name) in enumerate(config.SEPA_VULKOLLAN)])
        numbers(M.sepa_y + M.head_h, config.SEPA_VULKOLLAN, first)
        p.end()


class LegendCard(QWidget):
    """What the colours mean, as large as an equipment card."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(metrics().height)
        self.setMinimumWidth(CARD_MIN_W)

    def paintEvent(self, event):
        M = metrics()
        f = self.font()
        self._f_title, self._f_label, self._f_small = (
            pixel_font(f, M.title, True), pixel_font(f, M.label), pixel_font(f, M.small))
        ROW = M.row
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _frame(p, self, QColor(theme.BORDER), 1, QColor(theme.SURFACE))
        x, right = 14, self.width() - 14
        fm = QFontMetricsF(self._f_small)

        def heading(y, text):
            p.setFont(self._f_label)
            p.setPen(MUTED)
            p.drawText(QRectF(x, y, right - x, M.label_h), LEFT, text)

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
        p.drawText(QRectF(x, M.pill_y, right - x, M.pill_h), LEFT, "Legend")
        y = M.pill_y + M.pill_h
        heading(y, "Equipment status")
        y, half = y + M.heading, (right - x) / 2
        codes = status_codes()
        for i, (_, label, colour) in enumerate(codes):  # two per row
            entry(x + i % 2 * half, y + i // 2 * ROW, half - 4, colour, label)
        y += math.ceil(len(codes) / 2) * ROW + 10
        heading(y, "Limits")
        y += M.heading
        entry(x, y, right - x, "red", "Cutter", f"≥ {format_number(config.CUTTER_ALARM_COUNT)}")
        entry(x, y + ROW, right - x, "red", "Module", f"≥ {format_number(config.CUTTER_MODULE_ALARM_COUNT)}")
        p.end()


class SideCard(QFrame):
    """The card at the right of the equipment cards that holds the cutter changes when they go there
    (config.CUTTER_CHANGES_PLACE). It never makes the window wider: the overview page puts the cutter
    changes back in the detail panel when there is no room."""

    def __init__(self):
        super().__init__(objectName="card")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(SIDE_PAD, 14, SIDE_PAD, 14)
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

    def minimumSizeHint(self):
        return QSize(0, 0)


class OverviewPage(QWidget):
    def __init__(self):
        super().__init__()
        self.cards = {}       # EquipID -> EquipmentCard
        self.slots = []       # what is in each place of the grid, see arrange()
        self.machines = {}
        self.selected = None
        self.grid = CardGrid(COLUMNS, ROWS, CARD_MIN_W, metrics().height, spacing=SPACING)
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
        self.detail = DetailPanel()
        self.changes = self.detail.changes  # the cutter changes: in the detail panel or the side card
        self.changes.clicked.connect(self.select)
        # Top: the cards, and at their right the side card when the cutter changes go there (see
        # place_changes). Below: the detail panel, the full width.
        self.side = SideCard()
        self.side.hide()
        top = QHBoxLayout()
        top.setSpacing(SPACING)
        top.addWidget(self.scroll, 1)
        top.addWidget(self.side, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(SPACING)
        col.addLayout(top)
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
        height = metrics().height  # the text size may have changed in Settings
        if self.legend.height() != height:
            for card in (*self.cards.values(), self.legend):
                card.setFixedHeight(height)
            self.grid.set_cell_height(height)
        self.legend.update()  # the limits may have changed
        EquipmentCard.count_sample = widest_count(machines, self.font())
        for m in machines:
            self.cards[m.equip].set_machine(m)
        if self.selected not in self.machines and machines:
            # Start on the machine that needs attention most.
            self.selected = max(machines, key=lambda m: (COLOR_RANK.get(m.status[1], 0),
                                                         sum(p.level in WORN for p in m.parts))).equip
            self._show_selection(scroll=False)
        else:
            self.detail.show_machine(self.machines.get(self.selected))
        self.changes.show_machines(machines, self.selected)
        self._fit()

    def select(self, equip):
        if equip in self.machines:
            self.selected = equip
            self._show_selection()
            self.setFocus()

    def _show_selection(self, scroll=True):
        for equip, card in self.cards.items():
            card.set_selected(equip == self.selected)
        self.changes.set_selected(self.selected)
        self.detail.show_machine(self.machines.get(self.selected))
        if scroll and self.selected in self.cards:
            self.scroll.ensureWidgetVisible(self.cards[self.selected], 0, 0)

    def _fit(self):
        """Grid as tall as its rows (at least three), but leave room for the detail panel; scroll if
        they don't fit."""
        rows = max(ROWS, math.ceil(len(self.grid.cards) / COLUMNS))
        card_h = metrics().height
        content = rows * card_h + (rows - 1) * SPACING
        detail_h = self.detail.sizeHint().height()
        room = self.height() - detail_h - SPACING
        height = max(min(content, room), min(content, card_h))
        self.scroll.setFixedHeight(height)
        self.side.setFixedHeight(height)  # as tall as the cards

    def place_changes(self):
        """The cutter changes at the right of the cards (SIDE_W wide when there is room) if the
        settings say so and they fit next to six cards across; otherwise in the detail panel."""
        room = self.width() - self.scroll.minimumWidth() - SPACING
        side = config.CUTTER_CHANGES_PLACE == 2 and room >= NARROW_MIN_W + 2 * SIDE_PAD
        if side != (self.changes.parentWidget() is self.side):
            if side:
                self.side.show()
                self.detail.hold_changes(False)
                self.changes.set_narrow(True)
                self.side.box.addWidget(self.changes)
            else:
                self.side.box.removeWidget(self.changes)
                self.detail.hold_changes(True)
                self.side.hide()
        self.scroll.setMaximumWidth(self.width() - SPACING - min(SIDE_W, room) if side else QWIDGETSIZE_MAX)
        self._fit()  # the detail panel's height may have changed

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_changes()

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
