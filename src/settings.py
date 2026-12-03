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
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout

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
    step: int

    def valid(self, value):
        return type(value) is int and self.minimum <= value <= self.maximum


SETTINGS = (
    Setting("REFRESH_SECONDS", "Refresh interval", "How often the database is read", "s", 1, 3600, 1),
    Setting("CUTTER_ALARM_COUNT", "Cutter alarm count", "A cutter count at or above this is shown in red",
            "", 1, 1_000_000_000, 10_000),
    Setting("CUTTER_LIFE_COUNT", "Cutter life count", "Used for the predicted cutter change",
            "", 1, 1_000_000_000, 10_000),
    Setting("REPLACE_SOON_MINUTES", "Replace soon", "Parts with this much time left or less are orange",
            "min", 0, 100_000, 5),
    Setting("REPLACE_NOW_MINUTES", "Replace now", "Parts with this much time left or less are red",
            "min", 0, 100_000, 5),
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
            field = QSpinBox()
            field.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))  # 1,900,000
            field.setGroupSeparatorShown(True)
            field.setRange(s.minimum, s.maximum)
            field.setSingleStep(s.step)
            field.setSuffix(f" {s.unit}" if s.unit else "")
            field.setValue(getattr(config, s.key))
            field.setFixedWidth(150)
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
