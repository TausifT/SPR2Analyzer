"""Time-based graphs: automatic Y, Shift-for-Y zooming, zoom history and a corner toolbar.

Behaviour
* Y follows the data visible in the current time window (auto) unless pinned.
* Plain wheel / left-drag / right-drag act on time (x) only.
* Shift + wheel / drag (or dragging on the Y axis) act on Y and pin it (thumbtack on).
* The thumbtack releases the pin and returns to automatic Y.
* Every user zoom/pan is recorded so it can be undone with Back.
"""
from __future__ import annotations

import time

import numpy as np
import pyqtgraph as pg
from pyqtgraph import functions as fn
from pyqtgraph.Point import Point
from PySide6 import QtCore, QtGui, QtWidgets


def glyph_icon(kind: str, size: int = 16) -> QtGui.QIcon:
    """Line icons drawn with QPainter (Segoe UI lacks ⟲ ⤢ 📌), in the theme's text colour."""
    from .theme import T
    dpr = 2
    pm = QtGui.QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(T("text")), 1.6)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    pen.setJoinStyle(QtCore.Qt.RoundJoin)
    p.setPen(pen)
    s, m = size, 3.0
    c = s / 2

    def arrow(x0, y0, x1, y1, both=True):
        p.drawLine(QtCore.QPointF(x0, y0), QtCore.QPointF(x1, y1))
        import math
        a = math.atan2(y1 - y0, x1 - x0)
        for (xa, ya, aa) in ((x1, y1, a), (x0, y0, a + math.pi)) if both else ((x1, y1, a),):
            for d in (2.5, -2.5):
                p.drawLine(QtCore.QPointF(xa, ya), QtCore.QPointF(xa - 3.5 * math.cos(aa + d / 4),
                                                                    ya - 3.5 * math.sin(aa + d / 4)))
    if kind == "back":
        p.drawArc(QtCore.QRectF(m, m, s - 2 * m, s - 2 * m), 90 * 16, 270 * 16)
        p.drawLine(QtCore.QPointF(c, m), QtCore.QPointF(c - 3.5, m - 0.5 + 2.5))
        p.drawLine(QtCore.QPointF(c, m), QtCore.QPointF(c - 3, m - 2.5 + 0.5))
    elif kind == "fity":
        arrow(c, m - 0.5, c, s - m + 0.5)
    elif kind == "fitx":
        arrow(m - 0.5, c, s - m + 0.5, c)
    elif kind == "all":
        arrow(m, s - m, s - m, m)
        arrow(m, m, s - m, s - m)
    elif kind == "pin":
        p.drawLine(QtCore.QPointF(c, c + 1), QtCore.QPointF(c, s - 1.5))
        p.drawLine(QtCore.QPointF(c - 4.5, c + 1), QtCore.QPointF(c + 4.5, c + 1))
        p.drawRoundedRect(QtCore.QRectF(c - 2.5, 2, 5, c - 1), 1.2, 1.2)
    p.end()
    return QtGui.QIcon(pm)


