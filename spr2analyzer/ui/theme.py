"""Visual themes: design tokens, Qt stylesheet, plot styling and small UI helpers.

Every theme is a small palette of *tokens*; the Qt stylesheet, the QPalette, pyqtgraph
colours and the data-series colours are all derived from it, so themes can be switched
live (View > Theme).  "Daylight" is the default: a calm, high-legibility light theme that
shares its neutrals and accent blue with TraceKit, so both in-house apps look like one
family.  "Midnight" is the matching dark variant.

Design rules (see ``design_spec.md`` next to this file for the full spec):

* Text tokens meet WCAG AA (>= 4.5:1) on ``card`` and ``bg``; ``on_accent`` text meets AA
  on ``accent`` (primary buttons, selected tabs).
* Channel colours 1-4 stay distinct under deutan, protan and tritan colour vision and each
  reaches >= 4.5:1 on the plot background, so they also work as text (channel labels).
* Spacing uses a 4 px grid (``SPACE``); radii come from ``RADIUS``.

Public API (kept stable for the rest of the package):
``THEMES, DEFAULT_THEME, CURRENT, T, pt, build_qss, apply_theme, restyle_all_plots,
primary, Section, section_panel, set_row_visible, style_plot, IS_MAC, PT_SCALE, UI_FONT,
UI_STACK, MONO_FONT, MOD_KEY, LIGHT_CH, DARK_CH``.
New helpers: ``app_icon, asset_path, channel_color, series_color, series_pen, danger,
secondary, set_tone, hint_label, section_title, empty_state, toolbar_style, is_dark,
dark_variant, contrast_ratio, SPACE, RADIUS, FONT_PT``.
"""
from __future__ import annotations

import os
import re
import sys

from PySide6 import QtCore, QtGui, QtWidgets

