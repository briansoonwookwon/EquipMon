"""Query results -> one snapshot per refresh (fetched on a background thread) -> machine summaries."""
import math
import re
import threading
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from PySide6.QtCore import QObject, Signal, Slot

from src import config
from src.db import request_equipment_data

# Display names: "Center Cutter", "Electrode Upper 1", ...
LABELS = {a: name for a, name in config.CUTTERS + config.MORE_COUNTS} | {
    a: f"{group} {name}" for group, parts in config.PART_GROUPS for a, name in parts
}
LEVEL_RANK = {"unknown": 0, "ok": 1, "soon": 2, "now": 3}


@dataclass
class Snapshot:
    machines: dict  # EquipID -> {AddressID: raw value}
    names: dict     # AddressID -> AddressName
    updated: dict   # EquipID -> newest LatestUpdate of its rows


@dataclass
class Part:
    address: str
    name: str        # "Upper 1"
    label: str       # "Electrode Upper 1"
    minutes: object  # minutes left, or None
    level: str       # ok / soon (replace soon) / now (replace now) / unknown
    in_use: object = None  # True / False from config.IN_USE; None when not known


@dataclass
class Group:
    name: str
    parts: list
    soonest: object  # the part with the least time left, or None
    level: str       # level of the most worn part

    @property
    def in_use(self):
        """The parts in use, in config order (upper before center)."""
        return [p for p in self.parts if p.in_use]


@dataclass
class Machine:
    equip: str       # EquipID
    name: str        # shown name: "LAM #3-3"
    status: tuple    # (label, colour)
    code: str        # the D35002 value as text
    counts: list     # [(address, name, value or None)] for config.CUTTERS
    groups: list     # [Group] for config.PART_GROUPS
    updated: object  # newest LatestUpdate
    more: dict = None  # {address: value or None} for config.MORE_COUNTS (not the ones in NOT_USED)

    @property
    def parts(self):
        return [p for g in self.groups for p in g.parts]

    @property
    def all_counts(self):
        """[(address, name, value or None)]: the top cutters, then config.MORE_COUNTS."""
        return self.counts + [(a, LABELS[a], v) for a, v in (self.more or {}).items()]

    @property
    def cutter_counts(self):
        """[(address, name, value or None)] of the counts with a predicted change: top and bottom cutters."""
        return [c for c in self.all_counts if c[0] in config.PREDICTED_ADDRESSES]

    @property
    def cutters_due(self):
        """[(name, count)] of the counts at their limit: cutters (top and bottom) and cutter modules."""
        return [(name, v) for address, name, v in self.all_counts if count_due(address, v)]


def cell(value):
    """(text shown, value used for sorting) for one database value."""
    if value is None:
        return "", None
    if isinstance(value, float):
        return (str(int(value)) if value.is_integer() else str(value)), value
    if isinstance(value, (bool, int, Decimal)):
        return str(value), float(value)
    if isinstance(value, datetime):
        text = value.isoformat(sep=" ")
    elif isinstance(value, (date, time)):
        text = value.isoformat()
    elif isinstance(value, (bytes, bytearray)):
        text = value.decode(errors="replace")
    else:
        text = str(value)
    return text, text


def number(value):
    """A finite float for a raw database value, or None."""
    value = cell(value)[1]
    if isinstance(value, str):
        try:
            value = float(value.replace(",", ""))
        except ValueError:
            return None
    if value is None or not math.isfinite(value):
        return None
    return value


def code_text(raw):
    """A D35002 value as text, with numbers written plainly: 1, "1", "1.0" and Decimal(1) -> "1"."""
    text = cell(raw)[0].strip()
    v = number(text)
    return str(int(v)) if v is not None and v.is_integer() else text


def status_codes():
    """[(code text, label, colour)] from config.STATUS_CODES, in the order written there."""
    return [(code_text(code), label, colour) for code, (label, colour) in config.STATUS_CODES.items()]


