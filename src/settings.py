"""The settings that can be changed in the app: the Settings popup and the file they are saved in.

config.py holds the defaults. Values changed in the popup are saved in settings.json, next to the
exe (next to main.py when run from source), and replace the config.py ones from then on. Only values
that differ from config.py are saved. Delete settings.json to go back to config.py.
"""
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from src import config

SETTINGS_FILE = (Path(sys.executable).parent if getattr(sys, "frozen", False)
                 else Path(__file__).resolve().parent.parent) / "settings.json"


@dataclass
class Setting:
    key: str      # name in config.py
    label: str
    note: str
    unit: str
    minimum: int
    maximum: int
    step: int = 1
    choices: tuple = ()  # names of the values 1, 2, ...: chosen from a list instead of typed

    def valid(self, value):
        return type(value) is int and self.minimum <= value <= self.maximum


SETTINGS = (
    Setting("REFRESH_SECONDS", "Refresh interval", "How often the database is read", "s", 1, 3600, 1),
    Setting("CARD_TEXT_SIZE", "Text size", "Size of the text on the equipment boxes (100 = normal)",
            "%", 70, 160, 10),
    Setting("CUTTER_ALARM_COUNT", "Cutter alarm count",
            "A top or bottom cutter count at or above this is shown in red", "", 1, 1_000_000_000, 10_000),
    Setting("CUTTER_MODULE_ALARM_COUNT", "Module alarm count",
            "A cutter module count at or above this is shown in red", "", 1, 1_000_000_000, 10_000),
    Setting("CUTTER_LIFE_COUNT", "Cutter life count", "Used for the predicted change of top and bottom cutters",
            "", 1, 1_000_000_000, 10_000),
    Setting("CUTTER_POPUP_MINUTES", "Cutter popup",
            "Pop up when a cutter's predicted change is this close (0 = no popups)", "min", 0, 1440, 10),
    Setting("REPLACE_SOON_MINUTES", "Replace soon", "Materials with this much time left or less are orange",
            "min", 0, 100_000, 5),
    Setting("REPLACE_NOW_MINUTES", "Replace now", "Materials with this much time left or less are red",
            "min", 0, 100_000, 5),
    Setting("LAYOUT", "Equipment layout", "Where the equipment boxes are on the Overview page",
            "", 1, len(config.LAYOUTS), choices=tuple(name for name, _ in config.LAYOUTS)),
    Setting("CUTTER_CHANGES_PLACE", "Cutter changes", "Where the cutter changes are on the Overview page",
            "", 1, len(config.CUTTER_CHANGES_PLACES), choices=config.CUTTER_CHANGES_PLACES),
)
DEFAULTS = {s.key: getattr(config, s.key) for s in SETTINGS}  # as written in config.py


def load():
    """Put the saved values into config. A missing or unreadable file, and values that make no
    sense, are ignored: config.py's values stay."""
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(saved, dict):
        return
    for s in SETTINGS:
        if s.valid(saved.get(s.key)):
            setattr(config, s.key, saved[s.key])


def save(values):
    """Write {key: value} to settings.json, then put the values into config. Raises OSError when the
    file can't be written (config is then unchanged)."""
    changed = {key: value for key, value in values.items() if value != DEFAULTS[key]}
    # Written to a second file first, so a crash or power cut never leaves half a settings.json.
    temp = SETTINGS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(changed, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, SETTINGS_FILE)
    for key, value in values.items():
        setattr(config, key, value)


class NumberField(QSpinBox):
    def __init__(self, s):
        super().__init__()
        self.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))  # 1,900,000
        self.setGroupSeparatorShown(True)
        self.setRange(s.minimum, s.maximum)
        self.setSingleStep(s.step)
        self.setSuffix(f" {s.unit}" if s.unit else "")


class ChoiceField(QComboBox):
    """A list to choose from, with value() and setValue() like NumberField: 1 = the first choice."""

    def __init__(self, s):
        super().__init__()
        self.addItems(s.choices)

    def value(self):
        return self.currentIndex() + 1

    def setValue(self, value):
        self.setCurrentIndex(value - 1)


class SettingsDialog(QDialog):
    """Accepted once the values are saved and in config; the caller then updates the window."""

    def __init__(self, parent=None):
        super().__init__(parent, objectName="settingsDialog")
        self.setWindowTitle("Settings")
        col = QVBoxLayout(self)
        col.setContentsMargins(22, 20, 22, 18)
        col.setSpacing(16)

        grid = QGridLayout()
        grid.setHorizontalSpacing(36)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        self.fields = {}
        for row, s in enumerate(SETTINGS):
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(QLabel(s.label, objectName="groupTitle"))
            text.addWidget(QLabel(s.note, objectName="subtle"))
            grid.addLayout(text, row, 0)
            field = ChoiceField(s) if s.choices else NumberField(s)
            field.setValue(getattr(config, s.key))
            field.setFixedWidth(180)
            field.setAccessibleName(s.label)
            grid.addWidget(field, row, 1)
            self.fields[s.key] = field
        col.addLayout(grid)

        self.error = QLabel(objectName="errorBanner", wordWrap=True)
        self.error.hide()
        col.addWidget(self.error)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        defaults = QPushButton("Restore defaults", objectName="dialogButton", autoDefault=False)
        defaults.setToolTip("Fill in the original values (not saved until you press Save)")
        defaults.clicked.connect(self.restore_defaults)
        cancel = QPushButton("Cancel", objectName="dialogButton", autoDefault=False)
        cancel.clicked.connect(self.reject)
        self.save_button = QPushButton("Save", objectName="primaryButton", default=True)
        self.save_button.clicked.connect(self.accept)
        buttons.addWidget(defaults)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        col.addLayout(buttons)

    def restore_defaults(self):
        for key, field in self.fields.items():
            field.setValue(DEFAULTS[key])

    def accept(self):
        values = {key: field.value() for key, field in self.fields.items()}
        if values["REPLACE_NOW_MINUTES"] > values["REPLACE_SOON_MINUTES"]:
            self._show_error("“Replace now” can't be more than “Replace soon”.")
            return
        try:
            save(values)
        except OSError as exc:
            self._show_error(f"Could not save {SETTINGS_FILE}: {exc.strerror or exc}")
            return
        super().accept()

    def _show_error(self, message):
        self.error.setText(message)
        self.error.show()
