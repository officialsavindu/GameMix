"""GameMix visual theme: dark, electric-blue, rounded panels."""
from __future__ import annotations

from models.audio_state import AudioMode

BG = "#080B11"
SURFACE = "#0F141D"
SURFACE_2 = "#141B27"
SURFACE_3 = "#1A2332"
BORDER = "#1F2A3B"
TEXT = "#E8EEF8"
MUTED = "#8593AB"
DIM = "#56637A"
ACCENT = "#2E8BFF"
ACCENT_2 = "#00D2FF"
SUCCESS = "#2BD67B"
WARNING = "#F5A524"
DANGER = "#FF4D6A"

MODE_COLORS = {
    AudioMode.NORMAL: ACCENT,
    AudioMode.DUCKING: WARNING,
    AudioMode.MUTED: DANGER,
    AudioMode.BOOSTED: ACCENT_2,
}
MODE_DESCRIPTIONS = {
    AudioMode.NORMAL: "Music is playing at your profile volume.",
    AudioMode.DUCKING: "Someone is talking on Discord — music lowered.",
    AudioMode.MUTED: "Music muted. Press the shortcut again to bring it back.",
    AudioMode.BOOSTED: "Music boost is on.",
}

FONT_FAMILY = '"Segoe UI Variable Display", "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif'

STYLESHEET = f"""
* {{ font-family: {FONT_FAMILY}; color: {TEXT}; }}
QMainWindow, #Root {{ background: {BG}; }}
QWidget#Page {{ background: transparent; }}
QToolTip {{ background: {SURFACE_3}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; border-radius: 6px; }}

/* Sidebar */
#Sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #0C121C, stop:1 #090D14);
           border-right: 1px solid {BORDER}; }}
#AppName {{ font-size: 18px; font-weight: 700; letter-spacing: 0.5px; }}
#AppTag {{ color: {DIM}; font-size: 11px; }}
QPushButton#NavButton {{ text-align: left; padding: 11px 16px; border: none; border-radius: 10px;
    font-size: 13px; font-weight: 600; color: {MUTED}; background: transparent; }}
QPushButton#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ color: {TEXT};
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(46,139,255,0.28), stop:1 rgba(46,139,255,0.04));
    border-left: 3px solid {ACCENT}; padding-left: 13px; }}
#SidebarFooter {{ color: {DIM}; font-size: 11px; }}
#RowLabel {{ font-size: 13px; font-weight: 600; }}

/* Typography */
#PageTitle {{ font-size: 26px; font-weight: 700; }}
#PageSubtitle {{ color: {MUTED}; font-size: 13px; }}
#CardTitle {{ font-size: 12px; font-weight: 700; color: {MUTED}; letter-spacing: 1.2px; }}
#Caption {{ color: {MUTED}; font-size: 12px; }}
#Hint {{ color: {DIM}; font-size: 11px; }}
#ValueLarge {{ font-size: 16px; font-weight: 600; }}
#Error {{ color: {DANGER}; font-size: 12px; }}
#Ok {{ color: {SUCCESS}; font-size: 12px; }}

/* Cards */
#Card {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {SURFACE_2}, stop:1 {SURFACE});
        border: 1px solid {BORDER}; border-radius: 16px; }}
#HeroCard {{ border: 1px solid {BORDER}; border-radius: 20px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #13213A, stop:0.55 #0F1726, stop:1 #0C121C); }}

#Notice {{ background: rgba(245,165,36,0.08); border: 1px solid rgba(245,165,36,0.35);
          border-radius: 12px; padding: 12px 14px; font-size: 12px; color: {TEXT}; }}
#GridHead {{ color: {DIM}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}

/* Pills */
#Pill {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 12px; padding: 3px 12px; min-height: 18px;
        font-size: 12px; font-weight: 600; }}

/* Big control buttons */
QPushButton#BigButton {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {SURFACE_3}, stop:1 {SURFACE_2});
    border: 1px solid {BORDER}; border-radius: 16px; min-height: 86px; }}
QPushButton#BigButton:hover {{ border: 1px solid #2C3B52; background: {SURFACE_3}; }}
QPushButton#BigButton:pressed {{ background: {SURFACE}; }}
QPushButton#BigButton:checked {{ border: 1px solid {ACCENT};
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(46,139,255,0.30), stop:1 rgba(46,139,255,0.08)); }}
QPushButton#BigButton[danger="true"]:checked {{ border: 1px solid {DANGER};
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(255,77,106,0.30), stop:1 rgba(255,77,106,0.08)); }}
#BigButtonTitle {{ font-size: 15px; font-weight: 700; background: transparent; }}
#BigButtonHint {{ color: {MUTED}; font-size: 11px; background: transparent; }}

/* Standard buttons */
QPushButton {{ background: {SURFACE_3}; border: 1px solid {BORDER}; border-radius: 10px;
              padding: 8px 16px; font-size: 13px; font-weight: 600; }}
QPushButton:hover {{ border-color: #2C3B52; }}
QPushButton:disabled {{ color: {DIM}; background: {SURFACE}; }}
QPushButton#Primary {{ border: none; color: white;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {ACCENT}, stop:1 #1A6FE0); }}
QPushButton#Primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #4A9BFF, stop:1 {ACCENT}); }}
QPushButton#Danger {{ color: {DANGER}; background: transparent; border: 1px solid rgba(255,77,106,0.45); }}
QPushButton#Danger:hover {{ background: rgba(255,77,106,0.12); }}
QPushButton#Ghost {{ background: transparent; border: 1px solid {BORDER}; color: {MUTED}; padding: 6px 10px; }}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QKeySequenceEdit, QListWidget, QPlainTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 7px 10px;
    selection-background-color: {ACCENT}; font-size: 13px; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QKeySequenceEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ color: {DIM}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; }}
QListWidget {{ padding: 6px; outline: none; }}
QListWidget::item {{ padding: 10px 10px; border-radius: 8px; margin: 2px 0; }}
QListWidget::item:hover {{ background: {SURFACE_2}; }}
QListWidget::item:selected {{ background: rgba(46,139,255,0.22); color: {TEXT}; }}

QSlider::groove:horizontal {{ height: 6px; background: {SURFACE_3}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ border-radius: 3px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2}); }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; }}

QCheckBox {{ spacing: 10px; font-size: 13px; }}
QCheckBox::indicator {{ width: 38px; height: 20px; border-radius: 10px; background: {SURFACE_3}; border: 1px solid {BORDER}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border: 1px solid {ACCENT}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: {SURFACE_3}; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; padding: 6px; border-radius: 10px; }}
QMenu::item {{ padding: 8px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: rgba(46,139,255,0.25); }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 6px 8px; }}
"""
