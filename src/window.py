"""Main window: header (pages, what needs changing, last update, connection) and the pages."""
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QSize, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src import config, settings, theme
from src.cutter_alert import CutterAlert
from src.data import Fetcher, format_minutes, format_number, summarize
from src.events import EventLog, EventsPage
from src.history import HISTORY_FILE, History
from src.monthly_page import MonthlyPage
from src.overview_page import OverviewPage
from src.status import LEVEL_COLORS, color

OVERVIEW, EVENTS, MONTHLY = range(3)
BADGES = {  # state -> (colour, text)
    "CONNECTING": ("gray", "Connecting"),
    "LIVE": ("green", "Live"),
    "OFFLINE": ("red", "Offline"),
    "DEMO": ("orange", "Demo data"),
}
# equipmon.png sits next to main.py; inside the exe it is unpacked to sys._MEIPASS (see main.spec).
LOGO_FILE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "equipmon.png"
LOGO_HEIGHT = 44


def _load_logo():
    """equipmon.png with its transparent border cut off, or None if the file is missing."""
    image = QImage(str(LOGO_FILE))
    if image.isNull():
        return None
    # Find the drawing on a small copy (fast), then crop the full-size image to it.
    small = image.scaled(128, 128, Qt.AspectRatioMode.KeepAspectRatio).convertToFormat(QImage.Format.Format_ARGB32)
    xs, ys = [], []
    for y in range(small.height()):
        for x in range(small.width()):
            if small.pixelColor(x, y).alpha() > 40:
                xs.append(x)
                ys.append(y)
    if not xs:
        return image
    k = image.width() / small.width()
    left, top = max(0, int((min(xs) - 1) * k)), max(0, int((min(ys) - 1) * k))
    right, bottom = min(image.width(), int((max(xs) + 2) * k)), min(image.height(), int((max(ys) + 2) * k))
    return image.copy(QRect(left, top, right - left, bottom - top))


def _logo_pixmap(image, height):
    dpr = QApplication.primaryScreen().devicePixelRatio()
    pixmap = QPixmap.fromImage(image.scaledToHeight(round(height * dpr), Qt.TransformationMode.SmoothTransformation))
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def _icon(draw):
    """A 16x16 line icon; draw(painter) draws it."""
    pixmap = QPixmap(32, 32)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(theme.INK_2), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    draw(p)
    p.end()
    return QIcon(pixmap)


def _draw_fullscreen(p):
    for (x, y), (dx, dy) in (((2, 2), (1, 1)), ((14, 2), (-1, 1)), ((14, 14), (-1, -1)), ((2, 14), (1, -1))):
        p.drawPolyline([QPointF(x, y + 4 * dy), QPointF(x, y), QPointF(x + 4 * dx, y)])


def _draw_settings(p):
    """Three sliders."""
    for y, knob in ((3, 10.5), (8, 5), (13, 10.5)):
        p.drawLine(QPointF(1.5, y), QPointF(knob - 2, y))
        p.drawLine(QPointF(knob + 2, y), QPointF(14.5, y))
        p.drawEllipse(QPointF(knob, y), 1.7, 1.7)


