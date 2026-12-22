"""Cutter change history, kept in history.db (SQLite) for the Monthly page; the Events page's
events are saved there too, so they can be downloaded by month.

Each refresh, the cutter counts (top and bottom) and cutter module counts are compared with the
last ones seen; a count going down is a change. The last counts are saved too (every minute, at
once after a change, and when the app closes), so a change made while the app was closed is
noticed at the next start, with the time it was noticed.

A top and a bottom cutter of one position (Upper, Center, Final) changed within
config.CUTTER_CHANGE_MERGE_MINUTES of each other are one change. A cutter change is scheduled when
a changed count was at or above config.CUTTER_ALARM_COUNT, unscheduled when below.
"""
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from src import config
from src.data import format_number

HISTORY_FILE = (Path(sys.executable).parent if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parent.parent) / "history.db"
SAVE_SECONDS = 60  # the last counts are saved this often (and at once after a change)
CUTTER, MODULE = "cutter", "module"

# (position, top cutter, bottom cutter, module) addresses: "Center", "D37000", "D37018", "D37024".
POSITIONS = tuple((name.removesuffix(" Cutter"), top, bottom, module)
                  for (top, name), (bottom, _), (module, _) in zip(config.CUTTERS, config.CUTTERS_BOTTOM,
                                                                     config.CUTTER_MODULES))
# address -> (position, kind, what it is called in a change's detail)
WATCHED = {}
for _position, _top, _bottom, _module in POSITIONS:
    WATCHED[_top] = (_position, CUTTER, "Top")
    WATCHED[_bottom] = (_position, CUTTER, "Bottom")
    WATCHED[_module] = (_position, MODULE, "Module")

SCHEMA = """
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY,
    t REAL NOT NULL,             -- when it was noticed (Unix time)
    equip TEXT NOT NULL,         -- EquipID
    position TEXT NOT NULL,      -- Upper / Center / Final
    kind TEXT NOT NULL,          -- cutter / module
    scheduled INTEGER NOT NULL,  -- 1: a count was at or above the alarm count
    addresses TEXT NOT NULL,     -- the changed counts, comma-separated
    detail TEXT NOT NULL         -- "Top 1,904,230 → 12"
);
CREATE INDEX IF NOT EXISTS changes_t ON changes (t);
CREATE TABLE IF NOT EXISTS events (
    t REAL NOT NULL,       -- Unix time
    equip TEXT NOT NULL,   -- EquipID
    name TEXT NOT NULL,    -- shown name: "LAM #3-3"
    colour TEXT NOT NULL,
    event TEXT NOT NULL,   -- "Cutter changed"
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_t ON events (t);
CREATE TABLE IF NOT EXISTS counts (
    equip TEXT NOT NULL,
    address TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (equip, address)
);
"""


@dataclass
class Cell:
    """One machine and position in a month."""
    scheduled: int = 0
    unscheduled: int = 0
    last_cutter: object = None  # (datetime, detail) of the last cutter change up to the month's end
    last_module: object = None  # the same for the module
    changes: list = field(default_factory=list)  # [(datetime, scheduled, detail)] of the month's cutter changes


