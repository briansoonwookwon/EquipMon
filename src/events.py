"""Events noticed while the app runs (materials and cutters changed), and the Events page that lists
them. The events are also saved in history.db (see history.py), and the Events page downloads a
month of them as a text file."""
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    QStandardPaths,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
)

from src import theme
from src.data import format_minutes
from src.status import paint_status, pill_width
from src.widgets import LEFT, RIGHT, STATUS_ROLE, make_table, pixel_font

COLUMNS = ("Time", "Equipment", "Event", "Detail")
COLUMN_TIME, COLUMN_EQUIP, COLUMN_EVENT, COLUMN_DETAIL = range(4)
COLUMN_WIDTHS = (128, 110, 150)  # the last column takes the rest
EQUIP_ROLE = Qt.ItemDataRole.UserRole + 2  # EquipID of an event's machine
MAX_EVENTS = 5000
REPLACED_JUMP = 60  # time left going up by this many minutes means the part was replaced


def compare(old, new):
    """[(colour, event, detail)] for the parts and cutters changed between two summaries of one
    machine: a part's time left jumping up, a cutter count going down."""
    events = []
    before = {p.address: p for p in old.parts}
    for part in new.parts:
        was = before.get(part.address)
        if was is None or was.minutes is None or part.minutes is None:
            continue
        if part.minutes - was.minutes >= REPLACED_JUMP:
            events.append(("gray", "Material changed",
                           f"{part.label}: {format_minutes(was.minutes)} → {format_minutes(part.minutes)} left"))
    counts = {a: v for a, _, v in old.counts}
    for address, name, value in new.counts:
        was = counts.get(address)
        if was is not None and value is not None and value < was:
            events.append(("gray", "Cutter changed", f"{name}: {was:,.0f} → {value:,.0f}"))
    return events


class EventLog(QAbstractTableModel):
    """Newest first; kept in memory while the app runs."""

    def __init__(self):
        super().__init__()
        self.rows = []    # (t, equip, name, colour, event, detail)
        self._last = {}   # EquipID -> Machine of the previous refresh

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        t, equip, name, colour, event, detail = self.rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (time.strftime("%m-%d %H:%M:%S", time.localtime(t)), name, event, detail)[col]
        if role == EQUIP_ROLE:
            return equip
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))}  {name}\n{event}: {detail}"
        if role == STATUS_ROLE and col == COLUMN_EVENT:
            return colour
        return None

    def update(self, t, machines):
        """Compare with the previous refresh and add what changed. Returns the new events."""
        new = []
        for m in machines:
            old = self._last.get(m.equip)
            if old is not None:
                new += [(t, m.equip, m.name, *event) for event in compare(old, m)]
            self._last[m.equip] = m
        if new:
            self.beginInsertRows(QModelIndex(), 0, len(new) - 1)
            self.rows[:0] = new
            self.endInsertRows()
        if len(self.rows) > MAX_EVENTS:
            self.beginRemoveRows(QModelIndex(), MAX_EVENTS, len(self.rows) - 1)
            del self.rows[MAX_EVENTS:]
            self.endRemoveRows()
        return new


class EventDelegate(QStyledItemDelegate):
    """Two lines per event: the event in its colour and its time, then the detail."""

    def __init__(self, parent):
        super().__init__(parent)
        f = parent.font()
        self._f_event = pixel_font(f, 12, True)
        self._f_time = pixel_font(f, 12)
        self._f_detail = pixel_font(f, 12)

    def sizeHint(self, option, index):
        return QSize(200, 52)

    def paint(self, p, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, p, opt.widget)
        r = QRectF(option.rect).adjusted(12, 6, -12, -6)
        line = r.height() / 2
        stamp = index.siblingAtColumn(COLUMN_TIME).data()
        event = index.siblingAtColumn(COLUMN_EVENT)
        detail = index.siblingAtColumn(COLUMN_DETAIL).data()
        p.save()
        p.setFont(self._f_time)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left(), r.top(), r.width(), line), RIGHT, stamp)
        width = min(pill_width(event.data(), self._f_event, 7), r.width() - 100)
        paint_status(p, QRectF(r.left(), r.top(), width, line), event.data(), event.data(STATUS_ROLE),
                     self._f_event, 19)
        p.setFont(self._f_detail)
        p.setPen(QColor(theme.INK_2))
        p.drawText(QRectF(r.left(), r.top() + line, r.width(), line), LEFT,
                   QFontMetricsF(self._f_detail).elidedText(detail, Qt.TextElideMode.ElideRight, r.width()))
        p.setPen(QColor(theme.BORDER))
        p.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        p.restore()