# --------------------------------------------------------------------------- tokens
SPACE = {"xxs": 2, "xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}
RADIUS = {"sm": 4, "md": 6, "lg": 8, "xl": 12, "pill": 999}
FONT_PT = {"caption": 9, "body": 10, "label": 10, "section": 10, "title": 13, "display": 18}

# Data-series colours.  Channels 1-4 were chosen for colour-vision safety (min CIEDE76
# distance >= 15 under simulated deuteranopia/protanopia/tritanopia) and >= 5:1 contrast
# on white; 5-8 are extras for rare >4-channel files (pair them with a dash style).
LIGHT_CH = ["#0b63c5",   # Ch1 blue
            "#c2410c",   # Ch2 vermilion
            "#047857",   # Ch3 bluish green
            "#a8327f",   # Ch4 magenta
            "#7a5c00", "#5b3fc4", "#0e7490", "#9f1239"]
DARK_CH = ["#5ea2ff", "#ff8f5a", "#34c99a", "#ec84c8",
           "#e0b84a", "#a78bfa", "#38bdf8", "#fb7185"]

_BASE_LIGHT = dict(
    dark=False, on_accent="#ffffff", control="#848d99", input_border="#b8c0cb",
    disabled_text="#7a838e", disabled_bg="#f1f3f6",
    ok="#1a7f37", ok_bg="#dafbe1", warn="#8a5a00", warn_bg="#fff4d1",
    err="#c0262d", err_bg="#ffebe9", info_bg="#e8f0fe",
    ref="#8c96a3", fit="#1f2933", resid="#6e7781", cursor="#1f2933", region="#2563eb",
    tooltip_bg="#1f2933", tooltip_fg="#ffffff", grid_alpha=0.22, chevron="light", ch=LIGHT_CH)
_BASE_DARK = dict(
    dark=True, on_accent="#ffffff", control="#7d8796", input_border="#3d4555",
    disabled_text="#6b7584", disabled_bg="#1f242c",
    ok="#4ac26b", ok_bg="#12301c", warn="#e3b341", warn_bg="#3a2e10",
    err="#ff7b72", err_bg="#3d1a1a", info_bg="#1d2a4a",
    ref="#8b949e", fit="#f0f3f6", resid="#9aa4b2", cursor="#e6e9ef", region="#5e8bff",
    tooltip_bg="#e6e9ef", tooltip_fg="#12151b", grid_alpha=0.18, chevron="dark", ch=DARK_CH)


def _theme(base: dict, **kw) -> dict:
    d = dict(base)
    d.update(kw)
    d.setdefault("accent_text", d["accent"])      # accent used as text on card/bg
    d.setdefault("focus", d["accent"])
    return d


THEMES = {
    # Default: TraceKit neutrals (#f3f5f8 / #dde3ea / #1f2933) + TraceKit accent blue.
    "Daylight": _theme(_BASE_LIGHT, accent="#2563eb", accent_hover="#1d4ed8", accent_text="#1d4ed8",
                       soft="#e8f0fe", bg="#f3f5f8", card="#ffffff", alt="#f7f9fb", border="#dde3ea",
                       text="#1f2933", muted="#57606a", header="#f6f8fa", hover="#eaeef4",
                       input="#ffffff", plot_bg="#ffffff", plot_fg="#3e4c59", axis="#8a94a0",
                       lane="#f7f9fb"),
    "Ocean": _theme(_BASE_LIGHT, accent="#0b7285", accent_hover="#095c6b", soft="#d9f1f5", bg="#e9f2f5",
                    card="#fbfeff", alt="#f2f9fb", border="#c9dfe6", text="#102a33", muted="#476570",
                    header="#eef7fa", hover="#dcecf1", input="#ffffff", plot_bg="#fbfeff",
                    plot_fg="#2c4a55", axis="#6c8a95", lane="#eef7fa", region="#0b7285"),
    "Sage": _theme(_BASE_LIGHT, accent="#237a35", accent_hover="#1b632a", soft="#dcf2e0", bg="#eef3ee",
                   card="#fdfefd", alt="#f4f8f4", border="#d3ded4", text="#1d2b20", muted="#53645a",
                   header="#f3f7f3", hover="#e1eae2", input="#ffffff", plot_bg="#fdfefd",
                   plot_fg="#34453a", axis="#76877a", lane="#f3f7f3", region="#237a35"),
    "Rose": _theme(_BASE_LIGHT, accent="#b5214f", accent_hover="#961a41", soft="#fde4ec", bg="#f7f0f2",
                   card="#fffdfe", alt="#fbf5f7", border="#ead7de", text="#2d1a21", muted="#6e5862",
                   header="#fbf3f6", hover="#f2e3e8", input="#ffffff", plot_bg="#fffdfe",
                   plot_fg="#4a3540", axis="#8f7882", lane="#fbf3f6", region="#b5214f"),
    # Dark variant.  Accent is deep enough for white button text; accent_text is a lighter
    # tint for accent-coloured text on dark surfaces.
    "Midnight": _theme(_BASE_DARK, accent="#2f62d6", accent_hover="#2754bd", accent_text="#8fb0ff",
                       focus="#6f95ff", soft="#22305a", bg="#12151b", card="#1a1e26", alt="#1f242d",
                       border="#2d3440", text="#e6e9ef", muted="#a0a9b8", header="#20252e",
                       hover="#272d38", input="#20252e", plot_bg="#1a1e26", plot_fg="#c5ccd6",
                       axis="#6b7686", lane="#1e232b"),
    "Graphite": _theme(_BASE_DARK, accent="#f08c00", accent_hover="#f59f00", on_accent="#1a1a1a",
                       accent_text="#ffb84d", soft="#3d3220", bg="#161616", card="#212121", alt="#272727",
                       border="#353535", text="#ececec", muted="#a8a8a8", header="#2a2a2a",
                       hover="#323232", input="#2a2a2a", plot_bg="#212121", plot_fg="#d0d0d0",
                       axis="#777777", lane="#252525", region="#f08c00"),
}
DEFAULT_THEME = "Daylight"
DARK_DEFAULT = "Midnight"

CURRENT = dict(THEMES[DEFAULT_THEME])
CURRENT["name"] = DEFAULT_THEME


IS_MAC = sys.platform == "darwin"
# macOS renders points at 72 dpi (Windows at 96), so scale point sizes to look the same.
PT_SCALE = 1.3 if IS_MAC else 1.0
UI_FONT = "Helvetica Neue" if IS_MAC else "Segoe UI"
UI_STACK = f'"{UI_FONT}"' if IS_MAC else f'"{UI_FONT}", "Inter", sans-serif'
MONO_FONT = "Menlo" if IS_MAC else "Consolas"
MOD_KEY = "⌘" if IS_MAC else "Ctrl"   # name of the main shortcut modifier, for hint text

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def pt(n) -> str:
    """Point size string scaled for the current platform (e.g. for pyqtgraph legends)."""
    return f"{n * PT_SCALE:g}pt"


def T(key):
    return CURRENT[key]


def is_dark() -> bool:
    return bool(CURRENT.get("dark"))


def dark_variant(name: str = None) -> str:
    """Name of the theme to switch to for a light/dark toggle."""
    name = name or CURRENT.get("name", DEFAULT_THEME)
    return DEFAULT_THEME if THEMES.get(name, {}).get("dark") else DARK_DEFAULT


def asset_path(*parts) -> str:
    """Absolute path of a file in ``spr2analyzer/assets`` (forward slashes, QSS-safe)."""
    return os.path.join(ASSETS, *parts).replace("\\", "/")


_ICON = None


def app_icon() -> QtGui.QIcon:
    """Application icon (multi-size .ico on Windows, SVG/PNG elsewhere)."""
    global _ICON
    if _ICON is None:
        ico = asset_path("icon.ico")
        _ICON = QtGui.QIcon()
        if sys.platform.startswith("win") and os.path.isfile(ico):
            _ICON.addFile(ico)
        for fn in ("icon.svg", "icon.png"):
            p = asset_path(fn)
            if os.path.isfile(p):
                _ICON.addFile(p)
    return _ICON


# --------------------------------------------------------------------------- colours
def channel_color(c: int) -> str:
    pal = T("ch")
    return pal[c % len(pal)]


def series_color(kind: str) -> str:
    """Colour of a non-channel series: 'ref', 'fit', 'resid', 'cursor', 'region', 'ok', 'warn', 'err'."""
    return T(kind)


def series_pen(kind, width: float = 1.6, dash: bool = None):
    """pyqtgraph pen for a series.

    ``kind`` is a channel index (int) or one of the ``series_color`` names.  Conventions:
    channels solid 1.6 px; reference dashed; fit solid 1.4 px; residual thin 1 px.
    """
    import pyqtgraph as pg
    if isinstance(kind, int):
        col, style = channel_color(kind), QtCore.Qt.SolidLine
        if kind >= 4:                       # extra channels: add a dash so they stay distinct
            style = QtCore.Qt.DashLine
    else:
        col = series_color(kind)
        style = {"ref": QtCore.Qt.DashLine, "cursor": QtCore.Qt.DashLine}.get(kind, QtCore.Qt.SolidLine)
        width = {"fit": 1.4, "resid": 1.0}.get(kind, width)
    if dash is not None:
        style = QtCore.Qt.DashLine if dash else QtCore.Qt.SolidLine
    return pg.mkPen(col, width=width, style=style)


def contrast_ratio(a: str, b: str) -> float:
    """WCAG contrast ratio of two colours."""
    def lum(h):
        c = QtGui.QColor(h)
        out = []
        for v in (c.redF(), c.greenF(), c.blueF()):
            out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# --------------------------------------------------------------------------- stylesheet
def build_qss(t: dict) -> str:
    on_acc = t["on_accent"]
    chev = t.get("chevron", "dark" if t["dark"] else "light")
    dn = asset_path("ui", f"chevron-down-{chev}.svg")
    up = asset_path("ui", f"chevron-up-{chev}.svg")
    dark_glyph = on_acc.lower() not in ("#ffffff", "#fff", "white")
    chk = asset_path("ui", "check-dark.svg" if dark_glyph else "check.svg")
    dash = asset_path("ui", "dash-dark.svg" if dark_glyph else "dash.svg")
    return f"""
/* ---------- base ---------- */
* {{ font-family: {UI_STACK}; font-size: 10pt; color: {t['text']}; }}
QMainWindow, QDialog {{ background: {t['bg']}; }}
QWidget#Central {{ background: {t['bg']}; }}
QToolTip {{ background: {t['tooltip_bg']}; color: {t['tooltip_fg']}; border: none; padding: 6px 8px;
        border-radius: 6px; }}
QLabel {{ background: transparent; }}
QLabel:disabled {{ color: {t['disabled_text']}; }}

/* ---------- page tabs: segmented pills ---------- */
QTabWidget::pane {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 12px; top: 6px; }}
QTabWidget::tab-bar {{ left: 8px; }}
QTabBar {{ qproperty-drawBase: 0; background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 6px 14px; margin: 2px 2px;
        border-radius: 8px; font-weight: 600; border: 1px solid transparent; }}
QTabBar::tab:hover {{ background: {t['hover']}; color: {t['text']}; }}
QTabBar::tab:selected {{ background: {t['accent']}; color: {on_acc}; border: 1px solid {t['accent']}; }}
QTabBar::tab:selected:hover {{ background: {t['accent_hover']}; }}
QTabBar::tab:disabled {{ color: {t['disabled_text']}; }}
QTabBar::tab:focus {{ border: 1px solid {t['focus']}; }}
QTabBar QToolButton {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 6px; }}
/* secondary (side-panel) tabs: quieter, underline-free soft selection */
QTabWidget#SideTabs::pane {{ border-radius: 10px; top: 4px; }}
QTabWidget#SideTabs QTabBar::tab {{ padding: 4px 12px; border-radius: 7px; }}
QTabWidget#SideTabs QTabBar::tab:selected {{ background: {t['soft']}; color: {t['accent_text']};
        border: 1px solid {t['soft']}; }}

/* ---------- buttons ---------- */
QPushButton {{ background: {t['input']}; border: 1px solid {t['input_border']}; border-radius: 6px;
        padding: 5px 12px; min-height: 18px; }}
QPushButton:hover {{ background: {t['hover']}; border-color: {t['control']}; }}
QPushButton:pressed {{ background: {t['soft']}; border-color: {t['accent']}; }}
QPushButton:focus {{ border-color: {t['focus']}; }}
QPushButton:checked {{ background: {t['soft']}; border-color: {t['accent']}; color: {t['accent_text']}; }}
QPushButton:disabled {{ color: {t['disabled_text']}; background: {t['disabled_bg']}; border-color: {t['border']}; }}
QPushButton::menu-indicator {{ subcontrol-origin: padding; subcontrol-position: right center; right: 6px;
        image: url("{dn}"); width: 10px; height: 10px; }}
/* primary = the one main action of a panel (Export, Fit, Open).  TraceKit uses #Primary. */
QPushButton[primary="true"], QPushButton#Primary {{ background: {t['accent']}; color: {on_acc};
        border: 1px solid {t['accent']}; font-weight: 600; }}
QPushButton[primary="true"]:hover, QPushButton#Primary:hover {{ background: {t['accent_hover']};
        border-color: {t['accent_hover']}; }}
QPushButton[primary="true"]:pressed, QPushButton#Primary:pressed {{ background: {t['accent_hover']}; }}
QPushButton[primary="true"]:focus, QPushButton#Primary:focus {{ border: 1px solid {t['text']}; }}
QPushButton[primary="true"]:disabled, QPushButton#Primary:disabled {{ background: {t['disabled_bg']};
        color: {t['disabled_text']}; border-color: {t['border']}; }}
/* danger = destructive (Delete, Clear all): neutral until hovered */
QPushButton[danger="true"] {{ color: {t['err']}; }}
QPushButton[danger="true"]:hover {{ background: {t['err_bg']}; border-color: {t['err']}; }}
/* flat / link-like buttons */
QPushButton[flat="true"] {{ background: transparent; border: 1px solid transparent; color: {t['accent_text']}; }}
QPushButton[flat="true"]:hover {{ background: {t['hover']}; }}

QToolButton {{ border: 1px solid transparent; border-radius: 6px; padding: 3px; }}
QToolButton:hover {{ background: {t['hover']}; }}
QToolButton:pressed, QToolButton:checked {{ background: {t['soft']}; border-color: {t['soft']}; }}
QToolButton:focus {{ border-color: {t['focus']}; }}
QToolButton::menu-indicator {{ image: url("{dn}"); width: 8px; height: 8px; }}

/* ---------- toolbars (same look as TraceKit) ---------- */
QToolBar {{ background: {t['card']}; border: none; border-bottom: 1px solid {t['border']}; spacing: 4px;
        padding: 4px 8px; }}
QToolBar::separator {{ background: {t['border']}; width: 1px; margin: 4px 6px; }}
QToolBar QToolButton {{ padding: 4px 8px; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateTimeEdit {{ background: {t['input']};
        border: 1px solid {t['input_border']}; border-radius: 6px; padding: 3px 6px; min-height: 20px;
        selection-background-color: {t['accent']}; selection-color: {on_acc}; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {t['control']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{
        border: 1px solid {t['focus']}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
        background: {t['disabled_bg']}; color: {t['disabled_text']}; border-color: {t['border']}; }}
QLineEdit:read-only {{ background: {t['alt']}; }}
QComboBox {{ padding-right: 18px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 18px;
        border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url("{dn}"); width: 11px; height: 11px; }}
QComboBox::down-arrow:on {{ image: url("{up}"); }}
QComboBox QAbstractItemView {{ background: {t['card']}; border: 1px solid {t['border']}; padding: 4px;
        selection-background-color: {t['soft']}; selection-color: {t['text']}; outline: 0; }}
QAbstractSpinBox {{ padding-right: 20px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 18px;
        border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 6px; margin-top: 1px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 6px;
        margin-bottom: 1px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {t['hover']}; }}
QAbstractSpinBox::up-arrow {{ image: url("{up}"); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow {{ image: url("{dn}"); width: 9px; height: 9px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off,
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: none; }}

/* check boxes / radios: always show a visible box (3:1 boundary) */
QCheckBox, QRadioButton {{ spacing: 7px; background: transparent; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t['disabled_text']}; }}
QCheckBox::indicator, QRadioButton::indicator, QGroupBox::indicator {{ width: 14px; height: 14px;
        border: 1px solid {t['control']}; background: {t['input']}; }}
QCheckBox::indicator, QGroupBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t['accent']}; }}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border-color: {t['focus']}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked {{ background: {t['accent']};
        border-color: {t['accent']}; image: url("{chk}"); }}
QCheckBox::indicator:indeterminate {{ background: {t['accent']}; border-color: {t['accent']}; image: url("{dash}"); }}
QRadioButton::indicator:checked {{ background: {t['input']}; border: 5px solid {t['accent']};
        width: 6px; height: 6px; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: {t['disabled_bg']};
        border-color: {t['border']}; }}
/* check boxes inside item views (e.g. the "Use" column) */
QAbstractItemView::indicator {{ width: 14px; height: 14px; border: 1px solid {t['control']};
        border-radius: 4px; background: {t['input']}; }}
QAbstractItemView::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; image: url("{chk}"); }}

QSlider::groove:horizontal {{ height: 4px; background: {t['border']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t['input']}; border: 1px solid {t['control']}; width: 14px;
        height: 14px; margin: -6px 0; border-radius: 8px; }}
QSlider::handle:horizontal:hover {{ border-color: {t['accent']}; }}
QSlider::groove:vertical {{ width: 4px; background: {t['border']}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {t['input']}; border: 1px solid {t['control']}; width: 14px;
        height: 14px; margin: 0 -6px; border-radius: 8px; }}

/* ---------- item views ---------- */
QTableView, QTableWidget, QTreeWidget, QTreeView, QListView, QListWidget, QTextEdit, QPlainTextEdit {{
        background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px;
        gridline-color: {t['border']}; selection-background-color: {t['soft']}; selection-color: {t['text']};
        alternate-background-color: {t['alt']}; outline: 0; }}
QTextEdit:focus, QPlainTextEdit:focus {{ border-color: {t['focus']}; }}
QTableView::item, QTreeView::item, QListView::item {{ padding: 2px 4px; }}
QTableView::item:hover, QTreeView::item:hover, QListView::item:hover {{ background: {t['hover']}; }}
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{ background: {t['soft']};
        color: {t['text']}; }}
QHeaderView {{ background: {t['header']}; border: none; }}
QHeaderView::section {{ background: {t['header']}; color: {t['muted']}; font-weight: 600; border: none;
        border-bottom: 1px solid {t['border']}; border-right: 1px solid {t['border']}; padding: 4px 6px; }}
QHeaderView::section:last {{ border-right: none; }}
QHeaderView::up-arrow {{ image: url("{up}"); width: 9px; height: 9px; }}
QHeaderView::down-arrow {{ image: url("{dn}"); width: 9px; height: 9px; }}
QTableCornerButton::section {{ background: {t['header']}; border: none; }}

/* ---------- scrolling / splitters ---------- */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle {{ background: {t['input_border']}; border-radius: 4px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: {t['control']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 6px; }}
QSplitter::handle:vertical {{ height: 6px; }}
QSplitter::handle:hover {{ background: {t['border']}; border-radius: 3px; }}

/* ---------- containers ---------- */
QGroupBox {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; margin-top: 14px;
        padding: 12px 8px 8px 8px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {t['muted']}; }}
QFrame#Panel {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; }}
QDockWidget {{ font-weight: 600; }}
QDockWidget::title {{ background: {t['bg']}; padding: 8px 10px 6px 10px; color: {t['muted']}; text-align: left; }}
QDockWidget > QWidget {{ background: {t['card']}; }}

/* ---------- status bar ---------- */
QStatusBar {{ background: {t['card']}; color: {t['muted']}; border-top: 1px solid {t['border']};
        min-height: 24px; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {t['muted']}; padding: 0 8px; }}
QStatusBar QLabel[tone="ok"] {{ color: {t['ok']}; }}
QStatusBar QLabel[tone="warn"] {{ color: {t['warn']}; }}
QStatusBar QLabel[tone="err"] {{ color: {t['err']}; }}
QProgressBar {{ border: 1px solid {t['border']}; border-radius: 6px; background: {t['alt']}; text-align: center;
        max-height: 14px; font-size: 9pt; color: {t['muted']}; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 5px; }}

/* ---------- menus ---------- */
QMenuBar {{ background: {t['bg']}; padding: 2px 4px; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {t['hover']}; }}
QMenu {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 24px 6px 28px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t['soft']}; color: {t['text']}; }}
QMenu::item:disabled {{ color: {t['disabled_text']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}
QMenu::indicator:checked {{ image: url("{chk}"); background: {t['accent']}; border-radius: 4px; }}

QMessageBox QLabel {{ min-width: 280px; }}

/* ---------- collapsible side-panel sections ---------- */
QToolButton#SectionHeader {{ background: {t['header']}; border: 1px solid {t['border']}; border-radius: 8px;
        padding: 6px 8px; font-weight: 700; color: {t['text']}; text-align: left; }}
QToolButton#SectionHeader:hover {{ background: {t['hover']}; }}
QToolButton#SectionHeader:focus {{ border-color: {t['focus']}; }}
QToolButton#SectionHeader:checked {{ border-bottom-left-radius: 0; border-bottom-right-radius: 0; }}
QFrame#SectionBody {{ background: {t['card']}; border: 1px solid {t['border']}; border-top: none;
        border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }}

/* ---------- header bar ---------- */
QFrame#Header {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 12px; }}
QLabel#AppTitle {{ font-size: 13pt; font-weight: 700; color: {t['accent_text']}; }}
QLabel#FileName {{ font-size: 11pt; font-weight: 600; }}
QLabel#Chip {{ background: {t['alt']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 2px 9px;
        color: {t['muted']}; font-weight: 600; font-size: 9pt; }}

/* ---------- text roles ---------- */
QLabel#Hint {{ color: {t['muted']}; }}
QLabel#Caption {{ color: {t['muted']}; font-size: 9pt; }}
QLabel#SectionTitle {{ font-weight: 700; color: {t['text']}; padding: 2px 0; }}
QLabel#PageTitle {{ font-size: 13pt; font-weight: 700; }}
QLabel#Value {{ font-family: "{MONO_FONT}"; }}
QLabel#Welcome {{ color: {t['muted']}; }}
QLabel#Banner, QLabel[tone="info"] {{ background: {t['info_bg']}; border: 1px solid {t['soft']};
        border-radius: 8px; padding: 6px 10px; }}
QLabel[tone="ok"] {{ background: {t['ok_bg']}; color: {t['ok']}; border-radius: 8px; padding: 6px 10px; }}
QLabel[tone="warn"] {{ background: {t['warn_bg']}; color: {t['warn']}; border-radius: 8px; padding: 6px 10px; }}
QLabel[tone="err"] {{ background: {t['err_bg']}; color: {t['err']}; border-radius: 8px; padding: 6px 10px; }}

/* ---------- empty states ---------- */
QFrame#EmptyState {{ background: transparent; border: none; }}
QLabel#EmptyIcon {{ background: transparent; }}
QLabel#EmptyTitle {{ font-size: 15pt; font-weight: 700; color: {t['text']}; }}
QLabel#EmptyText {{ color: {t['muted']}; font-size: 10pt; }}
QFrame#DropZone {{ background: {t['card']}; border: 2px dashed {t['input_border']}; border-radius: 16px; }}

/* ---------- plot chrome ---------- */
QFrame#EventPopup {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QFrame#PlotOverlay {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 6px; }}
QFrame#PlotOverlay QToolButton {{ border: none; padding: 0px 4px; font-size: 11pt; min-width: 18px; min-height: 20px; }}
QFrame#PlotOverlay QToolButton:hover {{ background: {t['hover']}; }}
QFrame#PlotOverlay QToolButton:checked {{ background: {t['accent']}; color: {on_acc}; }}
"""


def apply_theme(app: QtWidgets.QApplication, name: str = None):
    import pyqtgraph as pg
    name = name if name in THEMES else DEFAULT_THEME
    CURRENT.clear()
    CURRENT.update(THEMES[name])
    CURRENT["name"] = name
    t = CURRENT
    app.setStyle("Fusion")
    pal = QtGui.QPalette()
    for role, key in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.Base, "card"),
                      (QtGui.QPalette.AlternateBase, "alt"), (QtGui.QPalette.Button, "input"),
                      (QtGui.QPalette.WindowText, "text"), (QtGui.QPalette.Text, "text"),
                      (QtGui.QPalette.ButtonText, "text"), (QtGui.QPalette.ToolTipBase, "tooltip_bg"),
                      (QtGui.QPalette.ToolTipText, "tooltip_fg"), (QtGui.QPalette.PlaceholderText, "muted"),
                      (QtGui.QPalette.Highlight, "accent"), (QtGui.QPalette.HighlightedText, "on_accent"),
                      (QtGui.QPalette.Mid, "border"), (QtGui.QPalette.Midlight, "alt"),
                      (QtGui.QPalette.Dark, "control"), (QtGui.QPalette.Link, "accent_text"),
                      (QtGui.QPalette.Light, "card"), (QtGui.QPalette.BrightText, "err")):
        pal.setColor(role, QtGui.QColor(t[key]))
    for role in (QtGui.QPalette.WindowText, QtGui.QPalette.Text, QtGui.QPalette.ButtonText):
        pal.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(t["disabled_text"]))
    app.setPalette(pal)
    app.setFont(QtGui.QFont(UI_FONT, round(10 * PT_SCALE)))
    try:
        if app.windowIcon().isNull():
            app.setWindowIcon(app_icon())
    except Exception:  # noqa: BLE001
        pass
    qss = build_qss(t)
    if PT_SCALE != 1.0:
        qss = re.sub(r"(\d+(?:\.\d+)?)pt\b", lambda m: pt(float(m.group(1))), qss)
    app.setStyleSheet(qss)
    pg.setConfigOptions(background=t["plot_bg"], foreground=t["plot_fg"], antialias=True)
    restyle_all_plots(app)