def month_range(year, month):
    """(start, end) of a month as Unix times; end is the next month's start."""
    start = datetime(year, month, 1)
    end = datetime(year + month // 12, month % 12 + 1, 1)
    return start.timestamp(), end.timestamp()


class History:
    def __init__(self, path=HISTORY_FILE):
        """path: the database file, or ":memory:" (demo data: nothing is saved). When the file
        can't be opened, the history is kept in memory only and `error` says why."""
        self.path, self.error = path, ""
        try:
            self.db = sqlite3.connect(str(path))
            self.db.executescript(SCHEMA)
        except sqlite3.Error as exc:
            self.error = f"Could not open {path}: {exc}. Changes are not saved."
            self.path, self.db = ":memory:", sqlite3.connect(":memory:")
            self.db.executescript(SCHEMA)
        self.last = {(e, a): v for e, a, v in self.db.execute("SELECT equip, address, value FROM counts")}
        self._unsaved = set()  # (equip, address) changed since the last save
        self._saved_at = 0.0

    def update(self, t, machines):
        """Compare the machines' counts with the last ones; save the changes. Returns how many were
        noticed. A database error is kept in `error` (shown on the Monthly page), not raised."""
        try:
            return self._update(t, machines)
        except sqlite3.Error as exc:
            self.error = f"Could not save to {self.path}: {exc}"
            return 0

    def _update(self, t, machines):
        noticed = 0
        for m in machines:
            if m.code in config.HISTORY_PAUSED_CODES:
                continue
            values = {a: v for a, _, v in m.all_counts if a in WATCHED and v is not None}
            dropped = {}  # (position, kind) -> [(address, before, after)]
            for address, value in values.items():
                key = (m.equip, address)
                before = self.last.get(key)
                if before is not None and value < before:
                    position, kind, _ = WATCHED[address]
                    dropped.setdefault((position, kind), []).append((address, before, value))
                if before != value:
                    self.last[key] = value
                    self._unsaved.add(key)
            for (position, kind), counts in dropped.items():
                self._add(t, m.equip, position, kind, counts)
                noticed += 1
        if noticed or t - self._saved_at >= SAVE_SECONDS:
            self.save(t)
        return noticed

    def _add(self, t, equip, position, kind, counts):
        limit = config.CUTTER_ALARM_COUNT if kind == CUTTER else config.CUTTER_MODULE_ALARM_COUNT
        scheduled = any(before >= limit for _, before, _ in counts)
        addresses = [a for a, _, _ in counts]
        detail = ", ".join(f"{WATCHED[a][2]} {format_number(before)} → {format_number(after)}"
                           for a, before, after in counts)
        if kind == CUTTER:
            # The other cutter of the position changed a little earlier: the same change.
            row = self.db.execute(
                "SELECT id, scheduled, addresses, detail FROM changes WHERE equip = ? AND position = ?"
                " AND kind = ? AND t >= ? ORDER BY t DESC LIMIT 1",
                (equip, position, kind, t - config.CUTTER_CHANGE_MERGE_MINUTES * 60)).fetchone()
            if row and not set(addresses) & set(row[2].split(",")):
                self.db.execute("UPDATE changes SET scheduled = ?, addresses = ?, detail = ? WHERE id = ?",
                                (int(row[1] or scheduled), f"{row[2]},{','.join(addresses)}",
                                 f"{row[3]}, {detail}", row[0]))
                return
        self.db.execute(
            "INSERT INTO changes (t, equip, position, kind, scheduled, addresses, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (t, equip, position, kind, int(scheduled), ",".join(addresses), detail))

    def add(self, t, equip, position, kind, scheduled, detail=""):
        """Save a change as it is (used to pre-fill demo data)."""
        self.db.execute(
            "INSERT INTO changes (t, equip, position, kind, scheduled, addresses, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (t, equip, position, kind, int(scheduled), "", detail))

    def add_events(self, events):
        """Save events: [(t, EquipID, name, colour, event, detail)], as in events.EventLog."""
        if not events:
            return
        try:
            self.db.executemany("INSERT INTO events (t, equip, name, colour, event, detail) VALUES (?, ?, ?, ?, ?, ?)",
                                events)
            self.db.commit()
        except sqlite3.Error as exc:
            self.error = f"Could not save to {self.path}: {exc}"

    def event_months(self):
        """[(year, month)] with saved events, newest first."""
        rows = self.db.execute("SELECT DISTINCT strftime('%Y-%m', t, 'unixepoch', 'localtime') FROM events")
        return sorted((tuple(int(x) for x in ym.split("-")) for ym, in rows), reverse=True)

    def month_events(self, year, month):
        """[(t, EquipID, name, colour, event, detail)] of a month, newest first."""
        start, end = month_range(year, month)
        return self.db.execute("SELECT t, equip, name, colour, event, detail FROM events WHERE t >= ? AND t < ?"
                               " ORDER BY t DESC", (start, end)).fetchall()

    def save(self, t=None):
        """Write the counts changed since the last save, and commit."""
        self.db.executemany("INSERT OR REPLACE INTO counts (equip, address, value) VALUES (?, ?, ?)",
                            [(e, a, self.last[(e, a)]) for e, a in self._unsaved])
        self.db.commit()
        self._unsaved.clear()
        self._saved_at = t if t is not None else datetime.now().timestamp()

    def close(self):
        try:
            self.save()
        except sqlite3.Error:
            pass
        self.db.close()

    def equips(self):
        """Every EquipID seen (with counts, or in a change)."""
        rows = self.db.execute("SELECT equip FROM counts UNION SELECT equip FROM changes")
        return {e for e, in rows}

    def month(self, year, month):
        """{(EquipID, position): Cell} for a month."""
        start, end = month_range(year, month)
        cells = {}
        rows = self.db.execute("SELECT t, equip, position, kind, scheduled, detail FROM changes WHERE t < ? ORDER BY t",
                               (end,))
        for t, equip, position, kind, scheduled, detail in rows:
            c = cells.setdefault((equip, position), Cell())
            when = datetime.fromtimestamp(t)
            if kind == MODULE:
                c.last_module = (when, detail)
                continue
            c.last_cutter = (when, detail)
            if t >= start:
                c.changes.append((when, bool(scheduled), detail))
                if scheduled:
                    c.scheduled += 1
                else:
                    c.unscheduled += 1
        return cells

    def first_month(self):
        """(year, month) of the oldest change, or None."""
        t = self.db.execute("SELECT MIN(t) FROM changes").fetchone()[0]
        return None if t is None else (datetime.fromtimestamp(t).year, datetime.fromtimestamp(t).month)
