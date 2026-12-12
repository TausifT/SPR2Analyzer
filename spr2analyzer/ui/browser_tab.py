"""Browser page (Data Viewer 'Browser' screen): find a measurement by its parameters, comments and
events, preview it, and open it."""
from __future__ import annotations

import os
import traceback

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, search_index, spr2io
from ..angle import AngleModel
from ..paths import default_data_folder, logo_path
from .common import ch_color, make_plot, fmt_time, plot_hint
from .theme import Section, primary, section_panel, MOD_KEY, T

RESULT_COLS = ["File", "Start", "User", "Liquid / buffer", "Type", "Duration", "Ch", "Events", "Inj.", "Size (MB)"]


class IndexWorker(QtCore.QThread):
    progress = QtCore.Signal(int, int, str)
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, folder, idx, rebuild=False, recursive=True):
        super().__init__()
        self.folder, self.idx, self.rebuild, self.recursive = folder, idx, rebuild, recursive
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            idx = search_index.update_index(self.folder, self.idx, self.rebuild,
                                            lambda k, n, f: self.progress.emit(k, n, f),
                                            lambda: self._cancel, self.recursive)
            try:
                search_index.save_index(idx)
            except OSError:
                pass
            self.done.emit(idx)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{e}\n{traceback.format_exc()}")


class LogoLabel(QtWidgets.QLabel):
    """App logo; double-click shows the version (as in the BioNavis viewer)."""
    doubleClicked = QtCore.Signal()

    def mouseDoubleClickEvent(self, e):
        self.doubleClicked.emit()
        super().mouseDoubleClickEvent(e)


