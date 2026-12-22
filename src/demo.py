"""Simulated machines, to try the app without the database:

    uv run main.py --demo        (or: EquipMon.exe --demo)

The window opens with an hour of made-up events, then keeps simulating live. The cutter popup
appears right away (LAM #3-3), and again 90 seconds later for one more cutter (LAM #5-1).
"""
import random
import time
from datetime import datetime

from src import config, data

DEFAULT_CODES = {1: ("Run", "blue"), 2: ("Wait", "orange"), 4: ("Trouble", "red"), 8: ("User Stop", "orange")}
# EquipIDs: D1ALAM001-002 (LAM #H-1, #H-2), then lines 1-5 with three machines each.
EQUIPS = [f"D1A{config.EQUIP_TYPE}{n:03d}" for n in (1, 2, *(10 * line + i for line in range(1, 6) for i in (1, 2, 3)))]
CHANGES = {  # (status now, status next): chance per machine per second
    ("run", "wait"): 1 / 7200,
    ("run", "trouble"): 1 / 40000,
    ("wait", "run"): 1 / 300,
    ("trouble", "run"): 1 / 400,
    ("stop", "run"): 1 / 600,
}
SECONDS_PER_CUT = 10      # per counter, while running
NEW_PART = 1500 * 60      # minutes left on a new part
REPLACE_AT = 0            # parts are replaced when their time runs out


