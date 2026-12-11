"""One export route for every table and plot in the app.

Right-click any table, tree or graph for: Copy (tab-separated, pastes into Excel), Save CSV, Save XLSX,
and for graphs also Save image (PNG / SVG / PDF) and Copy image. Files get a short metadata header
(file, date, software, processing) from the provider set with :func:`set_meta_provider`.
"""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import exporters

_meta_provider = None          # callable(widget) -> list[str]
_name_provider = None          # callable(widget) -> default file stem
_last_dir = {"dir": ""}


def set_meta_provider(fn, name_fn=None):
    global _meta_provider, _name_provider
    _meta_provider = fn
    _name_provider = name_fn


def meta_for(widget=None) -> list:
    if _meta_provider is None:
        return exporters.meta_header()
    try:
        return list(_meta_provider(widget))
    except Exception:  # noqa: BLE001
        return exporters.meta_header()


def _default_stem(widget, kind):
    stem = ""
    if _name_provider is not None:
        try:
            stem = _name_provider(widget) or ""
        except Exception:  # noqa: BLE001
            stem = ""
    nm = (widget.objectName() if widget is not None else "") or kind
    return f"{stem}_{nm}" if stem else nm


def _ask_file(parent, title, stem, filters):
    d = _last_dir["dir"] or os.path.expanduser("~")
    fn, flt = QtWidgets.QFileDialog.getSaveFileName(parent, title, os.path.join(d, stem), filters)
    if fn:
        _last_dir["dir"] = os.path.dirname(fn)
    return fn, flt


def _status(widget, msg):
    w = widget.window() if widget is not None else None
    if isinstance(w, QtWidgets.QMainWindow):
        w.statusBar().showMessage(msg, 6000)


# ------------------------------------------------------------------ tables -> data
def _header_text(model, sec, orient=QtCore.Qt.Horizontal):
    v = model.headerData(sec, orient, QtCore.Qt.DisplayRole)
    return "" if v is None else str(v)


def _num(txt):
    """Table text -> number where it is one (so Excel gets numbers)."""
    if not isinstance(txt, str):
        return txt
    t = txt.strip()
    if not t:
        return None
    try:
        return float(t) if any(ch in t for ch in ".eE") or not t.lstrip("+-").isdigit() else int(t)
    except ValueError:
        return txt


def view_table(view, selection_only=False):
    """(title, header, rows) of a QTableView/QTableWidget/QTreeView/QTreeWidget as shown."""
    if isinstance(view, QtWidgets.QTreeWidget):
        hdr = [view.headerItem().text(c) for c in range(view.columnCount())]
        rows = []

        def walk(it, depth):
            for i in range(it.childCount()):
                ch = it.child(i)
                if ch.isHidden():
                    continue
                vals = [ch.text(c) for c in range(view.columnCount())]
                if depth == 0 and ch.childCount():
                    rows.append([f"[{vals[0]}]"] + vals[1:])
                else:
                    rows.append([("  " * depth) + vals[0]] + [_num(v) for v in vals[1:]])
                walk(ch, depth + 1)
        walk(view.invisibleRootItem(), 0)
        return (None, hdr, rows)
    model = view.model()
    if model is None:
        return (None, [], [])
    cols = [c for c in range(model.columnCount()) if not view.isColumnHidden(c)]
    rws = [r for r in range(model.rowCount()) if not (hasattr(view, "isRowHidden") and view.isRowHidden(r))]
    if selection_only and view.selectionModel() is not None:
        sel = view.selectionModel().selectedIndexes()
        if sel:
            rs = sorted({i.row() for i in sel})
            cs = sorted({i.column() for i in sel})
            rws = [r for r in rws if r in rs]
            if len(cs) < len(cols):
                cols = [c for c in cols if c in cs]
    hdr = [_header_text(model, c) for c in cols]
    rows = []
    for r in rws:
        row = []
        for c in cols:
            idx = model.index(r, c)
            v = model.data(idx, QtCore.Qt.DisplayRole)
            if (v is None or v == "") and model.flags(idx) & QtCore.Qt.ItemIsUserCheckable:
                st = model.data(idx, QtCore.Qt.CheckStateRole)
                v = "yes" if st in (QtCore.Qt.Checked, 2) else "no"
            if v is None and isinstance(view, QtWidgets.QTableWidget):
                w = view.cellWidget(r, c)
                if isinstance(w, QtWidgets.QComboBox):
                    v = w.currentText()
            row.append(_num(v) if isinstance(v, str) else v)
        rows.append(row)
    return (None, hdr, rows)


# ------------------------------------------------------------------ plots -> data
def _axis_label(pi, name):
    ax = pi.getAxis(name)
    t = (ax.labelText or "").strip()
    u = (ax.labelUnits or "").strip()
    return f"{t} ({u})" if u else (t or ("x" if name == "bottom" else "y"))


