"""Advanced Export Editor: cut injections out of a sensorgram, baseline-correct and export
(Scrubber2 / TraceDrawer text / CSV), or send to kinetic analysis."""
from __future__ import annotations

import json
import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .. import exporters
from ..analysis import baseline_correct
from ..kinetics import conc_to_molar, UNIT_FACTORS
from .theme import Section, primary, danger, section_panel, series_pen
from .common import FloatEdit, make_plot, save_plot_image, info, error, ch_color, plot_hint, ramp_colors
from .event_lane import EventLane
from .timeplot import make_time_plot

CURSOR_NAMES = ["Base s.", "Inj s.", "Inj e.", "Tail"]
CURSOR_TOKENS = [("ref", False), ("accent", False), ("accent", True), ("muted", False)]   # Base, Inj s., Inj e., Tail


def cursor_pen(k):
    from .theme import T
    tok, dash = CURSOR_TOKENS[k]
    return pg.mkPen(T(tok), width=2, style=QtCore.Qt.DashLine if dash else QtCore.Qt.SolidLine)


class ExportTab(QtWidgets.QWidget):
    sendToKinetics = QtCore.Signal(list)

    def __init__(self, sensorgram_tab, hub, parent=None):
        super().__init__(parent)
        self.sg = sensorgram_tab
        self.hub = hub
        self.s = None
        self.collected = []          # dicts: name, ch, t (s rel inj), y, conc, unit, inj_len, base_len, t_abs
        self._lock_prev = None

        self.cmb_src = QtWidgets.QComboBox()
        self.lbl_src = QtWidgets.QLabel("")
        self.lbl_src.setWordWrap(True)
        self.btn_reload = QtWidgets.QPushButton("Refresh from sensorgram")

        self.plot_top = make_time_plot("Time (s)", "", legend=False)
        self.lane = EventLane(hub, [self.plot_top], lambda t: t)
        self.cursors = []
        from .theme import T
        for k, nm in enumerate(CURSOR_NAMES):
            ln = pg.InfiniteLine(angle=90, movable=True, pen=cursor_pen(k),
                                 label=nm, labelOpts={"position": 0.9, "color": T(CURSOR_TOKENS[k][0])})
            self.plot_top.addItem(ln, ignoreBounds=True)
            ln.sigPositionChanged.connect(self._cursor_moved)
            self.cursors.append(ln)
        self.sp_cur = [FloatEdit(0, -1e7, 1e7, 2, 1, " s") for _ in CURSOR_NAMES]
        for sp in self.sp_cur:
            sp.valueChanged.connect(self._spin_changed)
        self.cb_lock = QtWidgets.QCheckBox("Lock cursors to injection time")
        self.cb_lock.setToolTip("Dragging Inj s. (Base e.) moves all four cursors as a group: set them once, then "
                                "move the group to the next injection of the same length")
        self.btn_zoom = QtWidgets.QPushButton("Auto zoom / reset zoom")
        self._zoomed = False

        self.ed_name = QtWidgets.QLineEdit("")
        self.sp_conc = FloatEdit(0.0, 0, 1e12, 4, 1)
        self.cmb_unit = QtWidgets.QComboBox()
        self.cmb_unit.addItems(list(UNIT_FACTORS))
        self.cmb_unit.setCurrentText("nM")
        self.btn_add = QtWidgets.QPushButton(">>  Add injection")

        self.sp_pre = FloatEdit(60, 0, 1e6, 1, 10, " s")
        self.sp_inj = FloatEdit(300, 1, 1e6, 1, 10, " s")
        self.sp_post = FloatEdit(600, 0, 1e6, 1, 10, " s")
        self.btn_auto = QtWidgets.QPushButton("Add ALL injection events")

        self.tbl_inj = QtWidgets.QTableWidget(0, 4)
        self.tbl_inj.setHorizontalHeaderLabels(["Time (min)", "Sample", "Conc", "Comment"])
        self.tbl_inj.horizontalHeader().setStretchLastSection(True)
        self.tbl_inj.verticalHeader().setVisible(False)
        self.tbl_inj.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl_inj.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl_inj.cellDoubleClicked.connect(self._inj_dclick)
        self.cb_only_inj = QtWidgets.QCheckBox("Only injection events")
        self.cb_only_inj.setChecked(True)
        self.cb_only_inj.toggled.connect(self._fill_events)

        self.plot_bot = make_time_plot("Time from injection start (s)", "")
        self.cmb_corr = QtWidgets.QComboBox()
        self.cmb_corr.addItems(["No correction", "Baseline slope", "Baseline level", "Slope and level"])
        self.cmb_corr.setCurrentIndex(2)
        self.cmb_corr.currentIndexChanged.connect(self.redraw_bottom)

        self.tbl = QtWidgets.QTableWidget(0, 7)
        self.tbl.setHorizontalHeaderLabels(["Use", "Name", "Ch", "Conc", "Unit", "Inj start (min)", "Inj len (s)"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.itemChanged.connect(self._tbl_edited)
        self.btn_edit = QtWidgets.QPushButton("Edit")
        self.btn_edit.setCheckable(True)
        self.btn_edit.setToolTip("Edit name, concentration, unit, injection start or length of the collected "
                                 "injections; press Edit again to finish")
        self.btn_edit.toggled.connect(self._edit_mode)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setObjectName("collected_injections")
        self.tbl_inj.setObjectName("injection_events")
        self.plot_top.setObjectName("sensorgram_cut")
        self.plot_bot.setObjectName("collected_injections_plot")
        self.btn_del = QtWidgets.QPushButton("Delete")
        self.btn_clear = QtWidgets.QPushButton("Clear all")
        self.btn_scr = QtWidgets.QPushButton("Export Scrubber2…")
        self.btn_td = QtWidgets.QPushButton("Export TraceDrawer…")
        self.btn_csv = QtWidgets.QPushButton("Export CSV/XLSX…")
        self.btn_save = QtWidgets.QPushButton("Save step table…")
        self.btn_load = QtWidgets.QPushButton("Import step table…")
        self.btn_kin = QtWidgets.QPushButton("Send to Kinetics ▶")
        self.btn_img = QtWidgets.QPushButton("Image…")

        # layout
        s_src = Section("Source", "ex_src")
        sl = QtWidgets.QHBoxLayout()
        sl.addWidget(QtWidgets.QLabel("Channel"))
        sl.addWidget(self.cmb_src, 1)
        sl.addWidget(self.btn_reload)
        s_src.addLayout(sl)
        s_src.addWidget(self.lbl_src)
        s_cur = Section("Cursors", "ex_cursors")
        cf = s_cur.form()
        for nm, sp in zip(["Base s.", "Base e. / Inj s.", "Inj e.", "Tail"], self.sp_cur):
            cf.addRow(nm, sp)
        s_cur.addWidget(self.cb_lock)
        s_cur.addWidget(self.btn_zoom)
        s_inj = Section("Injection", "ex_inj")
        f2 = s_inj.form()
        f2.addRow("Name", self.ed_name)
        cu = QtWidgets.QHBoxLayout()
        cu.addWidget(self.sp_conc, 1)
        cu.addWidget(self.cmb_unit)
        f2.addRow("Concentration", cu)
        s_inj.addWidget(primary(self.btn_add))
        s_ev = Section("Injection events", "ex_events")
        s_ev.addWidget(self.cb_only_inj)
        self.tbl_inj.setMinimumHeight(170)
        s_ev.addWidget(self.tbl_inj, 1)
        hint = QtWidgets.QLabel("Double-click an injection to move Base e. (Inj s.) there; the other cursors "
                                "follow the lock / auto-cut timing")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        s_ev.addWidget(hint)
        s_auto = Section("Auto-cut timing", "ex_auto")
        f3 = s_auto.form()
        f3.addRow("Baseline before", self.sp_pre)
        f3.addRow("Injection length", self.sp_inj)
        f3.addRow("Dissociation after", self.sp_post)
        s_auto.addWidget(self.btn_auto)
        top_ctrl = section_panel(s_src, s_cur, s_inj, s_ev, s_auto)

        s_col = Section("Collected injections", "ex_collected")
        cr = QtWidgets.QHBoxLayout()
        cr.addWidget(QtWidgets.QLabel("Baseline correction"))
        cr.addWidget(self.cmb_corr, 1)
        s_col.addLayout(cr)
        self.tbl.setMinimumHeight(140)
        s_col.addWidget(self.tbl, 1)
        dl = QtWidgets.QHBoxLayout()
        dl.addWidget(self.btn_edit)
        dl.addWidget(danger(self.btn_del))
        dl.addWidget(danger(self.btn_clear))
        s_col.addLayout(dl)
        s_out = Section("Export", "ex_export")
        g = QtWidgets.QGridLayout()
        g.addWidget(self.btn_scr, 0, 0)
        g.addWidget(primary(self.btn_td), 0, 1)
        g.addWidget(self.btn_csv, 1, 0)
        g.addWidget(self.btn_img, 1, 1)
        g.addWidget(self.btn_save, 2, 0)
        g.addWidget(self.btn_load, 2, 1)
        self.btn_kin.setFlat(True)
        g.addWidget(self.btn_kin, 3, 0, 1, 2)
        s_out.addLayout(g)
        bot_ctrl = section_panel(s_col, s_out)

        top_plot = QtWidgets.QWidget()
        tpl = QtWidgets.QVBoxLayout(top_plot)
        tpl.setContentsMargins(0, 0, 0, 0)
        tpl.setSpacing(0)
        tpl.addWidget(self.lane)
        tpl.addWidget(self.plot_top, 1)
        top = QtWidgets.QSplitter()
        top.addWidget(top_plot)
        top.addWidget(top_ctrl)
        top.setStretchFactor(0, 1)
        top_ctrl.setMinimumWidth(400)
        top.setSizes([850, 420])
        bot = QtWidgets.QSplitter()
        bot.addWidget(self.plot_bot)
        bot.addWidget(bot_ctrl)
        bot.setStretchFactor(0, 1)
        bot_ctrl.setMinimumWidth(400)
        bot.setSizes([850, 420])
        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        vs.addWidget(top)
        vs.addWidget(bot)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(vs)

        self.btn_reload.clicked.connect(self.reload)
        self.cmb_src.currentIndexChanged.connect(self.reload)
        self.btn_zoom.clicked.connect(self._zoom)
        self.btn_add.clicked.connect(self.add_current)
        self.btn_auto.clicked.connect(self.add_all_events)
        self.btn_del.clicked.connect(self.delete_selected)
        self.btn_clear.clicked.connect(self.clear)
        self.btn_scr.clicked.connect(lambda: self.export("scrubber"))
        self.btn_td.clicked.connect(lambda: self.export("tracedrawer"))
        self.btn_csv.clicked.connect(lambda: self.export("csv"))
        self.btn_save.clicked.connect(self.save_table)
        self.btn_load.clicked.connect(self.load_table)
        self.btn_kin.clicked.connect(self._to_kin)
        self.btn_img.clicked.connect(lambda: save_plot_image(self.plot_bot, self, "injections"))

    # ---------------------------------------------------------------- source
    def set_session(self, s):
        self.s = s
        self.cmb_src.blockSignals(True)
        self.cmb_src.clear()
        self.cmb_src.addItems(s.labels)
        self.cmb_src.blockSignals(False)
        self.collected = []
        self._fill_events()
        self.reload()
        if len(s.time_s):
            t = s.time_s
            span = t[-1] - t[0]
            for k, f in enumerate((0.1, 0.2, 0.4, 0.6)):
                self.cursors[k].blockSignals(True)
                self.cursors[k].setPos(t[0] + f * span)
                self.cursors[k].blockSignals(False)
            self._sync_spins()
        self._fill_table()

    def series(self):
        """Current sensorgram processing (param/reference/smoothing/scale), time in seconds."""
        ch = max(0, self.cmb_src.currentIndex())
        name = self.sg.cmb_p1.currentText()
        t, y = self.sg.processed(name, ch)
        return self.s.time_s.copy(), y, name, ch

    def reload(self):
        if self.s is None or not self.s.has_sensorgram:
            return
        t, y, name, ch = self.series()
        self.plot_top.getPlotItem().clearPlots()
        self.plot_top.plot(t, y, pen=pg.mkPen(ch_color(ch), width=1.4))
        ylab = self.sg.ylabel(name)
        self.plot_top.setLabel("left", ylab)
        self.plot_bot.setLabel("left", ylab)
        ref = self.sg.cmb_ref.currentText()
        self.lbl_src.setText(f"<i>Data: {name}, reference {ref}, smoothing {self.sg.sp_smooth.value()}, "
                             f"{self.sg.cmb_scale.currentText()}, Y offset {self.sg.offsets.get(ch, 0.0):.6g} (set on the Sensorgram page)</i>")

    def _fill_events(self):
        if self.s is None:
            return
        evs = [e for e in self.s.m.events if (not self.cb_only_inj.isChecked() or e.is_injection_start)]
        self._evs = evs
        self.tbl_inj.setRowCount(len(evs))
        for r, e in enumerate(evs):
            vals = [f"{e.time_s / 60:.2f}", e.sample, f"{e.concentration:g} {e.conc_unit}", e.comment]
            for c, v in enumerate(vals):
                self.tbl_inj.setItem(r, c, QtWidgets.QTableWidgetItem(v))
        self.tbl_inj.resizeColumnsToContents()

    def _inj_dclick(self, row, col):
        self.cut_event(self._evs[row])

    def cut_event(self, e):
        if self.cb_lock.isChecked():
            d = e.time_s - self.cursors[1].value()          # move the locked group
            for ln in self.cursors:
                ln.blockSignals(True)
                ln.setPos(ln.value() + d)
                ln.blockSignals(False)
            self._sync_spins()
        else:
            self.place_cursors(e.time_s)
        self.ed_name.setText((e.sample.strip() if e.sample.strip() not in ("", "-") else f"Inj {e.time_s / 60:.1f} min"))
        self.sp_conc.setValue(e.concentration)
        if e.conc_unit in UNIT_FACTORS:
            self.cmb_unit.setCurrentText(e.conc_unit)
        if not self._zoomed:
            self._zoom()

    def place_cursors(self, t_inj):
        pos = [t_inj - self.sp_pre.value(), t_inj, t_inj + self.sp_inj.value(),
               t_inj + self.sp_inj.value() + self.sp_post.value()]
        for ln, p in zip(self.cursors, pos):
            ln.blockSignals(True)
            ln.setPos(p)
            ln.blockSignals(False)
        self._sync_spins()

    # --------------------------------------------------------------- cursors
    def _sync_spins(self):
        for sp, ln in zip(self.sp_cur, self.cursors):
            sp.blockSignals(True)
            sp.setValue(ln.value())
            sp.blockSignals(False)
        self._lock_prev = self.cursors[1].value()

    def _cursor_moved(self, ln):
        if self.cb_lock.isChecked() and ln is self.cursors[1] and self._lock_prev is not None:
            d = ln.value() - self._lock_prev
            for o in (0, 2, 3):
                self.cursors[o].blockSignals(True)
                self.cursors[o].setPos(self.cursors[o].value() + d)
                self.cursors[o].blockSignals(False)
        self._sync_spins()

    def _spin_changed(self):
        for sp, ln in zip(self.sp_cur, self.cursors):
            ln.blockSignals(True)
            ln.setPos(sp.value())
            ln.blockSignals(False)
        self._lock_prev = self.cursors[1].value()

    def _zoom(self):
        vb = self.plot_top.tvb
        if self._zoomed:
            vb.fit_all()
            self._zoomed = False
        else:
            a = self.cursors[0].value()
            b = self.cursors[3].value()
            w = b - a
            vb.push_history(force=True)
            vb.setXRange(a - 0.1 * w, b + 0.1 * w, padding=0)   # Y follows automatically unless pinned
            self._zoomed = True

    # ----------------------------------------------------------- collecting
    def _cut(self, base_s, inj_s, inj_e, tail):
        t, y, name, ch = self.series()
        m = (t >= base_s) & (t <= tail)
        return t[m] - inj_s, y[m], name, ch

    def add_current(self):
        if self.s is None:
            return
        bs, i_s, i_e, tl = [ln.value() for ln in self.cursors]
        if not (bs <= i_s <= i_e <= tl):
            error(self, "Cursor order must be Base s. ≤ Inj s. ≤ Inj e. ≤ Tail")
            return
        tt, yy, name, ch = self._cut(bs, i_s, i_e, tl)
        if tt.size < 3:
            error(self, "Too few points between cursors")
            return
        nm = self.ed_name.text().strip() or f"Inj {len(self.collected) + 1}"
        self.collected.append(dict(name=nm, ch=ch, param=name, t=tt, y=yy, conc=self.sp_conc.value(),
                                   unit=self.cmb_unit.currentText(), inj_len=i_e - i_s, base_len=i_s - bs,
                                   t_abs=i_s, use=True))
        self._fill_table()
        self.redraw_bottom()

    def add_all_events(self):
        if self.s is None:
            return
        evs = [e for e in self.s.m.events if e.is_injection_start]
        if not evs:
            info(self, "No injection events found in this file.")
            return
        for e in evs:
            self.place_cursors(e.time_s)
            self.ed_name.setText(e.sample.strip() if e.sample.strip() not in ("", "-") else f"Inj {e.time_s / 60:.1f} min")
            self.sp_conc.setValue(e.concentration)
            if e.conc_unit in UNIT_FACTORS:
                self.cmb_unit.setCurrentText(e.conc_unit)
            self.add_current()

    def corrected(self, d):
        mode = ["none", "slope", "level", "slope+level"][self.cmb_corr.currentIndex()]
        if mode == "none":
            return d["y"]
        return baseline_correct(d["t"], d["y"], -d["base_len"], 0.0, mode)

    def redraw_bottom(self):
        self.plot_bot.clear()
        self.plot_bot.addLegend(offset=(-10, 10), labelTextSize="9pt")
        n = max(1, len(self.collected))
        if not self.collected:
            plot_hint(self.plot_bot, "Add injections with  >> Add injection  to see aligned curves")
            return
        cols = ramp_colors(n)
        order = np.argsort(np.argsort([d.get("conc", 0) or 0 for d in self.collected], kind="stable"))
        for k, d in enumerate(self.collected):
            if not d.get("use", True):
                continue
            col = cols[order[k]]
            self.plot_bot.plot(d["t"], self.corrected(d), pen=pg.mkPen(col, width=1.5),
                               name=f"{d['name']} ({d['conc']:g} {d['unit']})")
        self.plot_bot.addItem(pg.InfiniteLine(0, angle=90, pen=series_pen("cursor")))

    def _fill_table(self):
        self.tbl.blockSignals(True)
        self.tbl.setRowCount(len(self.collected))
        for r, d in enumerate(self.collected):
            it = QtWidgets.QTableWidgetItem()
            it.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            it.setCheckState(QtCore.Qt.Checked if d.get("use", True) else QtCore.Qt.Unchecked)
            self.tbl.setItem(r, 0, it)
            vals = [d["name"], f"{d['ch'] + 1}", f"{d['conc']:g}", d["unit"], f"{d['t_abs'] / 60:.3f}",
                    f"{d['inj_len']:.1f}"]
            for c, v in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(v)
                if c == 1:
                    item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                self.tbl.setItem(r, c + 1, item)
        self.tbl.resizeColumnsToContents()
        self.tbl.blockSignals(False)

    def _tbl_edited(self, it):
        r, c = it.row(), it.column()
        d = self.collected[r]
        try:
            if c == 0:
                d["use"] = it.checkState() == QtCore.Qt.Checked
            elif c == 1:
                d["name"] = it.text()
            elif c == 3:
                d["conc"] = float(it.text())
            elif c == 4:
                d["unit"] = it.text()
            elif c == 5:
                self._recut(d, float(it.text()) * 60.0)
            elif c == 6:
                d["inj_len"] = float(it.text())
        except ValueError:
            pass
        if c == 5:
            self._fill_table()
        self.redraw_bottom()

    def _edit_mode(self, on):
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked | QtWidgets.QAbstractItemView.EditKeyPressed
                                 | QtWidgets.QAbstractItemView.SelectedClicked if on
                                 else QtWidgets.QAbstractItemView.NoEditTriggers)
        self.btn_edit.setText("Done editing" if on else "Edit")
        if on and self.tbl.currentRow() >= 0:
            self.tbl.editItem(self.tbl.item(self.tbl.currentRow(), 1))

    def _recut(self, d, new_start_s):
        """Move an injection's start: cut the same base / injection / tail lengths at the new time."""
        if self.s is None:
            return
        tail = float(d["t"][-1]) if len(d["t"]) else d["inj_len"]
        cur = self.cmb_src.currentIndex()
        try:
            self.cmb_src.blockSignals(True)
            self.cmb_src.setCurrentIndex(d["ch"])
            tt, yy, name, ch = self._cut(new_start_s - d["base_len"], new_start_s, new_start_s + d["inj_len"],
                                         new_start_s + tail)
        finally:
            self.cmb_src.setCurrentIndex(cur)
            self.cmb_src.blockSignals(False)
        if tt.size >= 3:
            d.update(t=tt, y=yy, t_abs=new_start_s)

    def delete_selected(self):
        rows = sorted({i.row() for i in self.tbl.selectedIndexes()}, reverse=True)
        for r in rows:
            del self.collected[r]
        self._fill_table()
        self.redraw_bottom()

    def clear(self):
        self.collected = []
        self._fill_table()
        self.redraw_bottom()

    # ---------------------------------------------------------------- export
    def _export_curves(self):
        out = []
        for d in self.collected:
            if not d.get("use", True):
                continue
            out.append(dict(name=d["name"], t=d["t"], y=self.corrected(d),
                            conc=conc_to_molar(d["conc"], d["unit"]), t_inj_start=0.0, t_inj_end=d["inj_len"]))
        return out

    def export(self, kind):
        if not self.collected:
            info(self, "Add injections first (>> button).")
            return
        base = os.path.splitext(self.s.m.path)[0]
        if kind == "scrubber":
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Scrubber2 export", base + "_scrubber.txt", "Text (*.txt)")
            if fn:
                exporters.export_scrubber(fn, self._export_curves())
                self.save_table(fn + ".steptable.json")
        elif kind == "tracedrawer":
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "TraceDrawer export", base + "_tracedrawer.txt", "Text (*.txt)")
            if fn:
                exporters.export_tracedrawer_txt(fn, self._export_curves(), self.sg.scale_for(self.sg.cmb_p1.currentText())[1])
        else:
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export injections", base + "_injections.csv",
                                                          "CSV (*.csv);;Excel (*.xlsx)")
            if fn:
                cs = self._export_curves()
                hdr, cols = [], []
                for c in cs:
                    unit = self.sg.scale_for(self.sg.cmb_p1.currentText())[1]
                    hdr += [f"{c['name']} time (s)", f"{c['name']} response ({unit}; C={c['conc']:.4g} M)"]
                    cols += [c["t"], c["y"]]
                from .export_all import processing_text
                corr = self.cmb_corr.currentText()
                meta = exporters.meta_header(self.s.m.path, self.cmb_src.currentText(),
                                             processing_text(self.sg) + f"; baseline correction: {corr}",
                                             [f"Parameter: {self.sg.ylabel(self.sg.cmb_p1.currentText())}",
                                              "Time is seconds from the injection start"])
                tbl = [(None, hdr, exporters.cols_to_rows(cols))]
                if fn.lower().endswith(".xlsx"):
                    exporters.write_workbook(fn, {"Injections": {"meta": meta, "tables": tbl}})
                else:
                    exporters.write_tables_csv(fn, tbl, meta)
        if 'fn' in locals() and fn:
            info(self, f"Saved {fn}")

    def save_table(self, fn=None):
        if fn is None or isinstance(fn, bool):
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save step table",
                                                          os.path.splitext(self.s.m.path)[0] + "_steptable.json",
                                                          "JSON (*.json)")
        if not fn:
            return
        rows = [dict(name=d["name"], ch=d["ch"], conc=d["conc"], unit=d["unit"], t_inj_start=d["t_abs"],
                     inj_len=d["inj_len"], base_len=d["base_len"], tail_len=float(d["t"][-1] - d["inj_len"]),
                     use=d.get("use", True)) for d in self.collected]
        with open(fn, "w") as f:
            json.dump({"source": self.s.m.path, "rows": rows}, f, indent=1)

    def load_table(self, fn=None):
        if not fn:
            fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import step table", os.path.dirname(self.s.m.path),
                                                          "Step table (*.json);;All files (*)")
        if not fn:
            return
        with open(fn, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
        for r in rows:
            self.cmb_src.setCurrentIndex(int(r.get("ch", 0)))
            ts = r["t_inj_start"]
            for ln, p in zip(self.cursors, [ts - r["base_len"], ts, ts + r["inj_len"], ts + r["inj_len"] + r["tail_len"]]):
                ln.blockSignals(True)
                ln.setPos(p)
                ln.blockSignals(False)
            self._sync_spins()
            self.ed_name.setText(r["name"])
            self.sp_conc.setValue(r["conc"])
            self.cmb_unit.setCurrentText(r["unit"])
            self.add_current()
            self.collected[-1]["use"] = r.get("use", True)
        self._fill_table()
        self.redraw_bottom()

    def _to_kin(self):
        if not self.collected:
            info(self, "Add injections first (>> button).")
            return
        self.sendToKinetics.emit(self._export_curves())
