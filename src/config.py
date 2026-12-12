"""Settings you may need to change. Edit, save, and restart the app (rebuild the exe to ship it).

The ones marked [in app] can also be changed in the app (Settings button). Values changed there are
saved in settings.json and used instead of the ones here; see src/settings.py.
"""

APP_TITLE = "EQUIPMON"
REFRESH_SECONDS = 2  # [in app] how often the database is re-queried
CARD_TEXT_SIZE = 100  # [in app] text size on the equipment boxes, in percent (100 = normal)

# ----- What to read from tb_plc_current_status ----------------------------------------------

EQUIP_TYPE = "LAM"
STATUS_ADDRESS = "D35002"  # equipment status

# Names shown for the machines: the last two digits of the EquipID become "#<tens>-<ones>",
# so D1ALAM033 is shown as "LAM #3-3". The EquipIDs listed here get the name written instead.
EQUIP_NAMES = {
    "D1ALAM001": "LAM #H-1",
    "D1ALAM002": "LAM #H-2",
}

# Where the equipment boxes go on the Overview page: (name in the Settings popup, positions).
# Positions fill the grid left to right, six per row: the machine's name after the "#", "legend" for
# the colour legend, or "" for an empty place. None: all machines in EquipID order.
# A listed machine without data leaves its place empty; machines not listed go at the end.
LAYOUTS = (
    ("1: Equipment ID order", None),
    ("2: Line by line", (
        "H-1", "1-1", "1-2", "1-3", "2-1", "2-2",
        "2-3", "3-1", "H-2", "3-2", "3-3", "4-1",
        "4-2", "4-3", "5-1", "5-2", "5-3",
    )),
    ("3: Lines in columns", (
        "H-1", "1-1", "2-1", "3-1", "4-1", "5-1",
        "H-2", "1-2", "2-2", "3-2", "4-2", "5-2",
        "legend", "1-3", "2-3", "3-3", "4-3", "5-3",
    )),
)
LAYOUT = 3  # [in app] the layout used: 1 = the first one above

# Cutter counts: (address, name).
CUTTERS = (
    ("D37000", "Center Cutter"),
    ("D37002", "Upper Cutter"),
    ("D37004", "Final Cutter"),
)
# [in app] a cutter count at or above this is shown in red, and its card's outline turns red
CUTTER_ALARM_COUNT = 1900000
# Predicted cutter change, shown when the mouse is over a card:
#   hours left = (CUTTER_LIFE_COUNT - count) / CUTTER_FACTOR / CUTTER_RATE / 60
#   predicted change = now + hours left        (a count at or over the life: "now")
CUTTER_LIFE_COUNT = 2000000  # [in app]
CUTTER_FACTOR = 0.8
CUTTER_RATE = 230
# The "Cutter changes" card on the Overview page lists the cutters predicted to need changing
# before midnight ("Today"), or in this many hours from now (its "Next 12 h" button)
CUTTER_LOOKAHEAD_HOURS = 12
# [in app] a popup appears when a cutter's predicted change is this many minutes away or less
# (or its life count is reached); once per cutter until it is changed. 0 = no popups
CUTTER_POPUP_MINUTES = 60

# Remaining time of each part (the database values are minutes left), by group:
#   (group, ((address, part name), ...))
PART_GROUPS = (
    ("Electrode", (("D37006", "Upper 1"), ("D37007", "Upper 2"), ("D37008", "Center 1"), ("D37009", "Center 2"))),
    ("SRS", (("D37010", "Upper 1"), ("D37011", "Upper 2"), ("D37012", "Lower 1"), ("D37013", "Lower 2"))),
    ("PET", (("D37014", "Upper"), ("D37015", "Lower"))),
)
# Values some machines don't have: they are not shown, counted or checked for these EquipIDs.
NOT_USED = {
    "D1ALAM001": ("D37002", "D37006", "D37007"),  # Upper Cutter, Electrode Upper 1 and Upper 2
    "D1ALAM002": ("D37002", "D37006", "D37007"),
}
# Which parts are in use: (address, (part addresses, ...)). The value is binary digits, one per
# part in the order listed, leftmost first; 1 = in use. For the electrodes, "0110" = Upper 2 and
# Center 1. Missing leading zeros are added back ("110" = "0110").
IN_USE = (
    ("D37016", ("D37006", "D37007", "D37008", "D37009")),  # Electrode Upper 1, Upper 2, Center 1, Center 2
    ("D37017", ("D37010", "D37011", "D37012", "D37013")),  # SRS Upper 1, Upper 2, Lower 1, Lower 2
)
IN_USE_ADDRESSES = tuple(a for a, _ in IN_USE)
IN_USE_PARTS = tuple(p for _, parts in IN_USE for p in parts)

REPLACE_SOON_MINUTES = 30  # [in app] time left at or below this: "Replace soon" (orange)
REPLACE_NOW_MINUTES = 10   # [in app] at or below this: "Replace now" (red)

COUNT_ADDRESSES = tuple(a for a, _ in CUTTERS)
PART_ADDRESSES = tuple(a for _, parts in PART_GROUPS for a, _ in parts)
VALUE_ADDRESSES = COUNT_ADDRESSES + PART_ADDRESSES

# Column names in the query result.
EQUIP_COLUMN = "EquipID"
ADDRESS_COLUMN = "AddressID"
NAME_COLUMN = "AddressName"
VALUE_COLUMN = "Value"
TIME_COLUMN = "LatestUpdate"

_addresses = ", ".join(f"'{a}'" for a in (STATUS_ADDRESS, *VALUE_ADDRESSES, *IN_USE_ADDRESSES))
QUERY = f"""
    SELECT a.{EQUIP_COLUMN}, a.{ADDRESS_COLUMN}, a.{NAME_COLUMN}, a.{VALUE_COLUMN}, a.{TIME_COLUMN}
    FROM tb_plc_current_status a
    WHERE a.EquipType = '{EQUIP_TYPE}' AND a.{ADDRESS_COLUMN} IN ({_addresses})
"""

# ----- Equipment status (D35002) ------------------------------------------------------------

# What each D35002 value means: value: ("label", colour). Colours: blue, orange, red.
# Values not listed here are shown as "Code <value>" in grey.
STATUS_CODES = {
    0: ("Power Off", "grey"),
    1: ("Run", "blue"),
    2: ("Wait", "orange"),
    4: ("Trouble", "red"),
    8: ("User Stop", "orange"),
}
