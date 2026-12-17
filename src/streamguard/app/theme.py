"""Visual tokens for the desktop app.

Graphite neutrals with one electric-cyan accent. Status colours are semantic only:
amber = degraded / needs attention, red = blocked / error. Green is deliberately not
used: nothing in the MVP certifies a frame as universally safe.
"""

BG = "#0F1217"
SURFACE = "#161A21"
RAISED = "#1D222B"
BORDER = "#29303B"
TEXT = "#E4E8EE"
MUTED = "#8B94A3"
ACCENT = "#1FC8E8"
ACCENT_DIM = "#12707F"
AMBER = "#F0B443"
RED = "#EE5D5D"

QSS = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#brand {{ font-size: 13pt; font-weight: 600; padding: 18px 18px 14px 18px; }}
QLabel#brandSub {{ color: {MUTED}; padding: 0 18px 16px 18px; font-size: 8.5pt; }}
QPushButton#nav {{ text-align: left; padding: 9px 18px; border: none; border-left: 3px solid transparent;
    background: transparent; color: {MUTED}; }}
QPushButton#nav:checked {{ color: {TEXT}; border-left: 3px solid {ACCENT}; background: {RAISED}; }}
QPushButton#nav:disabled {{ color: #4E5664; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 600; }}
QLabel#muted, QLabel#hint {{ color: {MUTED}; }}
QLabel#sectionTitle {{ font-weight: 600; padding-top: 6px; }}
QFrame#panel {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QPushButton {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {ACCENT_DIM}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #59616E; background: {SURFACE}; }}
QPushButton#primary {{ background: {ACCENT}; color: #04161B; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #4FD6EE; }}
QPushButton#primary:disabled {{ background: {ACCENT_DIM}; color: #0B2A31; }}
QPushButton#segment {{ border-radius: 0; padding: 6px 12px; }}
QPushButton#segment:checked {{ background: {ACCENT_DIM}; border-color: {ACCENT}; }}
QListWidget, QTextBrowser, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget::item {{ padding: 6px 4px; }}
QListWidget::item:selected {{ background: {RAISED}; color: {TEXT}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ padding: 5px 8px; color: {TEXT}; }}
QComboBox QAbstractItemView {{ background: {RAISED}; selection-background-color: {ACCENT_DIM}; }}
QGraphicsView {{ background: #0A0C10; border: 1px solid {BORDER}; border-radius: 8px; }}
QStatusBar {{ background: {SURFACE}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QLabel#chip {{ border-radius: 10px; padding: 3px 10px; font-weight: 600; font-size: 9pt; }}
QSplitter::handle {{ background: {BG}; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 24px; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""

CHIP_STYLES = {
    "idle": f"background: {RAISED}; color: {MUTED};",
    "busy": f"background: {ACCENT_DIM}; color: {TEXT};",
    "protected": f"background: {ACCENT}; color: #04161B;",
    "degraded": f"background: {AMBER}; color: #1E1503;",
    "blocked": f"background: {RED}; color: #1E0505;",
    "warning": f"background: {AMBER}; color: #1E1503;",
}
