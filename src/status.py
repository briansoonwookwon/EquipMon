"""Status colours, and the filled boxes ("pills") that show a label in them."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from src import theme

COLORS = {
    "blue": QColor("#1f6fd6"),
    "green": QColor("#0ca30c"),
    "orange": QColor("#f08c1a"),
    "red": QColor("#d03b3b"),
    "gray": QColor("#8a94a6"),  # D35002 value not in STATUS_CODES or no value; events that need no action
}
LEVEL_COLORS = {"soon": "orange", "now": "red"}  # parts due for replacement
INK = QColor(theme.INK)
DARK_INK = QColor("#0b1220")


def color(name):
    return COLORS.get(name, COLORS["gray"])


def _luminance(c):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(c.red()) + 0.7152 * channel(c.green()) + 0.0722 * channel(c.blue())


def ink_on(fill):
    """White or dark text, whichever reads better on `fill`."""
    lum = _luminance(fill)
    return QColor("#ffffff") if 1.05 / (lum + 0.05) >= (lum + 0.05) / (_luminance(DARK_INK) + 0.05) else DARK_INK


def paint_swatch(p, center, name, size=10.0):
    """A small filled square in a status colour."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color(name))
    p.drawRoundedRect(QRectF(center.x() - size / 2, center.y() - size / 2, size, size), size / 5, size / 5)
    p.restore()


def pill_width(text, font, pad=8):
    return QFontMetricsF(font).horizontalAdvance(text) + 2 * pad


def paint_pill(p, rect, text, name, font, pad=8):
    """`text` in a box filled with colour `name`, at the left of `rect` and vertically centred."""
    fill = color(name)
    box = QRectF(rect.left(), rect.top(), min(pill_width(text, font, pad), rect.width()), rect.height())
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(box, 4, 4)
    p.setFont(font)
    p.setPen(ink_on(fill))
    p.drawText(box, Qt.AlignmentFlag.AlignCenter,
               QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, box.width() - 2 * pad + 2))
    p.restore()
    return box


def paint_status(p, rect, label, name, font, height=20):
    """A status pill, vertically centred in `rect` (table cells, event lists)."""
    h = min(height, rect.height())
    return paint_pill(p, QRectF(rect.left(), rect.center().y() - h / 2, rect.width(), h), label, name, font, 7)


class StatusChip(QWidget):
    """A pill as a widget. Without a colour, the label is plain text."""

    def __init__(self, pixel_size=13, bold=True, pad=8, height=22):
        super().__init__()
        self._label, self._color = "", None
        self._pad, self._height = pad, height
        self._font = QFont(self.font())
        self._font.setPixelSize(pixel_size)
        self._font.setBold(bold)

    def set_status(self, label, name=None):
        if (label, name) != (self._label, self._color):
            self._label, self._color = label, name
            self.updateGeometry()
            self.update()

    def label(self):
        return self._label

    def color_name(self):
        return self._color

    def sizeHint(self):
        return QSize(int(pill_width(self._label, self._font, self._pad)) + 2, self._height)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        if not self._label:
            return
        p = QPainter(self)
        rect = QRectF(self.rect())
        if self._color:
            paint_pill(p, QRectF(0, (rect.height() - self._height) / 2, rect.width(), self._height),
                       self._label, self._color, self._font, self._pad)
        else:
            p.setFont(self._font)
            p.setPen(INK)
            p.drawText(rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._label)
        p.end()