def restyle_all_plots(app):
    import pyqtgraph as pg
    for w in app.allWidgets():
        if isinstance(w, pg.PlotWidget):
            lane = getattr(w, "is_event_lane", False)
            w.setBackground(T("lane") if lane else T("plot_bg"))
            if not lane:
                style_plot(w)
            leg = w.getPlotItem().legend
            if leg is not None:
                try:
                    leg.setLabelTextColor(T("plot_fg"))
                    bg = QtGui.QColor(T("card"))
                    bg.setAlpha(225)                 # translucent so data under it stays visible
                    leg.setBrush(pg.mkBrush(bg))
                    leg.setPen(pg.mkPen(T("border")))
                except Exception:
                    pass


# --------------------------------------------------------------------------- widget helpers
def _repolish(w: QtWidgets.QWidget):
    st = w.style()
    st.unpolish(w)
    st.polish(w)
    w.update()


def primary(btn: QtWidgets.QPushButton) -> QtWidgets.QPushButton:
    """Mark the single main action of a panel/dialog (accent fill)."""
    btn.setProperty("primary", True)
    btn.setStyleSheet("")
    _repolish(btn)
    return btn


def danger(btn: QtWidgets.QPushButton) -> QtWidgets.QPushButton:
    """Mark a destructive action (Delete, Clear all): red text, red hover."""
    btn.setProperty("danger", True)
    _repolish(btn)
    return btn