class Plant:
    """Machines with a status, cutter counters, and parts whose time left runs down while running."""

    def __init__(self, start, opened=None, seed=7):
        self.rng = random.Random(seed)
        self.start = self.t = start
        self.opened = opened or start + 3600  # when the window opens (the history before it is pre-filled)
        codes = data.status_codes()  # the first blue one (else the first one listed) is taken as "running"
        oranges = [c for c, _, colour in codes if colour == "orange"]
        reds = [c for c, _, colour in codes if colour == "red"]
        self.code = {"run": next((c for c, _, colour in codes if colour == "blue"), codes[0][0])}
        if oranges:
            self.code["wait"] = oranges[0]
            self.code["stop"] = oranges[-1]
        if reds:
            self.code["trouble"] = reds[0]
        self.kind = {code: kind for kind, code in reversed(list(self.code.items()))}
        self.equips = EQUIPS
        more = self.more = random.Random(seed + 1)  # for the counts in config.MORE_COUNTS
        self.state, self.sticky, self.script = {}, set(), []
        for equip in self.equips:
            s = {config.STATUS_ADDRESS: self.code["run"]}
            base = config.CUTTER_ALARM_COUNT - self.rng.choice((self.rng.randint(1_000, 90_000),) * 5 + (-6_000,))
            for a in config.COUNT_ADDRESSES:
                s[a] = base - self.rng.randint(0, 20_000)
            # Bottom cutters a little behind the top ones, modules and Sepa Vulkollan on their own
            # (a second random generator, so the rest of the demo stays as it was).
            for (top, _), (bottom, _) in zip(config.CUTTERS, config.CUTTERS_BOTTOM):
                s[bottom] = max(0, s[top] - more.randint(500, 40_000))
            for a, _ in config.CUTTER_MODULES:
                s[a] = more.randint(1_500_000, 7_700_000)
            for a, _ in config.SEPA_VULKOLLAN:
                s[a] = more.randint(8_000, 95_000)
            for a in config.PART_ADDRESSES:
                s[a] = self.rng.uniform(320, 1450) * 60
            # One upper and one center electrode in use (H-1/H-2 have no upper ones); one upper and
            # one lower SRS.
            electrode, srs = config.IN_USE_ADDRESSES
            upper = "00" if equip in config.NOT_USED else self.rng.choice(("10", "01"))
            s[electrode] = upper + self.rng.choice(("10", "01"))
            s[srs] = self.rng.choice(("10", "01")) + self.rng.choice(("10", "01"))
            self.state[equip] = s
        self._stage()

    def _stage(self):
        """Fixed situations, so the demo shows every kind of status and event."""
        groups = [[a for a, _ in parts] for _, parts in config.PART_GROUPS]
        soon, now = config.REPLACE_SOON_MINUTES, config.REPLACE_NOW_MINUTES

        def left(n, group, index, minutes):
            if n <= len(self.equips) and group < len(groups) and index < len(groups[group]):
                self.state[self.equips[n - 1]][groups[group][index]] = minutes

        def status(n, kind, sticky=None):
            def apply():
                if n <= len(self.equips) and kind in self.code:
                    self.state[self.equips[n - 1]][config.STATUS_ADDRESS] = self.code[kind]
                    if sticky is not None:
                        (self.sticky.add if sticky else self.sticky.discard)(self.equips[n - 1])
            return apply

        def reset_counts(n, addresses=config.COUNT_ADDRESSES):
            def apply():
                if n <= len(self.equips):
                    for a in addresses:
                        self.state[self.equips[n - 1]][a] = self.rng.randint(0, 20)
            return apply

        def due_in(n, cutter, share):
            """Set machine n's cutter (index in config.CUTTERS) so that its predicted change is `share`
            of the popup time away (config.CUTTER_POPUP_MINUTES; 60 min when popups are off)."""
            def apply():
                if n <= len(self.equips) and cutter < len(config.COUNT_ADDRESSES):
                    minutes = (config.CUTTER_POPUP_MINUTES or 60) * share
                    per_minute = config.CUTTER_FACTOR * data.cutter_rate(self.equips[n - 1])  # as data.cutter_hours_left
                    self.state[self.equips[n - 1]][config.COUNT_ADDRESSES[cutter]] = round(
                        config.CUTTER_LIFE_COUNT - minutes * per_minute)
            return apply

        # Parts wear one minute per minute of running. Machine 7 (LAM #2-2) runs for 40 minutes:
        # one electrode ends in "replace now", one in "replace soon".
        for i, minutes in enumerate((209 * 60, now + 36, 254 * 60, soon + 32)):
            left(7, 0, i, minutes)
        electrode, srs = config.IN_USE_ADDRESSES
        self.state[self.equips[6]][electrode] = "0101"  # Upper 2 and Center 2 wear
        self.state[self.equips[6]][srs] = "1001"        # SRS Upper 1 (replaced at minute 30) and Lower 2
        left(10, 0, 3, soon + 40)         # machine 10: an electrode runs down through "soon" into "now"
        self.state[self.equips[9]][electrode] = "1001"
        left(12, 1, 2, soon + 50)         # machine 12: an SRS part reaches "soon" near the end
        self.state[self.equips[11]][srs] = "0110"
        left(5, 2, 0, 12)                 # machine 5: a PET part runs out at minute 12 and is replaced
        left(7, 1, 0, 30)                 # machine 7: an SRS part is replaced at minute 30
        status(3, "wait")()
        if len(self.equips) >= 12 and config.MODULE_ADDRESSES:  # machine 12 (LAM #4-1): a module at its limit
            self.state[self.equips[11]][config.MODULE_ADDRESSES[-1]] = config.CUTTER_MODULE_ALARM_COUNT + 24_000
        self.script = sorted([
            (self.start + 10 * 60, status(16, "stop", sticky=True)),
            (self.start + 20 * 60, status(16, "run", sticky=False)),
            (self.start + 25 * 60, reset_counts(14)),
            (self.start + 15 * 60, reset_counts(7, config.COUNT_ADDRESSES[-1:])),  # machine 7: new Final cutter
            (self.start + 40 * 60, status(7, "trouble", sticky=True)),
            (self.start + 50 * 60, status(9, "wait", sticky=True)),
            (self.start + 55 * 60, status(17, "stop", sticky=True)),
            # The cutter popup: machine 11 (LAM #3-3) has its Center cutter due soon when the window
            # opens; machine 15 (LAM #5-1) gets its Final cutter due soon 90 seconds later.
            (self.opened - 30, due_in(11, 0, 2 / 3)),
            (self.opened + 90, due_in(15, 2, 1 / 2)),
        ], key=lambda item: item[0])

    def step(self, dt):
        self.t += dt
        while self.script and self.script[0][0] <= self.t:
            self.script.pop(0)[1]()
        for equip, s in self.state.items():
            kind = self.kind.get(s[config.STATUS_ADDRESS])
            if equip not in self.sticky:
                for (now, nxt), rate in CHANGES.items():
                    if kind == now and nxt in self.code and self.rng.random() < rate * dt:
                        s[config.STATUS_ADDRESS] = self.code[nxt]
                        break
            if kind != "run":
                continue
            for a in config.COUNT_ADDRESSES:
                if self.rng.random() < dt / SECONDS_PER_CUT:
                    s[a] += 1
            for a in config.MORE_COUNT_ADDRESSES:
                if self.more.random() < dt / SECONDS_PER_CUT:
                    s[a] += 1
            flags = data.in_use_of(s)
            for a in config.PART_ADDRESSES:
                if not flags.get(a, True):
                    continue  # parts not in use don't wear
                s[a] -= dt / 60 * self.rng.uniform(0.9, 1.1)  # one minute per minute of running
                if s[a] <= REPLACE_AT:
                    s[a] = NEW_PART

    def rows(self):
        stamp = datetime.fromtimestamp(self.t)
        names = data.LABELS | {config.STATUS_ADDRESS: "Equipment status"} | dict(
            zip(config.IN_USE_ADDRESSES, ("Electrode usage", "SRS usage")))
        rows = []
        for equip, s in self.state.items():
            for address, value in s.items():
                if address in config.IN_USE_ADDRESSES:
                    pass  # binary digits, as text: "0110"
                elif address == config.STATUS_ADDRESS:
                    value = int(value) if value.isdigit() else value
                else:
                    value = round(value)
                rows.append((equip, address, names.get(address, address), value, stamp))
        columns = (config.EQUIP_COLUMN, config.ADDRESS_COLUMN, config.NAME_COLUMN, config.VALUE_COLUMN,
                   config.TIME_COLUMN)
        return columns, rows

    def request(self, query):
        """Stands in for db.request_equipment_data (runs on the fetch thread)."""
        self.step(max(0.0, time.time() - self.t))
        return self.rows()