class BrowserTab(QtWidgets.QWidget):
    openRequested = QtCore.Signal(str)
    browseRequested = QtCore.Signal()
    aboutRequested = QtCore.Signal()

    def __init__(self, qsettings, parent=None):
        super().__init__(parent)
        self.qs = qsettings
        self.idx = search_index.load_index()
        self.entries = []
        self.shown = []
        self.worker = None

        # --- logo / title
        self.logo = LogoLabel()
        self.logo.setObjectName("BrowserLogo")
        lp = logo_path()
        pm = QtGui.QPixmap(lp) if lp else QtGui.QPixmap()
        if not pm.isNull():
            self.logo.setPixmap(pm.scaledToHeight(44, QtCore.Qt.SmoothTransformation))
        else:
            self.logo.setText("<b style='font-size:18pt'>SPR2 Analyzer</b>")
        self.logo.setToolTip("Double-click to show the version")
        self.logo.doubleClicked.connect(self._show_version)
        intro = QtWidgets.QLabel("Find a measurement by its parameters, comments or events, check it in the "
                                 "preview, then double-click it or press Open.")
        intro.setObjectName("Hint")
        intro.setWordWrap(True)

        # --- folder
        self.ed_folder = QtWidgets.QLineEdit()
        self.ed_folder.setPlaceholderText("Measurement folder")
        self.btn_folder = QtWidgets.QPushButton("Folder…")
        self.cb_sub = QtWidgets.QCheckBox("Include subfolders")
        self.cb_sub.setChecked(self.qs.value("browser/recursive", "true") in ("true", True))
        self.btn_refresh = QtWidgets.QPushButton("Refresh")
        self.btn_refresh.setToolTip("Index new or changed files in the folder")
        self.prog = QtWidgets.QProgressBar()
        self.prog.setVisible(False)
        self.prog.setMaximumHeight(14)
        self.btn_cancel = QtWidgets.QPushButton("Cancel")
        self.btn_cancel.setVisible(False)

        # --- search fields
        self.fields = {}
        s_search = Section("Search parameters", "br_search")
        form = s_search.form()
        for key, label in search_index.FIELDS:
            ed = QtWidgets.QLineEdit()
            ed.setClearButtonEnabled(True)
            ed.returnPressed.connect(self.search)
            self.fields[key] = ed
            form.addRow(label, ed)
        self.cmb_mode = QtWidgets.QComboBox()
        self.cmb_mode.addItems(["Match all", "Match any"])
        self.btn_search = primary(QtWidgets.QPushButton("Search"))
        self.btn_clear = QtWidgets.QPushButton("Clear")
        hl = QtWidgets.QHBoxLayout()
        hl.addWidget(self.cmb_mode, 1)
        hl.addWidget(self.btn_clear)
        hl.addWidget(self.btn_search)
        s_search.addLayout(hl)
        hint = QtWidgets.QLabel("Empty fields are ignored; with every field empty all measurements are listed.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        s_search.addWidget(hint)

        s_folder = Section("Data folder", "br_folder")
        fl = QtWidgets.QHBoxLayout()
        fl.addWidget(self.ed_folder, 1)
        fl.addWidget(self.btn_folder)
        s_folder.addLayout(fl)
        f2 = QtWidgets.QHBoxLayout()
        f2.addWidget(self.cb_sub)
        f2.addStretch(1)
        f2.addWidget(self.btn_refresh)
        s_folder.addLayout(f2)
        pl = QtWidgets.QHBoxLayout()
        pl.addWidget(self.prog, 1)
        pl.addWidget(self.btn_cancel)
        s_folder.addLayout(pl)
        left = section_panel(s_folder, s_search, stretch=True)
        left.setMinimumWidth(320)

        # --- results
        self.tbl = QtWidgets.QTableWidget(0, len(RESULT_COLS))
        self.tbl.setObjectName("search_results")
        self.tbl.setHorizontalHeaderLabels(RESULT_COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setSortingEnabled(True)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.setMouseTracking(True)
        self.lbl_count = QtWidgets.QLabel("")
        self.btn_browse = QtWidgets.QPushButton("Browse files…")
        self.btn_browse.setToolTip(f"Open any .spr2 file from another location ({MOD_KEY}+O)")
        self.btn_open = primary(QtWidgets.QPushButton("Open"))
        self.btn_open.setEnabled(False)
        rb = QtWidgets.QHBoxLayout()
        rb.addWidget(self.lbl_count, 1)
        rb.addWidget(self.btn_browse)
        rb.addWidget(self.btn_open)
        res = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(res)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.tbl, 1)
        rl.addLayout(rb)

        # --- preview
        self.p_init = make_plot("Angle (deg)", "Reflectance")
        self.p_init.setObjectName("preview_init_scan")
        self.p_init.setTitle("Init scan")
        plot_hint(self.p_init, "Select a measurement to preview it")
        self.p_sg = make_plot("Time (min)", "Intensity")
        self.p_sg.setObjectName("preview_sensorgram")
        self.p_sg.setTitle("Sensorgram (fixed angle)")
        self.p_sg.setVisible(False)
        self.ev_tbl = QtWidgets.QTableWidget(0, 5)
        self.ev_tbl.setObjectName("preview_events")
        self.ev_tbl.setHorizontalHeaderLabels(["Time (min)", "Comment", "Sample", "Conc", "Flow (µL/min)"])
        self.ev_tbl.verticalHeader().setVisible(False)
        self.ev_tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.ev_tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.ev_tbl.horizontalHeader().setStretchLastSection(True)
        self.lbl_prev = QtWidgets.QLabel("")
        self.lbl_prev.setWordWrap(True)
        self.lbl_prev.setObjectName("Hint")
        pv = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        pv.addWidget(self.p_init)
        pv.addWidget(self.p_sg)
        evw = QtWidgets.QWidget()
        el = QtWidgets.QVBoxLayout(evw)
        el.setContentsMargins(0, 0, 0, 0)
        el.addWidget(QtWidgets.QLabel("<b>Events</b>"))
        el.addWidget(self.ev_tbl, 1)
        pv.addWidget(evw)
        prev = QtWidgets.QWidget()
        pl2 = QtWidgets.QVBoxLayout(prev)
        pl2.setContentsMargins(0, 0, 0, 0)
        pl2.addWidget(self.lbl_prev)
        pl2.addWidget(pv, 1)

        mid = QtWidgets.QSplitter()
        mid.addWidget(res)
        mid.addWidget(prev)
        mid.setStretchFactor(0, 3)
        mid.setStretchFactor(1, 2)
        mid.setSizes([700, 480])
        outer = QtWidgets.QSplitter()
        outer.addWidget(left)
        outer.addWidget(mid)
        outer.setStretchFactor(1, 1)
        outer.setSizes([340, 1100])

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.logo)
        top.addSpacing(12)
        top.addWidget(intro, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(outer, 1)

        # --- signals
        self.btn_folder.clicked.connect(self.choose_folder)
        self.ed_folder.editingFinished.connect(lambda: self.set_folder(self.ed_folder.text()))
        self.btn_refresh.clicked.connect(lambda: self.refresh(False))
        self.btn_cancel.clicked.connect(self.cancel)
        self.cb_sub.toggled.connect(lambda on: (self.qs.setValue("browser/recursive", on), self.refresh(False)))
        self.btn_search.clicked.connect(self.search)
        self.btn_clear.clicked.connect(self.clear_search)
        self.cmb_mode.currentIndexChanged.connect(self.search)
        self.tbl.itemSelectionChanged.connect(self._row_changed)
        self.tbl.cellDoubleClicked.connect(lambda r, c: self.open_selected())
        self.btn_open.clicked.connect(self.open_selected)
        self.btn_browse.clicked.connect(self.browseRequested)

    # ------------------------------------------------------------------ folder / index
    def initial_folder(self):
        return default_data_folder() or self.qs.value("browser/folder", "") or self.qs.value("lastdir", "") or ""

    def start(self):
        """Called once the window is shown: list the folder from the cached index, then refresh."""
        f = self.initial_folder()
        if f:
            self.set_folder(f)

    def folder(self):
        return self.ed_folder.text().strip()

    def choose_folder(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Measurement folder", self.folder() or os.path.expanduser("~"))
        if d:
            self.set_folder(d)

    def set_folder(self, d, refresh=True):
        d = os.path.abspath(d) if d else ""
        if self.ed_folder.text() != d:
            self.ed_folder.setText(d)
        if not d or not os.path.isdir(d):
            self.entries = []
            self.search()
            return
        self.qs.setValue("browser/folder", d)
        self.entries = search_index.entries_in(self.idx, d)
        self.search()
        if refresh:
            self.refresh(False)

    def refresh(self, rebuild=False, wait=False):
        d = self.folder()
        if not d or not os.path.isdir(d):
            return
        if self.worker is not None and self.worker.isRunning():
            if not wait:
                return
            self.worker.wait()
        if rebuild:
            self.idx = {"version": search_index.INDEX_VERSION, "folders": {}, "entries": {}}
        self.worker = IndexWorker(d, self.idx, rebuild, self.cb_sub.isChecked())
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._indexed)
        self.worker.failed.connect(lambda m: (self._progress(1, 1, ""), self.lbl_count.setText("Indexing failed: " + m[:200])))
        self.prog.setVisible(True)
        self.btn_cancel.setVisible(True)
        self.worker.start()
        if wait:
            self.worker.wait()
            QtWidgets.QApplication.processEvents()

    def rebuild_index(self, wait=False):
        self.refresh(True, wait)

    def cancel(self):
        if self.worker is not None:
            self.worker.cancel()

    def _progress(self, k, n, name):
        self.prog.setMaximum(max(n, 1))
        self.prog.setValue(k)
        self.prog.setFormat(f"Indexing {k}/{n} {name}")
        done = k >= n
        self.prog.setVisible(not done)
        self.btn_cancel.setVisible(not done)

    def _indexed(self, idx):
        self.idx = idx
        self.prog.setVisible(False)
        self.btn_cancel.setVisible(False)
        if self.folder():
            self.entries = search_index.entries_in(idx, self.folder())
        self.search()

    def known_files(self):
        return [e["path"] for e in self.entries if os.path.isfile(e["path"])]

    # ------------------------------------------------------------------ search
    def criteria(self):
        return {k: ed.text() for k, ed in self.fields.items()}

    def clear_search(self):
        for ed in self.fields.values():
            ed.clear()
        self.search()

    def search(self, *a):
        mode = "all" if self.cmb_mode.currentIndex() == 0 else "any"
        self.shown = search_index.search(self.entries, self.criteria(), mode)
        t = self.tbl
        t.setSortingEnabled(False)
        t.setRowCount(len(self.shown))
        for r, e in enumerate(self.shown):
            dur = e.get("duration_s") or 0
            vals = [e.get("name", ""), (e.get("start_time") or "").replace("T", " ")[:19], e.get("user", ""),
                    e.get("liquid", ""), e.get("measurement_type", ""), fmt_time(dur) if dur else "",
                    e.get("channels", ""), e.get("n_events", 0), e.get("n_injections", 0),
                    round(e.get("size", 0) / 1e6, 1)]
            tip = search_index.tooltip(e)
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem()
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    it.setData(QtCore.Qt.DisplayRole, v)
                else:
                    it.setText(str(v))
                it.setToolTip(tip)
                if c == 0:
                    it.setData(QtCore.Qt.UserRole, e.get("path"))
                if e.get("error"):
                    it.setForeground(QtGui.QBrush(QtGui.QColor(T("err"))))
                t.setItem(r, c, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        n_all = len(self.entries)
        self.lbl_count.setText(f"{len(self.shown)} of {n_all} measurement(s)" +
                               (f" in {self.folder()}" if self.folder() else " — choose a data folder"))
        self.btn_open.setEnabled(False)
        if self.shown:
            t.selectRow(0)

    # ------------------------------------------------------------------ preview / open
    def selected_path(self):
        r = self.tbl.currentRow()
        if r < 0:
            return None
        it = self.tbl.item(r, 0)
        return it.data(QtCore.Qt.UserRole) if it else None

    def _row_changed(self):
        p = self.selected_path()
        self.btn_open.setEnabled(bool(p))
        if p:
            self.preview(p)

    def preview(self, path):
        self.p_init.clear()
        self.p_init.addLegend(offset=(-10, 10))
        self.p_sg.clear()
        self.ev_tbl.setRowCount(0)
        if not os.path.isfile(path):
            self.lbl_prev.setText("This file no longer exists. Use Settings ▸ Rebuild search index to clean the list.")
            return
        try:
            m = spr2io.read_summary(path)
        except Exception as e:  # noqa: BLE001
            self.lbl_prev.setText(f"Could not read {os.path.basename(path)}: {e}")
            return
        self.lbl_prev.setText(f"<b>{os.path.basename(path)}</b> · {m.header.get('measurement_type', '')} · "
                              f"{m.n_channels} channels · {len(m.events)} events")
        if m.init_raw is not None and m.init_pos is not None:
            am = AngleModel.from_measurement(m)
            cal = m.calibration_on(m.init_pos)
            labels = m.channel_labels()
            for c in range(m.init_raw.shape[0]):
                y = m.init_raw[c] * 10000.0 / cal[c] if m.calib_counts is not None else m.init_raw[c]
                self.p_init.plot(am.angle(m.init_pos, c), y, pen=pg.mkPen(ch_color(c), width=1.3),
                                 name=labels[c] if c < len(labels) else f"Ch{c + 1}")
        fa = m.fixed_angle if isinstance(m.fixed_angle, dict) else None
        is_fa = bool(fa) or "FIXED" in m.header.get("measurement_type", "").upper()
        self.p_sg.setVisible(is_fa)
        if is_fa:
            try:
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
                full = spr2io.open_measurement(path)
                r = spr2io.fixed_angle_series(full)
                if r is not None:
                    t, Y = r
                    for c in range(Y.shape[0]):
                        self.p_sg.plot(t / 60, Y[c], pen=pg.mkPen(ch_color(c), width=1.2))
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        self.ev_tbl.setRowCount(len(m.events))
        for r, e in enumerate(m.events):
            vals = [f"{e.time_s / 60:.2f}", e.comment, e.sample, f"{e.concentration:g} {e.conc_unit}".strip(),
                    "" if e.flow_ul_min is None else f"{e.flow_ul_min:g}"]
            for c, v in enumerate(vals):
                self.ev_tbl.setItem(r, c, QtWidgets.QTableWidgetItem(v))
        self.ev_tbl.resizeColumnsToContents()

    def open_selected(self):
        p = self.selected_path()
        if not p:
            return
        if not os.path.isfile(p):
            QtWidgets.QMessageBox.critical(self, "SPR2 Analyzer",
                                           f"The file\n{p}\nno longer exists. Rebuild the search index "
                                           "(Settings ▸ Rebuild search index) to remove it from the list.")
            return
        self.openRequested.emit(p)

    def _show_version(self):
        QtWidgets.QMessageBox.information(self, "SPR2 Analyzer", f"SPR2 Analyzer version {__version__}")