def status_of(raw):
    """(label, colour) for a raw D35002 value."""
    if raw is None:
        return "No status", "gray"
    text = code_text(raw)
    return next(((label, colour) for code, label, colour in status_codes() if code == text), (f"Code {text}", "gray"))


def display_name(equip):
    """D1ALAM033 -> "LAM #3-3" (see config.EQUIP_NAMES)."""
    if equip in config.EQUIP_NAMES:
        return config.EQUIP_NAMES[equip]
    match = re.search(rf"{re.escape(config.EQUIP_TYPE)}(\d+)$", equip)
    if not match:
        return equip
    n = int(match.group(1))
    return f"{config.EQUIP_TYPE} #{n // 10}-{n % 10}"


def in_use_flags(raw, count=4):
    """An in-use value (binary digits, leftmost = first part) -> [bool] of `count`, or None when it
    can't be read. "0110", "110", 110 and 110.0 all mean 0110."""
    if raw is None:
        return None
    text = code_text(raw)
    if not text or len(text) > count or set(text) - {"0", "1"}:
        return None
    return [digit == "1" for digit in text.zfill(count)]


def in_use_of(values):
    """{part address: True/False} from a machine's config.IN_USE values (unreadable ones left out)."""
    in_use = {}
    for address, parts in config.IN_USE:
        flags = in_use_flags(values.get(address), len(parts))
        if flags:
            in_use.update(zip(parts, flags))
    return in_use


def cutter_rate(equip=None):
    """The cutter rate of a machine: its own in config.CUTTER_RATES, else config.CUTTER_RATE."""
    return config.CUTTER_RATES.get(equip, config.CUTTER_RATE)


def cutter_hours_left(count, equip=None):
    """Hours until the cutter needs changing (see config.CUTTER_LIFE_COUNT), at least 0; None
    without a count. 1,000,000 -> 57.97 (at rate 230)."""
    if count is None:
        return None
    return max(0.0, (config.CUTTER_LIFE_COUNT - count) / config.CUTTER_FACTOR / cutter_rate(equip) / 60)


def predicted_change(count, now=None, equip=None):
    """When the cutter is predicted to need changing: now + its hours left; None without a count."""
    hours = cutter_hours_left(count, equip)
    return None if hours is None else (now or datetime.now()) + timedelta(hours=hours)


@dataclass
class CutterChange:
    machine: object  # Machine
    name: str        # "Center Cutter"
    count: float
    hours: float     # hours left; 0 = at or over the life count, change now
    when: datetime   # predicted change


def cutter_changes_end(now, hours=None):
    """Until when cutter changes are listed: midnight, or now + `hours` when given."""
    if hours is None:
        return datetime.combine(now.date() + timedelta(days=1), time.min)
    return now + timedelta(hours=hours)


def cutter_changes(machines, now=None, hours=None):
    """[CutterChange] of the cutters predicted to need changing before cutter_changes_end(now, hours)
    (those already at their life count included), soonest first."""
    now = now or datetime.now()
    end = cutter_changes_end(now, hours)
    changes = []
    for m in machines:
        for _, name, count in m.cutter_counts:
            left = cutter_hours_left(count, m.equip)
            if left is not None and now + timedelta(hours=left) < end:
                changes.append(CutterChange(m, name, count, left, now + timedelta(hours=left)))
    return sorted(changes, key=lambda c: (c.hours, -c.count, natural_key(c.machine.equip)))


def cutter_due(count):
    """True when a cutter count (top or bottom) has reached config.CUTTER_ALARM_COUNT."""
    return count is not None and count >= config.CUTTER_ALARM_COUNT


def count_limit(address):
    """The alarm count of a count: config.CUTTER_ALARM_COUNT for top and bottom cutters,
    config.CUTTER_MODULE_ALARM_COUNT for cutter modules, None for counts without one."""
    if address in config.PREDICTED_ADDRESSES:
        return config.CUTTER_ALARM_COUNT
    if address in config.MODULE_ADDRESSES:
        return config.CUTTER_MODULE_ALARM_COUNT
    return None


def count_due(address, count):
    """True when a count has reached its alarm count (see count_limit)."""
    limit = count_limit(address)
    return limit is not None and count is not None and count >= limit