def secondary(btn: QtWidgets.QPushButton) -> QtWidgets.QPushButton:
    """Undo ``primary``/``danger`` on a button (e.g. after the main action has moved)."""
    btn.setProperty("primary", False)
    btn.setProperty("danger", False)
    _repolish(btn)
    return btn


def set_tone(label: QtWidgets.QLabel, tone: str = None) -> QtWidgets.QLabel:
    """Colour a label as a status message: 'ok', 'warn', 'err', 'info' or None (plain)."""
    label.setProperty("tone", tone or "")
    _repolish(label)
    return label


def hint_label(text: str, wrap: bool = True) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setObjectName("Hint")
    lab.setWordWrap(wrap)
    return lab


def section_title(text: str) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setObjectName("SectionTitle")
    return lab


def toolbar_style(tb: QtWidgets.QToolBar) -> QtWidgets.QToolBar:
    """TraceKit-style main toolbar: fixed, text beside icon, 18 px icons."""
    tb.setMovable(False)
    tb.setFloatable(False)
    tb.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
    tb.setIconSize(QtCore.QSize(18, 18))
    return tb


def empty_state(title: str, text: str = "", actions=(), icon: bool = True,
                parent=None) -> QtWidgets.QFrame:
    """Centred empty-state block: app glyph, title, one line of guidance and buttons.

    ``actions`` is a sequence of ``(label, callback)`` or ``(label, callback, is_primary)``.
    """
    fr = QtWidgets.QFrame(parent)
    fr.setObjectName("EmptyState")
    v = QtWidgets.QVBoxLayout(fr)
    v.setContentsMargins(SPACE["xl"], SPACE["xl"], SPACE["xl"], SPACE["xl"])
    v.setSpacing(SPACE["md"])
    v.addStretch(1)
    if icon:
        ic = QtWidgets.QLabel()
        ic.setObjectName("EmptyIcon")
        ic.setPixmap(app_icon().pixmap(64, 64))
        ic.setAlignment(QtCore.Qt.AlignCenter)
        v.addWidget(ic)
    tl = QtWidgets.QLabel(title)
    tl.setObjectName("EmptyTitle")
    tl.setAlignment(QtCore.Qt.AlignCenter)
    v.addWidget(tl)
    if text:
        tx = QtWidgets.QLabel(text)
        tx.setObjectName("EmptyText")
        tx.setAlignment(QtCore.Qt.AlignCenter)
        tx.setWordWrap(True)
        tx.setMaximumWidth(560)
        tx.setMinimumWidth(360)
        h0 = QtWidgets.QHBoxLayout()
        h0.addStretch(1)
        h0.addWidget(tx)
        h0.addStretch(1)
        v.addLayout(h0)
    if actions:
        h = QtWidgets.QHBoxLayout()
        h.setSpacing(SPACE["sm"])
        h.addStretch(1)
        for k, a in enumerate(actions):
            label, cb = a[0], a[1]
            is_primary = a[2] if len(a) > 2 else k == 0
            b = QtWidgets.QPushButton(label)
            b.setMinimumWidth(140)
            if is_primary:
                primary(b)
            b.clicked.connect(lambda *_, f=cb: f())
            h.addWidget(b)
        h.addStretch(1)
        v.addSpacing(SPACE["xs"])
        v.addLayout(h)
    v.addStretch(2)
    return fr