def plot_tables(plot) -> list:
    """Tables for a graph: its own clean_tables() if it has one, else one x/y column pair per named
    curve (unnamed helper lines and cursors are left out; single points of one series are joined)."""
    pi = plot.getPlotItem() if hasattr(plot, "getPlotItem") else plot
    maker = getattr(pi, "clean_tables", None)
    if callable(maker):
        try:
            t = maker()
            if t:
                return t
        except Exception:  # noqa: BLE001
            pass
    xl, yl = _axis_label(pi, "bottom"), _axis_label(pi, "left")
    series, last = [], None
    for it in pi.items:
        if not (hasattr(it, "implements") and it.implements("plotData")):
            continue
        if hasattr(it, "isVisible") and not it.isVisible():
            continue
        x, y = it.getOriginalDataset() if hasattr(it, "getOriginalDataset") else it.getData()
        if x is None or y is None or len(x) == 0:
            continue
        x, y = np.asarray(x, float), np.asarray(y, float)
        name = it.name() if hasattr(it, "name") else None
        if name is None and x.size == 1 and last is not None:
            last[1].extend(x)
            last[2].extend(y)
            continue
        if name is None:
            name = f"Series {len(series) + 1}"
        entry = [name, list(x), list(y)]
        series.append(entry)
        last = entry if x.size == 1 else None
    if not series:
        return []
    # all curves on one shared x -> one x column
    same_x = len(series) > 1 and all(len(s[1]) == len(series[0][1]) and np.allclose(s[1], series[0][1], equal_nan=True)
                                     for s in series[1:])
    if same_x or len(series) == 1:
        header = [xl] + [f"{s[0]}: {yl}" for s in series]
        cols = [series[0][1]] + [s[2] for s in series]
    else:
        header, cols = [], []
        for name, x, y in series:
            header += [f"{name}: {xl}", f"{name}: {yl}"]
            cols += [x, y]
    return [(None, header, exporters.cols_to_rows(cols))]


# ------------------------------------------------------------------ actions
def copy_tables(tables, widget=None, meta=False):
    txt = exporters.tables_to_tsv(tables, meta_for(widget) if meta else None)
    QtWidgets.QApplication.clipboard().setText(txt)
    _status(widget, "Copied to the clipboard (paste into Excel)")


def save_tables(tables, widget=None, kind="csv", fn=None, sheet="Data"):
    if not tables:
        QtWidgets.QMessageBox.information(widget, "Export", "There is nothing to export here yet.")
        return None
    if fn is None:
        flt = "CSV (*.csv);;Tab-separated text (*.txt)" if kind == "csv" else "Excel workbook (*.xlsx)"
        fn, _ = _ask_file(widget, "Save table", _default_stem(widget, sheet.lower()) + (".csv" if kind == "csv" else ".xlsx"),
                          flt)
        if not fn:
            return None
    meta = meta_for(widget)
    try:
        if fn.lower().endswith(".xlsx"):
            exporters.write_workbook(fn, {sheet: {"meta": meta, "tables": tables}})
        else:
            exporters.write_tables_csv(fn, tables, meta)
    except OSError as e:
        QtWidgets.QMessageBox.critical(widget, "Export", f"Could not write {fn}:\n{e}")
        return None
    _status(widget, f"Saved {fn}")
    return fn


def grab_image(widget, scale=2):
    """High-resolution raster of a widget (plots get a 2x render)."""
    if isinstance(widget, pg.PlotWidget):
        import pyqtgraph.exporters as ex
        e = ex.ImageExporter(widget.getPlotItem())
        e.parameters()["width"] = max(800, int(widget.width() * scale))
        img = e.export(toBytes=True)
        if img is not None and not img.isNull():
            return img
    return widget.grab().toImage()


def copy_image(widget):
    QtWidgets.QApplication.clipboard().setImage(grab_image(widget))
    _status(widget, "Image copied to the clipboard")


def _render(widget, painter):
    if isinstance(widget, QtWidgets.QGraphicsView):
        widget.render(painter)                 # vector render of the scene
    else:
        widget.render(painter, QtCore.QPoint())


def save_image(widget, fn=None, parent=None):
    """PNG, JPG, SVG or PDF of a graph (or any widget)."""
    if fn is None:
        fn, _ = _ask_file(parent or widget, "Save image", _default_stem(widget, "graph") + ".png",
                          "PNG image (*.png);;SVG vector (*.svg);;PDF document (*.pdf);;JPEG image (*.jpg)")
        if not fn:
            return None
    low = fn.lower()
    if low.endswith(".svg"):
        if isinstance(widget, pg.PlotWidget):
            import pyqtgraph.exporters as ex
            ex.SVGExporter(widget.getPlotItem()).export(fn)
        else:
            from PySide6 import QtSvg
            gen = QtSvg.QSvgGenerator()
            gen.setFileName(fn)
            gen.setSize(widget.size())
            gen.setViewBox(QtCore.QRect(QtCore.QPoint(0, 0), widget.size()))
            p = QtGui.QPainter(gen)
            _render(widget, p)
            p.end()
    elif low.endswith(".pdf"):
        pdf = QtGui.QPdfWriter(fn)
        pdf.setResolution(300)
        sz = widget.size()
        pdf.setPageSize(QtGui.QPageSize(QtCore.QSizeF(sz.width() * 0.75 + 36, sz.height() * 0.75 + 36),
                                        QtGui.QPageSize.Point))
        pdf.setPageMargins(QtCore.QMarginsF(18, 18, 18, 18), QtGui.QPageLayout.Point)
        p = QtGui.QPainter(pdf)
        r = p.viewport()
        f = min(r.width() / max(1, sz.width()), r.height() / max(1, sz.height()))
        p.scale(f, f)
        _render(widget, p)
        p.end()
    else:
        grab_image(widget).save(fn)
    _status(widget, f"Saved {fn}")
    return fn