class MainWindow(QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.snapshot = None  # the last one received
        self.setWindowTitle("EquipMon" + (" - demo data" if demo else ""))
        area = QApplication.primaryScreen().availableGeometry()  # fit small screens (e.g. 1366x768)
        self.resize(min(1600, area.width() - 40), min(960, area.height() - 40))

        central = QWidget(objectName="central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header: logo, title, pages, what needs changing, last update, connection, settings, full screen.
        header = QFrame(objectName="header")
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(6)
        logo = _load_logo()
        self.logo = QLabel()
        if logo is not None:
            self.logo.setPixmap(_logo_pixmap(logo, LOGO_HEIGHT))
            self.setWindowIcon(QIcon(QPixmap.fromImage(logo)))  # title bar and taskbar too
            row.addWidget(self.logo)
            row.addSpacing(8)
        row.addWidget(QLabel(config.APP_TITLE, objectName="appTitle"))
        row.addSpacing(28)
        self.nav = QButtonGroup(self)
        for page, text in ((OVERVIEW, "Overview"), (EVENTS, "Events"), (MONTHLY, "Monthly")):
            button = QPushButton(text, objectName="navButton", checkable=True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setChecked(page == OVERVIEW)
            self.nav.addButton(button, page)
            row.addWidget(button)
        row.addStretch()
        self.cutters_due = QLabel(objectName="headerCount")
        self.parts_due = QLabel(objectName="headerCount")
        for label in (self.cutters_due, self.parts_due):
            row.addWidget(label)
            row.addSpacing(18)
        self._show_counts([])
        self.last_update = QLabel("Last update: –", objectName="lastUpdate")
        row.addWidget(self.last_update)
        row.addSpacing(12)
        self.badge = QLabel(objectName="badge")
        row.addWidget(self.badge)
        row.addSpacing(6)
        for draw, tip, action in ((_draw_settings, "Settings", self.open_settings),
                                  (_draw_fullscreen, "Full screen (F11)", self.toggle_fullscreen)):
            button = QPushButton(objectName="iconButton", icon=_icon(draw), iconSize=QSize(16, 16))
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(action)
            row.addWidget(button)
        root.addWidget(header)
        QShortcut(QKeySequence(Qt.Key.Key_F11), self, self.toggle_fullscreen)

        body = QVBoxLayout()
        body.setContentsMargins(16, 14, 16, 16)
        body.setSpacing(12)
        root.addLayout(body, 1)
        self.error_banner = QLabel(objectName="errorBanner", wordWrap=True)
        self.error_banner.hide()
        body.addWidget(self.error_banner)

        self.events = EventLog()
        self.history = History(":memory:" if demo else HISTORY_FILE)  # demo data is not saved
        self.overview = OverviewPage()
        self.events_page = EventsPage(self.events, self.history)
        self.monthly = MonthlyPage(self.history)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.overview)
        self.pages.addWidget(self.events_page)
        self.pages.addWidget(self.monthly)
        body.addWidget(self.pages, 1)
        self.nav.idToggled.connect(self._show_page)
        self.events_page.machine_opened.connect(self.open_machine)
        self.cutter_alert = CutterAlert(self)
        self.cutter_alert.machine_opened.connect(self.open_machine)

        self._set_badge("CONNECTING")
        self.fetcher = Fetcher()
        self.fetcher.finished.connect(self._show_result)
        self.fetcher.failed.connect(self._show_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.fetcher.start)

    def start(self):
        self.timer.start(config.REFRESH_SECONDS * 1000)
        self.fetcher.start()  # first query right away, not after the first interval

    def _set_badge(self, state):
        name, text = BADGES[state]
        self.badge.setText(f'<span style="color:{color(name).name()}">■</span>&nbsp; {text}')

    def _show_counts(self, machines):
        """Cutters and cutter modules whose count reached the limit, and materials with little time left."""
        cutters = [(m, name, v) for m in machines for name, v in m.cutters_due]
        parts = sorted(((m, p) for m in machines for p in m.parts if p.level in LEVEL_COLORS),
                       key=lambda mp: mp[1].minutes)
        soon = format_minutes(config.REPLACE_SOON_MINUTES)
        for label, colour, text, count, tip in (
            (self.cutters_due, "red", "Cutters to change", len(cutters),
             f"Cutter count at or above {format_number(config.CUTTER_ALARM_COUNT)}, cutter module count "
             f"at or above {format_number(config.CUTTER_MODULE_ALARM_COUNT)}:\n"
             + "\n".join(f"{m.name} {name}: {format_number(v)}" for m, name, v in cutters)),
            (self.parts_due, "orange", f"Materials ≤ {soon}", len(parts),
             f"Materials with {soon} or less left:\n"
             + "\n".join(f"{m.name} {p.label}: {format_minutes(p.minutes)}" for m, p in parts)),
        ):
            label.setText(f'<span style="color:{color(colour).name()}">■</span>&nbsp; {text}&nbsp;&nbsp;'
                          f'<span style="color:{theme.INK}; font-size:17px; font-weight:700">{count}</span>')
            label.setToolTip(tip.strip())

    @Slot()
    def open_settings(self):
        if settings.SettingsDialog(self).exec():
            self.apply_settings()

    def apply_settings(self):
        """Use changed settings right away, on the values already on screen too."""
        self.overview.detail.show_limits()
        self.overview.place_changes()
        self._show_machines(summarize(self.snapshot) if self.snapshot else [])
        self.start()

    @Slot()
    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.showMaximized()
            return
        super().keyPressEvent(event)

    @Slot(str)
    def open_machine(self, equip):
        self.nav.button(OVERVIEW).setChecked(True)
        self.overview.select(equip)

    @Slot(int, bool)
    def _show_page(self, page, on):
        if on:
            self.pages.setCurrentIndex(page)
            if page == MONTHLY:
                self.monthly.refresh()

    def record(self, t, snapshot, machines=None):
        """Adds one refresh to the event log and the cutter change history (also used to pre-fill
        demo data)."""
        machines = machines if machines is not None else summarize(snapshot)
        self.history.add_events(self.events.update(t, machines))
        if self.history.update(t, machines) and self.pages.currentIndex() == MONTHLY:
            self.monthly.refresh()

    def closeEvent(self, event):
        self.timer.stop()
        self.history.close()  # saves the last counts
        super().closeEvent(event)

    @Slot(object)
    def _show_result(self, snapshot):
        self._set_badge("DEMO" if self.demo else "LIVE")
        self.error_banner.hide()
        now = datetime.now()
        self.snapshot = snapshot
        machines = summarize(snapshot)
        self.record(now.timestamp(), snapshot, machines)
        self._show_machines(machines)
        self.last_update.setText(f"Last update: {now:%Y-%m-%d %H:%M:%S}")

    def _show_machines(self, machines):
        self._show_counts(machines)
        self.overview.show_machines(machines)
        self.cutter_alert.check(machines)

    @Slot(str)
    def _show_error(self, message):
        # Keep the last values on screen; the timer retries on the next tick.
        self._set_badge("OFFLINE")
        self.error_banner.setText(
            f"Database error: {message} — showing last known values, "
            f"retrying every {config.REFRESH_SECONDS}s."
        )
        self.error_banner.show()


def run(demo=False):
    app = QApplication(sys.argv)
    app.setApplicationName("EquipMon")
    theme.apply(app)
    settings.load()
    window = MainWindow(demo)
    if demo:
        from src import demo as demo_data
        demo_data.install(window)
    window.showMaximized()
    window.start()
    sys.exit(app.exec())
