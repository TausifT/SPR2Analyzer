"""Visual themes: floating card layout, pill tabs, collapsible sections, plot styling.

Each theme is a small palette; the Qt stylesheet, pyqtgraph colours and channel colours
are all derived from it, so themes can be switched live (View ▸ Theme).
"""
from __future__ import annotations

import re
import sys

from PySide6 import QtCore, QtGui, QtWidgets

LIGHT_CH = ["#1f5fd1", "#d62728", "#2ca02c", "#17a2b8", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2"]
DARK_CH = ["#7d9cff", "#ff6b6b", "#5fd97a", "#3bc9db", "#c3a6ff", "#ffa94d", "#e9b38f", "#f783ac"]

THEMES = {
    "Daylight": dict(dark=False, accent="#3b5bdb", accent_hover="#364fc7", soft="#e7ecff", bg="#eef1f6",
                     card="#ffffff", alt="#f8f9fb", border="#dde2ea", text="#1f2933", muted="#61707f",
                     header="#f5f7fa", hover="#e2e7f0", input="#ffffff", plot_bg="#ffffff",
                     plot_fg="#3e4c59", axis="#7b8794", lane="#f7f9fc", ch=LIGHT_CH),
    "Ocean": dict(dark=False, accent="#0b7285", accent_hover="#0c6577", soft="#d5f2f6", bg="#e3eff3",
                  card="#fbfeff", alt="#f2f9fb", border="#c9dfe6", text="#102a33", muted="#4b6b76",
                  header="#eef7fa", hover="#d7ebf1", input="#ffffff", plot_bg="#fbfeff",
                  plot_fg="#2c4a55", axis="#6c8a95", lane="#eef7fa", ch=LIGHT_CH),
    "Sage": dict(dark=False, accent="#2b8a3e", accent_hover="#237032", soft="#dcf2e0", bg="#ecf1ec",
                 card="#fdfefd", alt="#f4f8f4", border="#d3ded4", text="#1d2b20", muted="#5a6b5d",
                 header="#f3f7f3", hover="#dfe9e0", input="#ffffff", plot_bg="#fdfefd",
                 plot_fg="#34453a", axis="#76877a", lane="#f3f7f3", ch=LIGHT_CH),
    "Rose": dict(dark=False, accent="#c2255c", accent_hover="#a61e4d", soft="#fde2ea", bg="#f6eef1",
                 card="#fffdfe", alt="#fbf5f7", border="#ead7de", text="#2d1a21", muted="#76606a",
                 header="#fbf3f6", hover="#f1e1e7", input="#ffffff", plot_bg="#fffdfe",
                 plot_fg="#4a3540", axis="#8f7882", lane="#fbf3f6", ch=LIGHT_CH),
    "Midnight": dict(dark=True, accent="#5c7cfa", accent_hover="#748ffc", soft="#2a3356", bg="#12151b",
                     card="#1b1f27", alt="#20252e", border="#2d3440", text="#e6e9ef", muted="#98a2b3",
                     header="#222833", hover="#2a313d", input="#232934", plot_bg="#1b1f27",
                     plot_fg="#c5ccd6", axis="#6b7686", lane="#1f242d", ch=DARK_CH),
    "Graphite": dict(dark=True, accent="#f08c00", accent_hover="#f59f00", soft="#3d3220", bg="#161616",
                     card="#212121", alt="#272727", border="#353535", text="#ececec", muted="#a3a3a3",
                     header="#2a2a2a", hover="#323232", input="#2a2a2a", plot_bg="#212121",
                     plot_fg="#d0d0d0", axis="#777777", lane="#252525", ch=DARK_CH),
}
DEFAULT_THEME = "Daylight"

CURRENT = dict(THEMES[DEFAULT_THEME])
CURRENT["name"] = DEFAULT_THEME


IS_MAC = sys.platform == "darwin"
# macOS renders points at 72 dpi (Windows at 96), so scale point sizes to look the same.
PT_SCALE = 1.3 if IS_MAC else 1.0
UI_FONT = "Helvetica Neue" if IS_MAC else "Segoe UI"
UI_STACK = f'"{UI_FONT}"' if IS_MAC else f'"{UI_FONT}", "Inter", sans-serif'
MONO_FONT = "Menlo" if IS_MAC else "Consolas"
MOD_KEY = "⌘" if IS_MAC else "Ctrl"   # name of the main shortcut modifier, for hint text


def pt(n) -> str:
    """Point size string scaled for the current platform (e.g. for pyqtgraph legends)."""
    return f"{n * PT_SCALE:g}pt"


def T(key):
    return CURRENT[key]


def build_qss(t: dict) -> str:
    sel_text = "#ffffff"
    return f"""
* {{ font-family: {UI_STACK}; font-size: 10pt; color: {t['text']}; }}
QMainWindow, QDialog {{ background: {t['bg']}; }}
QWidget#Central {{ background: {t['bg']}; }}
QToolTip {{ background: #24292f; color: white; border: none; padding: 5px 8px; border-radius: 6px; }}
QLabel {{ background: transparent; }}

QTabWidget::pane {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 14px; top: 8px; }}
QTabWidget::tab-bar {{ left: 10px; }}
QTabBar {{ qproperty-drawBase: 0; background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 6px 15px; margin: 2px 3px;
                border-radius: 14px; font-weight: 600; border: 1px solid transparent; }}
QTabBar::tab:hover {{ background: {t['hover']}; color: {t['text']}; }}
QTabBar::tab:selected {{ background: {t['accent']}; color: {sel_text}; border: 1px solid {t['accent_hover']}; }}
QTabBar::tab:disabled {{ color: {t['muted']}; }}
QTabWidget#SideTabs::pane {{ border-radius: 10px; top: 4px; }}
QTabWidget#SideTabs QTabBar::tab {{ padding: 4px 12px; }}

QPushButton {{ background: {t['input']}; border: 1px solid {t['border']}; border-radius: 7px; padding: 5px 12px; }}
QPushButton:hover {{ background: {t['soft']}; border-color: {t['accent']}; }}
QPushButton:pressed {{ background: {t['soft']}; }}
QPushButton:disabled {{ color: {t['muted']}; }}
QPushButton[primary="true"] {{ background: {t['accent']}; color: {sel_text}; border: 1px solid {t['accent_hover']}; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {t['accent_hover']}; }}
QToolButton {{ border-radius: 6px; padding: 3px; }}
QToolButton:hover {{ background: {t['hover']}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {t['input']}; border: 1px solid {t['border']};
        border-radius: 6px; padding: 3px 6px; min-height: 22px; selection-background-color: {t['accent']};
        selection-color: {sel_text}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {t['accent']}; }}
QComboBox QAbstractItemView {{ background: {t['card']}; border: 1px solid {t['border']};
        selection-background-color: {t['soft']}; selection-color: {t['text']}; outline: 0; }}
QCheckBox, QRadioButton {{ spacing: 6px; background: transparent; }}

QTableView, QTableWidget, QTreeWidget, QTreeView, QTextEdit, QListWidget {{ background: {t['card']};
        border: 1px solid {t['border']}; border-radius: 8px; gridline-color: {t['alt']};
        selection-background-color: {t['soft']}; selection-color: {t['text']};
        alternate-background-color: {t['alt']}; }}
QHeaderView {{ background: {t['header']}; }}
QHeaderView::section {{ background: {t['header']}; color: {t['muted']}; font-weight: 600; border: none;
        border-bottom: 1px solid {t['border']}; border-right: 1px solid {t['alt']}; padding: 4px 6px; }}
QTableCornerButton::section {{ background: {t['header']}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {t['border']}; border-radius: 4px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: {t['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {t['border']}; }}
QGroupBox {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; margin-top: 14px;
        padding: 10px 8px 8px 8px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {t['muted']}; }}
QDockWidget {{ font-weight: 600; }}
QDockWidget::title {{ background: {t['bg']}; padding: 6px 8px; color: {t['muted']}; }}
QStatusBar {{ background: {t['bg']}; color: {t['muted']}; }}
QStatusBar QLabel {{ color: {t['muted']}; }}
QProgressBar {{ border: 1px solid {t['border']}; border-radius: 6px; background: {t['card']}; text-align: center; height: 14px; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 5px; }}
QMenuBar {{ background: {t['bg']}; }}
QMenuBar::item:selected {{ background: {t['hover']}; border-radius: 4px; }}
QMenu {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 5px 18px 5px 24px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t['soft']}; color: {t['text']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 6px; }}

QToolButton#SectionHeader {{ background: {t['header']}; border: 1px solid {t['border']}; border-radius: 8px;
        padding: 5px 8px; font-weight: 700; color: {t['text']}; text-align: left; }}
QToolButton#SectionHeader:hover {{ background: {t['soft']}; border-color: {t['accent']}; }}
QToolButton#SectionHeader:checked {{ border-bottom-left-radius: 0; border-bottom-right-radius: 0; }}
QFrame#SectionBody {{ background: {t['card']}; border: 1px solid {t['border']}; border-top: none;
        border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }}

QFrame#Header {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 12px; }}
QLabel#AppTitle {{ font-size: 13pt; font-weight: 700; color: {t['accent']}; }}
QLabel#FileName {{ font-size: 11pt; font-weight: 600; }}
QLabel#Chip {{ background: {t['header']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 2px 10px;
        color: {t['muted']}; font-weight: 600; }}
QLabel#Hint {{ color: {t['muted']}; }}
QLabel#Welcome {{ color: {t['muted']}; }}
QFrame#EventPopup {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QFrame#PlotOverlay {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 6px; }}
QFrame#PlotOverlay QToolButton {{ border: none; padding: 0px 4px; font-size: 11pt; min-width: 18px; min-height: 20px; }}
QFrame#PlotOverlay QToolButton:hover {{ background: {t['soft']}; }}
QFrame#PlotOverlay QToolButton:checked {{ background: {t['accent']}; color: {sel_text}; }}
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
                      (QtGui.QPalette.ButtonText, "text"), (QtGui.QPalette.ToolTipBase, "card"),
                      (QtGui.QPalette.ToolTipText, "text"), (QtGui.QPalette.PlaceholderText, "muted"),
                      (QtGui.QPalette.Highlight, "accent"), (QtGui.QPalette.Mid, "border")):
        pal.setColor(role, QtGui.QColor(t[key]))
    pal.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor("#ffffff"))
    app.setPalette(pal)
    app.setFont(QtGui.QFont(UI_FONT, round(10 * PT_SCALE)))
    qss = build_qss(t)
    if PT_SCALE != 1.0:
        qss = re.sub(r"(\d+(?:\.\d+)?)pt\b", lambda m: pt(float(m.group(1))), qss)
    app.setStyleSheet(qss)
    pg.setConfigOptions(background=t["plot_bg"], foreground=t["plot_fg"])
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
                    leg.setBrush(pg.mkBrush(QtGui.QColor(T("card")).darker(100 if not T("dark") else 100)))
                    leg.setPen(pg.mkPen(T("border")))
                except Exception:
                    pass


def primary(btn: QtWidgets.QPushButton) -> QtWidgets.QPushButton:
    btn.setProperty("primary", True)
    btn.setStyleSheet("")
    return btn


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
        self.body = QtWidgets.QFrame()
        self.body.setObjectName("SectionBody")
        self.lay = QtWidgets.QVBoxLayout(self.body)
        self.lay.setContentsMargins(8, 6, 8, 8)
        self.lay.setSpacing(6)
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
        f.setHorizontalSpacing(8)
        f.setVerticalSpacing(6)
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.lay.addLayout(f)
        return f


def section_panel(*sections, stretch=True) -> QtWidgets.QScrollArea:
    """Vertical stack of sections inside a scroll area."""
    w = QtWidgets.QWidget()
    v = QtWidgets.QVBoxLayout(w)
    v.setContentsMargins(6, 6, 8, 6)
    v.setSpacing(8)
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
    """Bold, larger axis labels and tick numbers, coloured for the current theme."""
    import pyqtgraph as pg
    pi = w.getPlotItem()
    tick_font = QtGui.QFont(UI_FONT, round(10 * PT_SCALE))
    for name in ("left", "bottom", "right", "top"):
        ax = pi.getAxis(name)
        ax.setPen(pg.mkPen(T("axis"), width=1))
        ax.setTextPen(pg.mkPen(T("plot_fg")))
        ax.setTickFont(tick_font)
        ax.enableAutoSIPrefix(False)       # never relabel axes as "(x0.001)"
        ax.labelStyle = {"font-size": pt(12), "font-weight": "bold", "color": T("text")}
        if hasattr(ax, "_updateLabel"):
            ax._updateLabel()
    pi.getAxis("left").setWidth(84)
    pi.getAxis("bottom").setHeight(48)
    return w