def fill_history(history, before, seed=11):
    """Made-up cutter and module changes from the start of last month until `before` (Unix time),
    for the Monthly page."""
    from src.history import CUTTER, MODULE, POSITIONS  # here: history imports data, as demo does
    rng = random.Random(seed)
    now = datetime.fromtimestamp(before)
    start = datetime(now.year - (now.month == 1), (now.month - 2) % 12 + 1, 1).timestamp()
    day = 24 * 3600
    for equip in EQUIPS:
        unused = config.NOT_USED.get(equip, ())
        for position, top, _, _ in POSITIONS:
            if top in unused:
                continue
            t = start + rng.uniform(0, 7 * day)
            while t < before:
                scheduled = rng.random() < 0.6
                count = config.CUTTER_ALARM_COUNT + rng.randint(0, 80_000) if scheduled else rng.randint(
                    1_200_000, config.CUTTER_ALARM_COUNT - 1)
                history.add(t, equip, position, CUTTER, scheduled, f"Top {data.format_number(count)} → 0")
                t += rng.uniform(5, 11) * day if scheduled else rng.uniform(1, 6) * day
            if rng.random() < 0.4:
                history.add(start + rng.uniform(0, before - start), equip, position, MODULE, True,
                            f"Module {data.format_number(config.CUTTER_MODULE_ALARM_COUNT + 3_000)} → 0")


def install(window, minutes=60):
    """Pre-fill `minutes` of events, then answer the window's queries with simulated data."""
    if not config.STATUS_CODES:
        config.STATUS_CODES.update(DEFAULT_CODES)
    now = time.time()
    fill_history(window.history, now - minutes * 60)
    plant = Plant(start=now - minutes * 60, opened=now)
    while plant.t < now - config.REFRESH_SECONDS:
        plant.step(config.REFRESH_SECONDS)
        window.record(plant.t, data.pivot(*plant.rows()))
    data.request_equipment_data = plant.request
    window.monthly.refresh()
    return plant
