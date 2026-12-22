"""Detail panel: the selected machine (status, cutter counts, time left on each part), and the
cutter changes of all machines."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from src import config, theme
from src.data import cutter_due, format_minutes, format_number, format_time
from src.status import COLORS, LEVEL_COLORS, StatusChip, paint_pill, pill_width
from src.today_card import CutterChanges
from src.widgets import LEFT, RIGHT, pixel_font

INK, MUTED = QColor(theme.INK), QColor(theme.MUTED)
IN_USE = QColor(theme.ACCENT)
CENTER = Qt.AlignmentFlag.AlignCenter
WORN = tuple(LEVEL_COLORS)  # levels of parts due for replacement


class PartTile(QWidget):
    """One part: its name and the time left (in an orange/red box when due for replacement); a
    blue outline when the part is in use."""

    def __init__(self, name):
        super().__init__()
        self.name, self.part = name, None
        self.siblings = [self]  # all part tiles: the font is sized to fit the narrowest one
        self.setMinimumSize(56, 56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._f_name = pixel_font(self.font(), 12)

    def sizeHint(self):
        return QSize(84, 56)

    def set_part(self, part):
        self.part = part
        exact = "no value" if part.minutes is None else f"{format_minutes(part.minutes)} left"
        self.setToolTip(f"{part.label}\n{exact}" + ("\nIn use" if part.in_use else ""))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        part = self.part
        if part is not None and part.in_use:
            p.setPen(QPen(IN_USE, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 5, 5)
        p.setFont(self._f_name)
        p.setPen(INK)
        p.drawText(QRectF(0, 3, w, 18), CENTER, self.name)
        text = format_minutes(part.minutes) if part else "–"
        worn = part is not None and part.level in WORN
        # The time in full, in a smaller font when tiles are narrow. Sized for a typical time
        # ("88,888 min") in the narrowest tile, so all the times get the same font.
        size, pad = (15, 8) if worn else (17, 0)
        sample = text if len(text) > len("88,888 min") else "88,888 min"
        fit = min((t.width() for t in self.siblings if t.isVisible()), default=w)
        while size > 9 and pill_width(sample, pixel_font(self.font(), size, True), 8) > fit - 6:
            size -= 1
        font = pixel_font(self.font(), size, True)
        if worn:
            pw = min(pill_width(text, font, pad), w - 6)
            paint_pill(p, QRectF((w - pw) / 2, 25, pw, 26), text, LEVEL_COLORS[part.level], font, pad)
        else:
            p.setFont(font)
            p.setPen(INK)
            p.drawText(QRectF(0, 25, w, 26), CENTER, text)
        p.end()


class CutterTile(QWidget):
    """Name on the left, the count on the right (smaller when the tile is narrow; in a red box at
    the limit)."""

    def __init__(self, name):
        super().__init__()
        self.name, self.text, self.due = name, "–", False
        self.setMinimumSize(150, 54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._f_name = pixel_font(self.font(), 13)
        self._base = self.font()

    def sizeHint(self):
        return QSize(260, 54)

    def set_value(self, value):
        text, due = ("–" if value is None else format_number(value)), cutter_due(value)
        self.setToolTip(f"Limit {format_number(config.CUTTER_ALARM_COUNT)} reached" if due else "")
        if (text, due) != (self.text, self.due):
            self.text, self.due = text, due
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(theme.BORDER))
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(rect, 6, 6)
        x, right = 14, self.width() - 14
        name_w = QFontMetricsF(self._f_name).horizontalAdvance(self.name)
        p.setFont(self._f_name)
        p.setPen(QColor(theme.INK_2))
        p.drawText(QRectF(x, 0, name_w + 2, self.height()), LEFT, self.name)
        pad = 8 if self.due else 0
        size = 24
        while size > 14 and pill_width(self.text, pixel_font(self._base, size, True), pad) > right - x - name_w - 12:
            size -= 1
        font = pixel_font(self._base, size, True)
        if self.due:
            pw = pill_width(self.text, font, pad)
            paint_pill(p, QRectF(right - pw + 4, (self.height() - 34) / 2, pw, 34), self.text, "red", font, pad)
        else:
            p.setFont(font)
            p.setPen(INK)
            p.drawText(QRectF(x, 0, right - x, self.height()), RIGHT, self.text)
        p.end()


class PartGroupBox(QFrame):
    def __init__(self, name, parts):
        super().__init__(objectName="tile")
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 8, 10, 6)
        col.setSpacing(6)
        col.addWidget(QLabel(name, objectName="groupTitle"))
        row = QHBoxLayout()
        row.setSpacing(2)
        self.by_address = {address: PartTile(part) for address, part in parts}
        self.tiles = list(self.by_address.values())
        for tile in self.tiles:
            row.addWidget(tile)
        col.addLayout(row)

    def set_group(self, group):
        """Show the group's parts; tiles of parts this machine doesn't use are hidden."""
        shown = {part.address: part for part in group.parts}
        for address, tile in self.by_address.items():
            tile.setVisible(address in shown)
            if address in shown:
                tile.set_part(shown[address])


def _title(text, note):
    """A heading with a note next to it; note: text or a QLabel."""
    widget = QWidget()
    row = QHBoxLayout(widget)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    row.addWidget(QLabel(text, objectName="panelTitle"))
    row.addWidget(note if isinstance(note, QLabel) else QLabel(note, objectName="subtle"))
    row.addStretch()
    return widget


def _swatch(level):
    return f'<span style="color:{COLORS[LEVEL_COLORS[level]].name()}">■</span>'


class DetailPanel(QFrame):
    def __init__(self):
        super().__init__(objectName="card")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.equip = None
        grid = QGridLayout(self)
        grid.setContentsMargins(18, 14, 18, 14)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(8)

        # Left: name in its status colour, and the numbers that need attention.
        info = QWidget()
        info.setFixedWidth(220)
        col = QVBoxLayout(info)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.name = StatusChip(pixel_size=24, pad=12, height=40)
        col.addWidget(self.name, 0, Qt.AlignmentFlag.AlignLeft)
        col.addSpacing(14)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(7)
        self.status = QLabel("–", objectName="infoValue")
        self.updated = QLabel("–", objectName="infoValue")
        self.replace_now = StatusChip(13, height=20)
        self.replace_soon = StatusChip(13, height=20)
        rows = (("Status", self.status), ("Last update", self.updated),
                ("Replace now", self.replace_now), ("Replace soon", self.replace_soon))
        for r, (label, widget) in enumerate(rows):
            form.addWidget(QLabel(label, objectName="infoLabel"), r, 0)
            form.addWidget(widget, r, 1, Qt.AlignmentFlag.AlignLeft)
        form.setColumnStretch(1, 1)
        col.addLayout(form)
        col.addStretch()
        grid.addWidget(info, 0, 0, 4, 1)

        # Middle: cutter counts above the time left on every part.
        grid.addWidget(_title("Cutter count", "usage"), 0, 1)
        cutters = QHBoxLayout()
        cutters.setSpacing(10)
        self.cutters = {a: CutterTile(name) for a, name in config.CUTTERS}
        for tile in self.cutters.values():
            cutters.addWidget(tile)
        grid.addLayout(cutters, 1, 1)
        self.limits = QLabel(objectName="subtle")
        self.show_limits()
        grid.addWidget(_title("Remaining time", self.limits), 2, 1)
        groups = QHBoxLayout()
        groups.setSpacing(10)
        self.groups = []
        for name, parts in config.PART_GROUPS:
            box = PartGroupBox(name, parts)
            self.groups.append(box)
            groups.addWidget(box, len(parts))
        grid.addLayout(groups, 3, 1)
        tiles = [tile for box in self.groups for tile in box.tiles]
        for tile in tiles:
            tile.siblings = tiles

        # Right: the cutter changes of all machines (the overview page fills them in, and may move
        # them to the right of the equipment boxes: see hold_changes).
        self.grid = grid
        self.changes = CutterChanges()
        grid.setColumnStretch(1, 5)
        self.hold_changes(True)

    def hold_changes(self, hold):
        """Show the cutter changes in the right column, or leave it out (they are shown elsewhere;
        the middle column then takes the room)."""
        if hold:
            self.changes.set_narrow(False)
            self.grid.addWidget(self.changes, 0, 2, 4, 1)
        else:
            self.grid.removeWidget(self.changes)
        self.grid.setColumnStretch(2, 3 if hold else 0)

    def show_limits(self):
        """The colour key of the remaining times (again when the settings change)."""
        self.limits.setText(
            f"{_swatch('soon')} ≤ {format_minutes(config.REPLACE_SOON_MINUTES)} replace soon&nbsp;&nbsp;&nbsp;"
            f"{_swatch('now')} ≤ {format_minutes(config.REPLACE_NOW_MINUTES)} replace now&nbsp;&nbsp;&nbsp;"
            f'<span style="color:{theme.ACCENT}; font-size:17px; font-weight:600">□</span> in use')

    def show_machine(self, m):
        if m is None:
            return
        self.equip = m.equip
        self.name.set_status(m.name, m.status[1])
        self.status.setText(m.status[0])
        self.updated.setText(format_time(m.updated) or "–")
        for chip, level in ((self.replace_now, "now"), (self.replace_soon, "soon")):
            parts = sorted((p for p in m.parts if p.level == level), key=lambda p: p.minutes)
            if parts:
                chip.set_status(f"{len(parts)} material" + ("s" if len(parts) > 1 else ""), LEVEL_COLORS[level])
            else:
                chip.set_status("None")
            chip.setToolTip("\n".join(f"{p.label}: {format_minutes(p.minutes)} left" for p in parts))
        for address, _, value in m.counts:
            self.cutters[address].set_value(value)
        used = {address for address, _, _ in m.counts}
        for address, tile in self.cutters.items():
            tile.setVisible(address in used)  # cutters this machine doesn't have are hidden
        for box, group in zip(self.groups, m.groups):
            box.set_group(group)
