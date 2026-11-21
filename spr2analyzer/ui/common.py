"""Shared UI helpers."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

pg.setConfigOptions(antialias=True, background="w", foreground="k")

CH_COLORS = ["#1f5fd1", "#d62728", "#2ca02c", "#17a2b8", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2"]


def ch_color(c: int) -> str:
    from .theme import T
    pal = T("ch")
    return pal[c % len(pal)]


def lighter(color: str, f=160) -> QtGui.QColor:
    """Fade a colour towards the plot background (works for light and dark themes)."""
    from .theme import T
    a = QtGui.QColor(color)
    b = QtGui.QColor(T("plot_bg"))
    k = min(0.85, max(0.0, (f - 100) / 120.0))
    return QtGui.QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                        int(a.blue() + (b.blue() - a.blue()) * k))


def make_plot(xlabel="", ylabel="", legend=True) -> pg.PlotWidget:
    w = pg.PlotWidget()
    w.showGrid(x=True, y=True, alpha=0.25)
    w.setLabel("bottom", xlabel)
    w.setLabel("left", ylabel)
    from .theme import pt, style_plot
    if legend:
        w.addLegend(offset=(-10, 10), labelTextSize=pt(9))
    w.getPlotItem().setMenuEnabled(True)
    style_plot(w)
    return w


class Crosshair(QtCore.QObject):
    """Shows mouse coordinates in a label."""

    def __init__(self, plot: pg.PlotWidget, label: QtWidgets.QLabel, fmt="x = {:.4f}   y = {:.5f}"):
        super().__init__(plot)
        self.plot, self.label, self.fmt = plot, label, fmt
        self.proxy = pg.SignalProxy(plot.scene().sigMouseMoved, rateLimit=30, slot=self._moved)

    def _moved(self, evt):
        pos = evt[0]
        vb = self.plot.getPlotItem().vb
        if self.plot.sceneBoundingRect().contains(pos):
            p = vb.mapSceneToView(pos)
            self.label.setText(self.fmt.format(p.x(), p.y()))


class EventMarkers:
    """Vertical event lines with short labels on a plot."""

    def __init__(self, plot: pg.PlotWidget):
        self.plot = plot
        self.items = []
        self.highlight = None

    def set(self, xs, labels, show=True, show_labels=True):
        for it in self.items:
            self.plot.removeItem(it)
        self.items = []
        if not show:
            return
        for x, lab in zip(xs, labels):
            inj = "INJECTION" in lab.upper()
            pen = pg.mkPen("#e08a00" if inj else "#999999", width=1, style=QtCore.Qt.DashLine)
            line = pg.InfiniteLine(pos=x, angle=90, pen=pen, movable=False,
                                   label=(lab[:28] if show_labels else None),
                                   labelOpts={"position": 0.95, "rotateAxis": (1, 0), "anchors": [(0, 0), (0, 0)],
                                              "color": "#666", "fill": None})
            line.setToolTip(lab)
            line.setZValue(-10)
            self.plot.addItem(line, ignoreBounds=True)
            self.items.append(line)

    def set_highlight(self, x):
        if self.highlight is None:
            self.highlight = pg.InfiniteLine(angle=90, pen=pg.mkPen("#ff0000", width=2))
            self.plot.addItem(self.highlight, ignoreBounds=True)
        if x is None:
            self.highlight.hide()
        else:
            self.highlight.setPos(x)
            self.highlight.show()


class ChannelChecks(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QtWidgets.QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.boxes = []

    def set_channels(self, labels):
        for b in self.boxes:
            b.setParent(None)
        self.boxes = []
        for i, lab in enumerate(labels):
            b = QtWidgets.QCheckBox(lab)
            b.setChecked(True)
            b.setStyleSheet(f"QCheckBox {{ color: {ch_color(i)}; font-weight: bold; }}")
            b.toggled.connect(self.changed)
            b._ch = i
            self.lay.addWidget(b)
            self.boxes.append(b)
        self.lay.addStretch(1)

    def selected(self):
        return [i for i, b in enumerate(self.boxes) if b.isChecked()]

    def recolor(self):
        for i, b in enumerate(self.boxes):
            b.setStyleSheet(f"QCheckBox {{ color: {ch_color(i)}; font-weight: bold; }}")


def save_plot_image(plot: pg.PlotWidget, parent, default_name="plot"):
    fn, flt = QtWidgets.QFileDialog.getSaveFileName(
        parent, "Export image", default_name + ".png", "PNG image (*.png);;JPEG image (*.jpg);;SVG vector (*.svg)")
    if not fn:
        return
    import pyqtgraph.exporters as ex
    item = plot.getPlotItem() if hasattr(plot, "getPlotItem") else plot
    if fn.lower().endswith(".svg"):
        e = ex.SVGExporter(item)
    else:
        e = ex.ImageExporter(item)
        e.parameters()["width"] = max(1600, int(item.width() * 2))
    e.export(fn)


def save_widget_image(widget: QtWidgets.QWidget, parent, default_name="plot"):
    fn, _ = QtWidgets.QFileDialog.getSaveFileName(parent, "Export image", default_name + ".png",
                                                  "PNG image (*.png);;JPEG image (*.jpg)")
    if fn:
        widget.grab().save(fn)


def info(parent, text, title="SPR2 Analyzer"):
    QtWidgets.QMessageBox.information(parent, title, text)


def error(parent, text, title="SPR2 Analyzer"):
    QtWidgets.QMessageBox.critical(parent, title, text)


def fmt_time(t_s: float) -> str:
    m, s = divmod(t_s, 60)
    h, m = divmod(m, 60)
    return f"{int(h):d}:{int(m):02d}:{s:05.2f}"


class FloatEdit(QtWidgets.QDoubleSpinBox):
    def __init__(self, value=0.0, lo=-1e9, hi=1e9, decimals=4, step=0.1, suffix=""):
        super().__init__()
        self.setRange(lo, hi)
        self.setDecimals(decimals)
        self.setSingleStep(step)
        self.setValue(value)
        self.setKeyboardTracking(False)
        if suffix:
            self.setSuffix(suffix)


def table_to_clipboard(table: QtWidgets.QTableWidget):
    rows = []
    hdr = [table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else ""
           for c in range(table.columnCount())]
    rows.append("\t".join(hdr))
    for r in range(table.rowCount()):
        vals = []
        for c in range(table.columnCount()):
            it = table.item(r, c)
            vals.append(it.text() if it else "")
        rows.append("\t".join(vals))
    QtWidgets.QApplication.clipboard().setText("\n".join(rows))


def arrays_to_clipboard(header, cols):
    n = max(len(c) for c in cols) if cols else 0
    lines = ["\t".join(header)]
    for i in range(n):
        lines.append("\t".join((f"{c[i]:.8g}" if i < len(c) and np.isfinite(c[i]) else "") for c in cols))
    QtWidgets.QApplication.clipboard().setText("\n".join(lines))