# ------------------------------------------------------------------ context menus
def table_menu(view, menu=None):
    menu = menu or QtWidgets.QMenu(view)
    a = menu.addAction("Copy selection")
    a.triggered.connect(lambda: copy_tables([view_table(view, selection_only=True)], view))
    menu.addAction("Copy table", lambda: copy_tables([view_table(view)], view))
    menu.addAction("Copy table with header info", lambda: copy_tables([view_table(view)], view, meta=True))
    menu.addSeparator()
    menu.addAction("Save as CSV…", lambda: save_tables([view_table(view)], view, "csv"))
    menu.addAction("Save as Excel (XLSX)…", lambda: save_tables([view_table(view)], view, "xlsx"))
    return menu


def _plot_target(plot):
    return getattr(plot, "export_widget", None) or plot


def plot_menu(plot, menu):
    sub = menu.addMenu("Copy / save data && image")
    sub.addAction("Copy data", lambda: copy_tables(plot_tables(plot), plot))
    sub.addAction("Save data as CSV…", lambda: save_tables(plot_tables(plot), plot, "csv", sheet="Graph data"))
    sub.addAction("Save data as Excel (XLSX)…", lambda: save_tables(plot_tables(plot), plot, "xlsx", sheet="Graph data"))
    sub.addSeparator()
    sub.addAction("Copy image", lambda: copy_image(_plot_target(plot)))
    sub.addAction("Save image (PNG / SVG / PDF)…", lambda: save_image(_plot_target(plot)))
    return sub


def _install_table(view):
    if getattr(view, "_export_menu", False):
        return
    view._export_menu = True
    if view.contextMenuPolicy() == QtCore.Qt.CustomContextMenu:
        return                                 # the page has its own menu
    view.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)

    def show(pos):
        m = table_menu(view)
        m.exec(view.viewport().mapToGlobal(pos))
    view.customContextMenuRequested.connect(show)
    sc = QtGui.QShortcut(QtGui.QKeySequence.Copy, view, context=QtCore.Qt.WidgetShortcut)
    sc.activated.connect(lambda: copy_tables([view_table(view, selection_only=True)], view))


def _install_plot(plot):
    if getattr(plot, "_export_menu", False):
        return
    plot._export_menu = True
    vb = plot.getPlotItem().getViewBox()
    menu = getattr(vb, "menu", None)
    if menu is None:
        return
    menu.addSeparator()
    plot_menu(plot, menu)


def _inside_combo(w):
    p = w.parent()
    while p is not None:
        if isinstance(p, QtWidgets.QComboBox) or isinstance(p, QtWidgets.QCompleter):
            return True
        p = p.parent()
    return False


def install_context_menus(root):
    """Give every table/tree and graph below ``root`` the export menu (idempotent)."""
    for v in root.findChildren(QtWidgets.QAbstractItemView):
        if isinstance(v, (QtWidgets.QTableView, QtWidgets.QTreeView)) and not _inside_combo(v):
            _install_table(v)
    for p in root.findChildren(pg.PlotWidget):
        if type(p).__name__ == "EventLane":
            continue
        _install_plot(p)


def export_buttons(get_tables, widget, plot=None, sheet="Data"):
    """A small 'Export ▾' tool button with the same routes, for pages that want a visible button."""
    b = QtWidgets.QToolButton()
    b.setText("Export ▾")
    b.setPopupMode(QtWidgets.QToolButton.InstantPopup)
    m = QtWidgets.QMenu(b)
    m.addAction("Copy (paste into Excel)", lambda: copy_tables(get_tables(), widget))
    m.addAction("Save CSV…", lambda: save_tables(get_tables(), widget, "csv", sheet=sheet))
    m.addAction("Save XLSX…", lambda: save_tables(get_tables(), widget, "xlsx", sheet=sheet))
    if plot is not None:
        m.addSeparator()
        m.addAction("Copy image", lambda: copy_image(plot))
        m.addAction("Save image (PNG / SVG / PDF)…", lambda: save_image(plot))
    b.setMenu(m)
    return b
