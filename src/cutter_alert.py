"""Popup when cutters are predicted to need changing soon (config.CUTTER_POPUP_MINUTES).

Each cutter pops up once: again only after it was changed (its predicted change then moves out of
the time window) and comes due again. While the popup is open it is kept up to date.
"""
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from src import config, theme
from src.data import cutter_changes
from src.status import COLORS
from src.today_card import ROW_H, ChangeList

VISIBLE_ROWS = 6  # more than this: the list scrolls


class CutterAlert(QDialog):
    machine_opened = Signal(str)  # EquipID of a clicked row

    def __init__(self, parent):
        super().__init__(parent, objectName="alertDialog")
        self.setWindowTitle("Cutter change soon")
        self.setModal(False)
        self._alerted = set()  # (EquipID, cutter name) already shown, while still due soon
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 16, 0, 14)
        col.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(20, 0, 20, 0)
        red = COLORS["red"].name()
        head.addWidget(QLabel(f'<span style="color:{red}">■</span>&nbsp; Cutter change soon',
                              objectName="panelTitle"))
        head.addStretch()
        self.count = QLabel(objectName="badge")
        head.addWidget(self.count, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(head)
        self.note = QLabel(objectName="subtle", wordWrap=True)
        self.note.setContentsMargins(20, 6, 20, 12)
        col.addWidget(self.note)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.BORDER};")
        col.addWidget(line)

        self.list = ChangeList()
        self.list.clicked.connect(self.machine_opened)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setObjectName("scrollViewport")
        self.scroll.setWidget(self.list)
        col.addWidget(self.scroll)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(20, 12, 20, 0)
        buttons.addWidget(QLabel("Click a row to open its machine.", objectName="subtle"))
        buttons.addStretch()
        close = QPushButton("OK", objectName="primaryButton", default=True)
        close.clicked.connect(self.close)
        buttons.addWidget(close)
        col.addLayout(buttons)
        self.setFixedWidth(440)

    def check(self, machines, now=None):
        """After each refresh: pop up for cutters newly due soon; keep an open popup up to date."""
        now = now or datetime.now()
        minutes = config.CUTTER_POPUP_MINUTES
        changes = cutter_changes(machines, now, minutes / 60) if minutes else []
        due = {(c.machine.equip, c.name) for c in changes}
        new = [c for c in changes if (c.machine.equip, c.name) not in self._alerted]
        self._alerted = due  # changed cutters drop out, so they pop up again next time
        if new:
            self._show(changes, minutes, now, new)
            if not self.isVisible():
                self.show()
            self.raise_()
            self.activateWindow()
            QApplication.beep()
            QApplication.alert(self.parentWidget())  # flashes the taskbar button when in the background
        elif self.isVisible():
            self._show(changes, minutes, now, [])

    def _show(self, changes, minutes, now, new):
        self.list.set_changes(changes, None, now.date(),
                              f"No cutters predicted to need changing\nin the next {minutes} min")
        self.scroll.setFixedHeight(max(1, min(len(changes), VISIBLE_ROWS)) * ROW_H)
        self.count.setText(str(len(changes)))
        text = f"Predicted to need changing within {minutes} min, or at the life count already."
        if new:
            names = ", ".join(f"{c.machine.name} {c.name.removesuffix(' Cutter')}" for c in new[:4])
            more = f" and {len(new) - 4} more" if len(new) > 4 else ""
            text += f"<br><b>New:</b> {names}{more}"
        self.note.setText(text)
        self.adjustSize()