class Section(QtWidgets.QWidget):
    """Collapsible section with a clickable header. State is remembered per ``key``."""

    _settings = None

    def __init__(self, title: str, key: str = None, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.key = key
        self.btn = QtWidgets.QToolButton()
        self.btn.setObjectName("SectionHeader")
        self.btn.setText(title)
        self.btn.setCheckable(True)
        self.btn.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.btn.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.btn.setIconSize(QtCore.QSize(10, 10))
        self.body = QtWidgets.QFrame()
        self.body.setObjectName("SectionBody")
        self.lay = QtWidgets.QVBoxLayout(self.body)
        self.lay.setContentsMargins(SPACE["sm"], SPACE["sm"] - 2, SPACE["sm"], SPACE["sm"])
        self.lay.setSpacing(SPACE["sm"] - 2)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.btn)
        v.addWidget(self.body)
        if key and Section._settings is not None:
            st = Section._settings.value(f"section/{key}")
            if st is not None:
                expanded = str(st).lower() in ("true", "1")
        self.btn.toggled.connect(self._toggled)
        self.btn.setChecked(expanded)
        self._toggled(expanded)

    def _toggled(self, on):
        self.btn.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)
        self.body.setVisible(on)
        if self.key and Section._settings is not None:
            Section._settings.setValue(f"section/{self.key}", on)

    def addWidget(self, w, stretch=0):
        self.lay.addWidget(w, stretch)
        return w

    def addLayout(self, l):
        self.lay.addLayout(l)
        return l

    def form(self) -> QtWidgets.QFormLayout:
        f = QtWidgets.QFormLayout()
        f.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        f.setHorizontalSpacing(SPACE["sm"])
        f.setVerticalSpacing(SPACE["sm"] - 2)
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.lay.addLayout(f)
        return f


