"""Overview page: one card per machine (status, cutter counts, time left per part group), and below
them the detail panel of the selected machine."""
import html
import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from src import config, theme
from src.data import cutter_due, cutter_hours_left, format_minutes, format_number, predicted_change, status_codes
from src.detail_panel import WORN, DetailPanel
from src.status import COLORS, LEVEL_COLORS, paint_pill, paint_swatch, pill_width
from src.today_card import TODAY_MIN_W, TODAY_W, TodayCard
from src.widgets import LEFT, RIGHT, CardGrid, pixel_font

# What each part group shows on a card, and in how many rows:
#   electrodes and SRS: the two in use (see config.IN_USE); a group of one or two parts (PET): all
#   of them; any other group: the part with the least time left.
GROUP_MODES = ["in_use" if any(a in config.IN_USE_PARTS for a, _ in parts) else "all" if len(parts) <= 2
               else "soonest" for _, parts in config.PART_GROUPS]
GROUP_ROWS = [1 if mode == "soonest" else 2 if mode == "in_use" else len(parts)
              for mode, (_, parts) in zip(GROUP_MODES, config.PART_GROUPS)]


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
        self.label_y, self.label_h = self.pill_y + self.pill_h + 4, px(17)  # "Center", "Upper", "Final"
        self.count_y, self.count_h = self.label_y + self.label_h, px(28)    # cutter counts
        self.parts_top = self.count_y + self.count_h + 5
        self.row = px(20)        # one part row
        self.group_w = px(84)    # "Electrode", "SRS", "PET" column
        self.heading = px(18)    # legend: a heading's height with the gap under it
        self.height = self.parts_top + self.row * sum(GROUP_ROWS) + 8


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
LEGEND = "legend"  # the legend's place in config.LAYOUTS
QWIDGETSIZE_MAX = 16777215  # Qt's "no maximum size"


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


COUNT_PAD = 4     # padding of the red box around a cutter count at the limit
COUNT_GAP = 4     # between two count columns' red boxes
COUNT_MARGIN = 10  # card edge to the first and last red box (numbers then start at x = 14)


def widest_count(machines, base):
    """The cutter count text, over all machines, that takes the most room (sizes the counts on every
    card alike)."""
    fm = QFontMetricsF(pixel_font(base, 20, True))
    texts = [format_number(v) for m in machines for _, _, v in m.counts if v is not None]
    return max(texts, key=fm.horizontalAdvance, default="–")


def count_box_width(card_w):
    """Width of one cutter count column on a card: the room for its red box."""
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
        self._f_small, self._f_pill = pixel_font(f, M.small), pixel_font(f, M.small, True)
        ROW = M.row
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

        # The cutter counts side by side, each in its own column on every card (a cutter the machine
        # doesn't have leaves its column empty); a count at the limit is in a red box. One text size
        # on every card (see count_font). Each column is as wide as a red box can be; the boxes may
        # reach into the card's side margins, the numbers start in line with the text below.
        x = 14
        box_w = count_box_width(w)
        column = {address: i for i, (address, _) in enumerate(config.CUTTERS)}
        # Sized for the narrowest card in the grid (they can differ by a pixel), so all get the same.
        narrowest = min((c.width() for c in getattr(self.parentWidget(), "cards", ()) if c is not None), default=w)
        font = count_font(self.font(), count_box_width(min(w, narrowest)), self.count_sample)
        for address, name, value in m.counts:
            text = "–" if value is None else format_number(value)
            box_x = COUNT_MARGIN + column[address] * (box_w + COUNT_GAP)
            cx, text_w = box_x + COUNT_PAD, box_w - 2 * COUNT_PAD
            p.setFont(self._f_label)
            p.setPen(MUTED)
            p.drawText(QRectF(cx, M.label_y, box_w - COUNT_PAD, M.label_h), LEFT, name.removesuffix(" Cutter"))
            if cutter_due(value):
                paint_pill(p, QRectF(box_x, M.count_y + 1, pill_width(text, font, COUNT_PAD), M.count_h - 2),
                           text, "red", font, COUNT_PAD)
            else:
                p.setFont(font)
                p.setPen(INK)
                p.drawText(QRectF(cx, M.count_y, text_w + 1, M.count_h), LEFT, text)

        # Part groups (see GROUP_MODES): the electrodes and SRS in use, all PET parts; and their times.
        name_x = x + M.group_w
        y = M.parts_top
        fm = QFontMetricsF(self._f_small)
        for g, rows, mode in zip(m.groups, GROUP_ROWS, GROUP_MODES):
            p.setFont(self._f_small)
            p.setPen(INK_2)
            p.drawText(QRectF(x, y, M.group_w, ROW), LEFT, g.name)
            shown = (g.in_use[:rows] if mode == "in_use" else g.parts[:rows] if mode == "all" else []) or [g.soonest]
            lines = []  # (part, time text, worn, room left for the name)
            for part in shown:
                text = format_minutes(part.minutes) if part else "–"
                worn = part is not None and part.level in WORN
                time_w = pill_width(text, self._f_pill, 6) if worn else fm.horizontalAdvance(text)
                lines.append((part, text, worn, right - time_w - name_x - 6))
            # Names in full, or all short ("U2") when one of them doesn't fit, or none at all when
            # even a short one doesn't (very narrow cards).
            def fits(form):
                return all(part is None or fm.horizontalAdvance(form(part.name)) <= room
                           for part, _, _, room in lines)
            full = fits(str)
            names = full or fits(short_name)
            for part, text, worn, room in lines:
                if worn:
                    pw = pill_width(text, self._f_pill, 6)
                    paint_pill(p, QRectF(right - pw, y + 1, pw, ROW - 2), text, LEVEL_COLORS[part.level],
                               self._f_pill, 6)
                else:
                    p.setFont(self._f_small)
                    p.setPen(INK)
                    p.drawText(QRectF(x, y, right - x, ROW), RIGHT, text)
                if part is not None and names:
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
        self.detail = DetailPanel(events)
        # Left: the cards above the detail panel. Right: the cutter changes of today (see _place_today).
        self.left = QWidget()
        col = QVBoxLayout(self.left)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(SPACING)
        col.addWidget(self.scroll)
        col.addWidget(self.detail)
        col.addStretch(1)
        self.today = TodayCard()
        self.today.clicked.connect(self.select)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING)
        row.addWidget(self.left, 1)
        row.addWidget(self.today, 0, Qt.AlignmentFlag.AlignTop)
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
        self.today.show_machines(machines, self.selected)
        self._fit()

    def select(self, equip):
        if equip in self.machines:
            self.selected = equip
            self._show_selection()
            self.setFocus()

    def _show_selection(self, scroll=True):
        for equip, card in self.cards.items():
            card.set_selected(equip == self.selected)
        self.today.set_selected(self.selected)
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
        self.today.set_height(height + SPACING + detail_h)  # ends with the detail panel

    def _place_today(self):
        """The cutter-changes card at the right, as wide as TODAY_W when there is room; hidden when
        six cards across and it don't fit (small screens). It never makes the window wider."""
        room = self.width() - self.left.minimumSizeHint().width() - SPACING
        show = room >= TODAY_MIN_W
        self.today.setVisible(show)
        self.left.setMaximumWidth(self.width() - SPACING - min(TODAY_W, room) if show else QWIDGETSIZE_MAX)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_today()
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
