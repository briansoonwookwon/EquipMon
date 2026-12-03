"""EquipMon - live equipment monitor (PySide6).

Run:       uv run main.py              (add --demo to try it with simulated machines)
Build:     uv run pyinstaller main.spec --noconfirm   ->  dist\\EquipMon.exe
Settings:  src/config.py (some can be changed in the app, see src/settings.py)
"""
import os
import sys

# A windowed exe has no console: stdout/stderr are None and any print() would crash.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

from src.window import run  # noqa: E402

if __name__ == "__main__":
    run(demo="--demo" in sys.argv)