class TimeViewBox(pg.ViewBox):
    sigPinChanged = QtCore.Signal(bool)
    sigDoubleClicked = QtCore.Signal(float)      # x (data units) of a left double-click

    def mouseClickEvent(self, ev):
        if ev.button() == QtCore.Qt.LeftButton and ev.double():
            ev.accept()
            self.sigDoubleClicked.emit(float(self.mapSceneToView(ev.scenePos()).x()))
            return
        super().mouseClickEvent(ev)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.pinned = False
        self.history = []
        self._last_push = 0.0
        self.setAutoVisible(y=True)
        self.enableAutoRange(y=True)

    # ------------------------------------------------------------------ pin
    def set_pinned(self, on: bool):
        on = bool(on)
        if on:
            self.enableAutoRange(y=False)
        else:
            self.setAutoVisible(y=True)
            self.enableAutoRange(y=True)
        if on != self.pinned:
            self.pinned = on
            self.sigPinChanged.emit(on)

    # -------------------------------------------------------------- history
    def push_history(self, force=False):
        now = time.monotonic()
        recent = now - self._last_push < 0.6
        self._last_push = now
        if recent and not force:
            return                      # same continuous gesture (wheel ticks)
        (x0, x1), (y0, y1) = self.viewRange()
        st = (x0, x1, y0, y1, self.pinned, bool(self.state["autoRange"][0]))
        if not self.history or self.history[-1] != st:
            self.history.append(st)
            del self.history[:-50]

    def back(self):
        if not self.history:
            return
        x0, x1, y0, y1, pinned, xauto = self.history.pop()
        self._last_push = 0.0
        if xauto:
            self.enableAutoRange(x=True)
        else:
            self.setXRange(x0, x1, padding=0)
        if pinned:
            self.set_pinned(True)
            self.setYRange(y0, y1, padding=0)
        else:
            self.set_pinned(False)

    # --------------------------------------------------------------- actions
    def zoom_time(self, factor):
        self.push_history(force=True)
        x0, x1 = self.viewRange()[0]
        c = 0.5 * (x0 + x1)
        h = 0.5 * (x1 - x0) * factor
        self.setXRange(c - h, c + h, padding=0)

    def fit_all(self):
        self.push_history(force=True)
        self.enableAutoRange(x=True)
        self.set_pinned(False)

    def _data(self):
        out = []
        for it in self.addedItems:
            if isinstance(it, pg.PlotDataItem) and it.isVisible():
                x, y = it.getData()
                if x is not None and len(x):
                    out.append((np.asarray(x, float), np.asarray(y, float)))
        return out

    def fit_y(self):
        """Fit Y to the data in the visible time window (keeps the pin state)."""
        self.push_history(force=True)
        if not self.pinned:
            self.enableAutoRange(y=True)
            return
        x0, x1 = self.viewRange()[0]
        lo, hi = np.inf, -np.inf
        for x, y in self._data():
            m = (x >= x0) & (x <= x1) & np.isfinite(y)
            if m.any():
                lo, hi = min(lo, y[m].min()), max(hi, y[m].max())
        if np.isfinite(lo):
            pad = 0.05 * ((hi - lo) or abs(hi) or 1.0)
            self.setYRange(lo - pad, hi + pad, padding=0)

    def fit_x(self):
        """Fit time to the span where data lies inside the current Y window."""
        self.push_history(force=True)
        y0, y1 = self.viewRange()[1]
        lo, hi = np.inf, -np.inf
        for x, y in self._data():
            m = (y >= y0) & (y <= y1) & np.isfinite(x)
            if m.any():
                lo, hi = min(lo, x[m].min()), max(hi, x[m].max())
        if np.isfinite(lo) and hi > lo:
            keep_y = self.viewRange()[1]
            self.setXRange(lo, hi, padding=0.02)
            if self.pinned:
                self.setYRange(*keep_y, padding=0)

    # ----------------------------------------------------------------- mouse
    def _map_delta(self, d):
        tr = fn.invertQTransform(self.childGroup.transform())
        return tr.map(d) - tr.map(Point(0, 0))

    def _center(self, pos):
        return Point(fn.invertQTransform(self.childGroup.transform()).map(pos))

    def wheelEvent(self, ev, axis=None):
        shift = bool(ev.modifiers() & QtCore.Qt.ShiftModifier) or axis == 1
        delta = ev.delta()
        if delta == 0:
            try:
                ad = ev.angleDelta()
                delta = ad.y() or ad.x()      # Shift+wheel is reported as horizontal on some systems
            except AttributeError:
                pass
        if delta == 0:
            ev.ignore()
            return
        s = 1.02 ** (delta * self.state["wheelScaleFactor"])
        self.push_history()
        if shift:
            self.set_pinned(True)
            self.scaleBy(y=s, center=self._center(ev.pos()))
        else:
            self.scaleBy(x=s, center=self._center(ev.pos()))
        ev.accept()

    def mouseDragEvent(self, ev, axis=None):
        shift = bool(ev.modifiers() & QtCore.Qt.ShiftModifier) or axis == 1
        if ev.button() == QtCore.Qt.LeftButton:
            ev.accept()
            if ev.isStart():
                self.push_history(force=True)
            d = self._map_delta(-(ev.pos() - ev.lastPos()))
            if shift:
                self.set_pinned(True)
                self.translateBy(y=d.y())
            else:
                self.translateBy(x=d.x())
        elif ev.button() == QtCore.Qt.RightButton:
            ev.accept()
            if ev.isStart():
                self.push_history(force=True)
            dif = ev.screenPos() - ev.lastScreenPos()
            c = self._center(ev.buttonDownPos(QtCore.Qt.RightButton))
            if shift:
                self.set_pinned(True)
                self.scaleBy(y=1.01 ** dif.y(), center=c)
            else:
                self.scaleBy(x=1.01 ** (-dif.x()), center=c)
        else:
            super().mouseDragEvent(ev, axis)