class EventList(QListView):
    """Compact event list (one machine's events in the detail panel)."""

    def __init__(self, model, empty_text):
        super().__init__(objectName="eventList")
        self._empty = empty_text
        self.setModel(model)
        self.setModelColumn(COLUMN_TIME)
        self.setItemDelegate(EventDelegate(self))
        self.setUniformItemSizes(True)
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.model().rowCount() == 0:
            p = QPainter(self.viewport())
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self._empty)
            p.end()


class EventsPage(QFrame):
    machine_opened = Signal(str)  # EquipID of a double-clicked event

    def __init__(self, log, history):
        super().__init__(objectName="card")
        self.history = history
        col = QVBoxLayout(self)
        col.setContentsMargins(1, 0, 1, 6)
        col.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(16, 12, 16, 12)
        top.addWidget(QLabel("Event log", objectName="panelTitle"))
        top.addSpacing(12)
        top.addWidget(QLabel("Status changes, worn materials, replacements and count resets since the app "
                             "started. Double-click an event to open its machine.", objectName="subtle"))
        top.addStretch()
        self.search = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.search.setFixedWidth(240)
        top.addWidget(self.search)
        save = QPushButton("Download month", objectName="dialogButton", autoDefault=False)
        save.setToolTip("Save all events of a month as a text file (also from before the app started)")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.months = QMenu(save)
        self.months.aboutToShow.connect(self._list_months)  # the months saved so far, each time
        save.setMenu(self.months)
        top.addSpacing(8)
        top.addWidget(save)
        col.addLayout(top)

        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(log)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.table = make_table(self.proxy, 36)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # long details are cut with "…"
        for column, width in enumerate(COLUMN_WIDTHS):
            self.table.horizontalHeader().resizeSection(column, width)
        self.table.doubleClicked.connect(lambda index: self.machine_opened.emit(index.data(EQUIP_ROLE)))
        col.addWidget(self.table)

    def _list_months(self):
        self.months.clear()
        months = self.history.event_months()
        for year, month in months:
            text = datetime(year, month, 1).strftime("%B %Y")
            self.months.addAction(text, lambda y=year, m=month: self.download(y, m))
        if not months:
            self.months.addAction("No events saved yet").setEnabled(False)

    def download(self, year, month):
        title = datetime(year, month, 1).strftime("%B %Y")
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        suggested = str(Path(folder) / f"EquipMon events {year}-{month:02d}.txt")
        path, _ = QFileDialog.getSaveFileName(self, f"Download event log: {title}", suggested, "Text files (*.txt)")
        if not path:
            return
        try:
            # UTF-8 with a BOM, so Notepad shows the arrows (→) in the details on every Windows version.
            Path(path).write_text(log_text(self.history.month_events(year, month), title), encoding="utf-8-sig")
        except OSError as exc:
            QMessageBox.warning(self, "Download event log", f"Could not save {path}:\n{exc.strerror or exc}")


def log_text(rows, title):
    """Events [(t, EquipID, name, colour, event, detail)] as text: a heading, then one aligned line
    per event, in the order given."""
    lines = [f"EquipMon event log, {title}",
             f"{len(rows)} event{'' if len(rows) == 1 else 's'}, saved {datetime.now():%Y-%m-%d %H:%M:%S}", ""]
    name_w = max([len(COLUMNS[COLUMN_EQUIP])] + [len(r[2]) for r in rows])
    event_w = max([len(COLUMNS[COLUMN_EVENT])] + [len(r[4]) for r in rows])
    lines.append(f"{COLUMNS[COLUMN_TIME]:<19}  {COLUMNS[COLUMN_EQUIP]:<{name_w}}  "
                 f"{COLUMNS[COLUMN_EVENT]:<{event_w}}  {COLUMNS[COLUMN_DETAIL]}")
    for t, _, name, _, event, detail in rows:
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))}  {name:<{name_w}}  "
                     f"{event:<{event_w}}  {detail}")
    return "\n".join(lines) + "\n"