def section_panel(*sections, stretch=True) -> QtWidgets.QScrollArea:
    """Vertical stack of sections inside a scroll area (the right-hand side panel of a page)."""
    w = QtWidgets.QWidget()
    v = QtWidgets.QVBoxLayout(w)
    v.setContentsMargins(SPACE["sm"], SPACE["sm"], SPACE["sm"] + 2, SPACE["sm"])
    v.setSpacing(SPACE["sm"])
    for s in sections:
        if isinstance(s, QtWidgets.QLayout):
            v.addLayout(s)
        else:
            v.addWidget(s)
    if stretch:
        v.addStretch(1)
    sc = QtWidgets.QScrollArea()
    sc.setWidget(w)
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    return sc


def set_row_visible(form: QtWidgets.QFormLayout, field: QtWidgets.QWidget, visible: bool):
    """Show/hide a QFormLayout row (label + field) by its field widget."""
    try:
        form.setRowVisible(field, visible)          # Qt >= 6.4
        return
    except (AttributeError, TypeError):
        pass
    lab = form.labelForField(field)
    if lab is not None:
        lab.setVisible(visible)
    field.setVisible(visible)


def style_plot(w):
    """Axis styling for the current theme: 9.5 pt tick numbers, 11 pt semibold axis titles."""
    import pyqtgraph as pg
    pi = w.getPlotItem()
    tick_font = QtGui.QFont(UI_FONT, round(9 * PT_SCALE))
    tick_font.setPointSizeF(9.5 * PT_SCALE)
    for name in ("left", "bottom", "right", "top"):
        ax = pi.getAxis(name)
        ax.setPen(pg.mkPen(T("axis"), width=1))
        ax.setTextPen(pg.mkPen(T("plot_fg")))
        ax.setTickFont(tick_font)
        ax.enableAutoSIPrefix(False)       # never relabel axes as "(x0.001)"
        ax.labelStyle = {"font-size": pt(11), "font-weight": "600", "color": T("text")}
        if hasattr(ax, "_updateLabel"):
            ax._updateLabel()
    pi.getAxis("left").setWidth(80)
    pi.getAxis("bottom").setHeight(46)
    return w