class PlotOverlay(QtWidgets.QFrame):
    """Floating toolbar in the top-left corner of a time plot."""

    BTNS = [("back", "⟲", "Back — undo the last zoom/pan"),
            ("zin", "+", "Zoom in (time)"),
            ("zout", "−", "Zoom out (time)"),
            ("fity", "↕", "Autoscale Y to the visible time window"),
            ("fitx", "↔", "Fit time to the data inside the visible Y range"),
            ("all", "⤢", "Fit all — whole experiment, Y back to automatic")]

    def __init__(self, plot: pg.PlotWidget, vb: TimeViewBox):
        super().__init__(plot)
        self.plot, self.vb = plot, vb
        self.setObjectName("PlotOverlay")      # styled by the theme stylesheet
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(3, 1, 3, 1)
        lay.setSpacing(1)
        self.buttons = {}
        for key, txt, tip in self.BTNS:
            b = QtWidgets.QToolButton()
            if key in ("back", "fity", "fitx", "all"):
                b.setIcon(glyph_icon(key))
            else:
                b.setText(txt)
            b.setToolTip(tip)
            b.setFocusPolicy(QtCore.Qt.NoFocus)
            lay.addWidget(b)
            self.buttons[key] = b
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.VLine)
        sep.setObjectName("OverlaySep")
        from .theme import T
        pal = sep.palette()
        pal.setColor(QtGui.QPalette.WindowText, QtGui.QColor(T("border")))
        sep.setPalette(pal)
        lay.addWidget(sep)
        self.pin = QtWidgets.QToolButton()
        self.pin.setCheckable(True)
        self.pin.setIcon(glyph_icon("pin"))
        self.pin.setFocusPolicy(QtCore.Qt.NoFocus)
        lay.addWidget(self.pin)
        self.buttons["back"].clicked.connect(vb.back)
        self.buttons["zin"].clicked.connect(lambda: vb.zoom_time(0.5))
        self.buttons["zout"].clicked.connect(lambda: vb.zoom_time(2.0))
        self.buttons["fity"].clicked.connect(vb.fit_y)
        self.buttons["fitx"].clicked.connect(vb.fit_x)
        self.buttons["all"].clicked.connect(vb.fit_all)
        self.pin.toggled.connect(self._pin_clicked)
        vb.sigPinChanged.connect(self._pin_changed)
        vb.sigResized.connect(self.reposition)
        self._pin_changed(vb.pinned)
        self.show()
        QtCore.QTimer.singleShot(0, self.reposition)

    def _pin_clicked(self, on):
        if on != self.vb.pinned:
            self.vb.push_history(force=True)
            self.vb.set_pinned(on)

    def _pin_changed(self, on):
        self.pin.blockSignals(True)
        self.pin.setChecked(on)
        self.pin.blockSignals(False)
        self.pin.setToolTip("Y is PINNED (manual) — click to return to automatic Y." if on else
                            "Y is automatic (follows the visible data).\n"
                            "Shift+wheel or Shift+drag adjusts Y and pins it; click here to pin the current Y.")

    def reposition(self, *a):
        r = self.vb.sceneBoundingRect()
        p = self.plot.mapFromScene(r.topLeft())
        self.adjustSize()
        self.move(int(p.x()) + 6, int(p.y()) + 6)
        self.raise_()


def make_time_plot(xlabel="", ylabel="", legend=True) -> pg.PlotWidget:
    vb = TimeViewBox()
    w = pg.PlotWidget(viewBox=vb)
    w.showGrid(x=True, y=True, alpha=0.25)
    w.setLabel("bottom", xlabel)
    w.setLabel("left", ylabel)
    w.getPlotItem().hideButtons()
    if legend:
        w.addLegend(offset=(-10, 10), labelTextSize="9pt")
    from .theme import style_plot
    style_plot(w)
    w.overlay = PlotOverlay(w, vb)
    w.tvb = vb
    return w
