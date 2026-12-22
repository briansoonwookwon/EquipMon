"""Colours and stylesheet: a white theme that looks the same on every PC."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

# Surfaces, back to front.
BG = "#ffffff"            # window
HEADER = "#ffffff"
SURFACE = "#ffffff"       # cards and panels
RAISED = "#f4f6f9"        # tiles inside a panel, the selected card
BORDER = "#dde2ea"
BORDER_HOVER = "#b4bdcb"
SELECTED_ROW = "#e3eefc"
# Text.
INK = "#1a2233"
INK_2 = "#475165"
MUTED = "#6b7688"
# Accent: selection, the active page.
ACCENT = "#2a78d6"
ACCENT_FILL = "#1f6fd6"

STYLE = f"""
#central {{ background: {BG}; }}
QToolTip {{ background: #ffffff; color: {INK}; border: 1px solid {BORDER_HOVER}; padding: 6px 8px; }}

#header {{ background: {HEADER}; border-bottom: 1px solid {BORDER}; }}
#appTitle {{ font-size: 21px; font-weight: 600; color: {INK}; }}
#navButton {{
    background: transparent; color: {INK_2}; font-size: 14px;
    border: none; border-radius: 6px; padding: 8px 16px;
}}
#navButton:hover {{ background: {RAISED}; color: {INK}; }}
#navButton:checked {{ background: {ACCENT_FILL}; color: #ffffff; font-weight: 600; }}
#lastUpdate, #headerCount {{ font-size: 13px; color: {INK_2}; }}
#badge {{
    font-size: 13px; font-weight: 600; color: {INK}; background: {RAISED};
    border: 1px solid {BORDER}; border-radius: 13px; padding: 3px 12px;
}}
#iconButton {{ background: transparent; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px; }}
#iconButton:hover {{ background: {RAISED}; border-color: {BORDER_HOVER}; }}
#errorBanner {{
    background: #fdecec; color: #a4221c; border: 1px solid #f1b8b4; border-radius: 6px; padding: 10px 14px;
}}

#settingsDialog, #alertDialog {{ background: {BG}; }}
#dialogButton, #primaryButton {{ font-size: 13px; border-radius: 6px; padding: 7px 16px; }}
#dialogButton {{ background: {BG}; color: {INK}; border: 1px solid {BORDER}; }}
#dialogButton:hover {{ background: {RAISED}; border-color: {BORDER_HOVER}; }}
#dialogButton:disabled {{ color: #b4bdcb; border-color: {RAISED}; }}
#primaryButton {{ background: {ACCENT_FILL}; color: #ffffff; font-weight: 600; border: 1px solid {ACCENT_FILL}; }}
#primaryButton:hover {{ background: {ACCENT}; }}
#dialogButton:focus, #primaryButton:focus {{ border-color: {INK}; }}

#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
#tile {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 6px; }}
#panelTitle {{ font-size: 15px; font-weight: 600; color: {INK}; }}
#subtle {{ font-size: 12px; color: {MUTED}; }}
#infoLabel {{ font-size: 12px; color: {MUTED}; }}
#infoValue {{ font-size: 13px; color: {INK}; }}
#groupTitle {{ font-size: 14px; font-weight: 600; color: {INK}; }}
#segment {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 7px; }}
#segButton {{
    background: transparent; color: {INK_2}; font-size: 13px;
    border: none; border-radius: 5px; padding: 5px 12px;
}}
#segButton:hover {{ color: {INK}; background: #e9edf2; }}
#segButton:checked {{ background: {ACCENT_FILL}; color: #ffffff; font-weight: 600; }}
#scrollViewport, #scrollContent {{ background: {BG}; }}

QLineEdit {{
    background: {BG}; color: {INK}; border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px;
    selection-background-color: {ACCENT_FILL};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QTableView {{ background: {SURFACE}; color: {INK}; border: none; outline: 0; }}
QListView#eventList {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; outline: 0; }}
QListView#eventList::item:hover {{ background: {RAISED}; }}
QScrollArea#changeBox {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; }}
QTableView::item {{ border-bottom: 1px solid {BORDER}; padding: 0 12px; }}
QTableView::item:selected {{ background: {SELECTED_ROW}; color: {INK}; }}
QTableView#summaryTable {{ gridline-color: {BORDER}; border: 1px solid {BORDER}; }}
QTableView#summaryTable::item {{ border: none; padding: 0 4px; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: {SURFACE}; color: {INK_2}; font-weight: 600;
    border: none; border-bottom: 1px solid {BORDER}; padding: 8px 12px 8px 15px;
}}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: #c5ccd6; border-radius: 4px; }}
QScrollBar::handle:hover {{ background: #a6b0be; }}
QScrollBar::handle:vertical {{ min-height: 32px; }}
QScrollBar::handle:horizontal {{ min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def apply(app):
    """Fusion style + this palette and stylesheet, whatever the Windows version or theme."""
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    role = QPalette.ColorRole
    palette = QPalette()
    for r, value in {
        role.Window: BG, role.WindowText: INK, role.Base: SURFACE, role.AlternateBase: RAISED,
        role.Text: INK, role.Button: RAISED, role.ButtonText: INK, role.BrightText: "#ffffff",
        role.Highlight: ACCENT_FILL, role.HighlightedText: "#ffffff", role.Link: ACCENT,
        role.ToolTipBase: "#ffffff", role.ToolTipText: INK, role.PlaceholderText: MUTED,
        role.Light: "#ffffff", role.Midlight: "#eef1f5", role.Mid: BORDER, role.Dark: "#a6b0be",
        role.Shadow: "#7a8494",
    }.items():
        palette.setColor(r, QColor(value))
    for r in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, r, QColor(MUTED))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