def part_level(minutes):
    if minutes is None:
        return "unknown"
    if minutes <= config.REPLACE_NOW_MINUTES:
        return "now"
    if minutes <= config.REPLACE_SOON_MINUTES:
        return "soon"
    return "ok"


def format_number(v):
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.4f}".rstrip("0").rstrip(".")


def format_minutes(minutes):
    """Time left, always in minutes: "45 min", "100 min", "12,540 min"; negative values as "0 min"."""
    if minutes is None:
        return "–"
    return f"{max(0, int(minutes)):,} min"


def format_time(value):
    """A LatestUpdate value without fractions of a second."""
    return f"{value:%Y-%m-%d %H:%M:%S}" if isinstance(value, datetime) else cell(value)[0]


def natural_key(text):
    """LAM2 before LAM10."""
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", text)]


def summarize(snapshot):
    """[Machine] in EquipID order."""
    machines = []
    for equip in sorted(snapshot.machines, key=natural_key):
        values = snapshot.machines[equip]
        unused = set(config.NOT_USED.get(equip, ()))
        in_use = in_use_of(values)
        groups = []
        for group, parts in config.PART_GROUPS:
            items = []
            for address, name in parts:
                if address in unused:
                    continue
                minutes = number(values.get(address))
                items.append(Part(address, name, f"{group} {name}", minutes, part_level(minutes),
                                  in_use.get(address)))
            known = [p for p in items if p.minutes is not None]
            soonest = min(known, key=lambda p: p.minutes) if known else None
            groups.append(Group(group, items, soonest,
                                max((p.level for p in items), key=LEVEL_RANK.get, default="unknown")))
        raw = values.get(config.STATUS_ADDRESS)
        machines.append(Machine(
            equip=equip,
            name=display_name(equip),
            status=status_of(raw),
            code=code_text(raw) if raw is not None else "",
            counts=[(a, name, number(values.get(a))) for a, name in config.CUTTERS if a not in unused],
            groups=groups,
            updated=snapshot.updated.get(equip),
            more={a: number(values.get(a)) for a in config.MORE_COUNT_ADDRESSES if a not in unused},
        ))
    return machines


def pivot(columns, rows):
    """Long rows (one per machine and address) -> Snapshot."""
    def index(name, required=True):
        if name in columns:
            return columns.index(name)
        if required:
            raise ValueError(f"The query result has no '{name}' column (see src/config.py)")
        return None

    e, a, v = index(config.EQUIP_COLUMN), index(config.ADDRESS_COLUMN), index(config.VALUE_COLUMN)
    n, t = index(config.NAME_COLUMN, False), index(config.TIME_COLUMN, False)
    snapshot = Snapshot({}, {}, {})
    for row in rows:
        equip, address = str(row[e]).strip(), str(row[a]).strip()
        snapshot.machines.setdefault(equip, {})[address] = row[v]
        if n is not None and row[n]:
            snapshot.names.setdefault(address, str(row[n]).strip())
        if t is not None and row[t] is not None:
            previous = snapshot.updated.get(equip)
            snapshot.updated[equip] = row[t] if previous is None else max(previous, row[t])
    return snapshot


class Fetcher(QObject):
    """Runs the query on a background thread so the window never freezes."""

    finished = Signal(object)  # Snapshot
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._busy = False
        self.finished.connect(self._done)
        self.failed.connect(self._done)

    @Slot()
    def start(self):
        if self._busy:  # the previous query is still running (slow or unreachable DB)
            return
        self._busy = True
        # Daemon thread: closing the window never waits for a hanging DB connection.
        threading.Thread(target=self._run, daemon=True).start()

    @Slot()
    def _done(self):
        self._busy = False

    def _run(self):
        try:
            columns, rows = request_equipment_data(config.QUERY)
            snapshot = pivot(list(columns), rows)
        except Exception as exc:  # reported in the window; the next tick retries
            self.failed.emit(str(exc))
        else:
            self.finished.emit(snapshot)
