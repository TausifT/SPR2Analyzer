"""Kinetics / affinity analysis (TraceDrawer-style).

Two methods:
* Multi-cycle  - separate injections (one concentration each, regenerated between), sent from
                 Advanced Export, fitted globally with a 1:1 model + steady-state affinity.
* Kinetic titration (single-cycle) - increasing concentrations injected one after another
                 without regeneration, then one dissociation; fitted piecewise with a 1:1 model.
"""
from __future__ import annotations

import os
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import exporters
from ..kinetics import (Curve, UNIT_FACTORS, conc_to_molar, fit_global_11, fit_titration,
                        steady_state_affinity, titration_isotherm)
from .theme import Section, T, primary, pt, section_panel
from .common import FloatEdit, ch_color, make_plot, save_plot_image, info, error

METHODS = ["Multi-cycle (separate injections)", "Kinetic titration (single-cycle)"]

# one clearly different colour per injection (qualitative palette, readable on light and dark)
INJ_COLORS = ["#e6194b", "#f58231", "#3cb44b", "#4363d8", "#911eb4", "#00a3a3", "#f032e6", "#9a6324",
              "#808000", "#000075", "#ff7f7f", "#7f7fff"]


def inj_color(k, alpha=None):
    c = QtGui.QColor(INJ_COLORS[k % len(INJ_COLORS)])
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def fmt_molar(c):
    for f, u in ((1e-3, "mM"), (1e-6, "µM"), (1e-9, "nM"), (1e-12, "pM")):
        if c >= f * 0.9999:
            return f"{c / f:.3g} {u}"
    return f"{c:.3g} M"


class KineticsTab(QtWidgets.QWidget):
    def __init__(self, sensorgram_tab=None, hub=None, parent=None):
        super().__init__(parent)
        self.sg = sensorgram_tab
        self.hub = hub
        self.s = None
        self.curves = []
        self.result = None
        self.kt_result = None

        # ---------------------------------------------------------- method
        self.cmb_method = QtWidgets.QComboBox()
        self.cmb_method.addItems(METHODS)
        s_m = Section("Method", "kin_method")
        fm = s_m.form()
        fm.addRow("Method", self.cmb_method)
        self.lbl_method = QtWidgets.QLabel("")
        self.lbl_method.setObjectName("Hint")
        self.lbl_method.setWordWrap(True)
        s_m.addWidget(self.lbl_method)

        # ------------------------------------------------- multi-cycle UI
        self.tbl = QtWidgets.QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Use", "Curve", "Conc (M)", "Inj len (s)", "Report pt"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.itemChanged.connect(self._edited)
        self.cb_bulk = QtWidgets.QCheckBox("Fit bulk (RI) jump per curve")
        self.cb_bulk.setChecked(True)
        self.cb_local = QtWidgets.QCheckBox("Local Rmax per curve")
        self.sp_ka = FloatEdit(1e5, 1, 1e10, 0, 1000)
        self.sp_kd = FloatEdit(1e-3, 1e-7, 10, 6, 1e-4)
        self.sp_win = FloatEdit(0, 0, 1e6, 0, 60, " s")
        self.sp_win.setToolTip("Only fit data up to this time after injection start (0 = all)")
        self.sp_rep = FloatEdit(10, 1, 1e4, 0, 5, " s")
        self.sp_rep.setToolTip("Steady-state report point: average this long before injection end")
        self.btn_fit = QtWidgets.QPushButton("Fit 1:1 kinetics")
        self.btn_aff = QtWidgets.QPushButton("Steady-state affinity")

        self.s_curves = Section("Curves (from Advanced Export)", "kin_curves")
        self.tbl.setMinimumHeight(160)
        self.s_curves.addWidget(self.tbl, 1)
        self.s_mopts = Section("Fit options", "kin_opts")
        f = self.s_mopts.form()
        f.addRow(self.cb_bulk)
        f.addRow(self.cb_local)
        f.addRow("Initial ka (1/Ms)", self.sp_ka)
        f.addRow("Initial kd (1/s)", self.sp_kd)
        f.addRow("Fit window", self.sp_win)
        f.addRow("Report window", self.sp_rep)
        g = QtWidgets.QGridLayout()
        g.addWidget(primary(self.btn_fit), 0, 0)
        g.addWidget(self.btn_aff, 0, 1)
        self.s_mopts.addLayout(g)

        # ------------------------------------------- kinetic titration UI
        self.kt_chlist = QtWidgets.QListWidget()
        self.kt_chlist.setMaximumHeight(92)
        self.kt_chlist.setToolTip("Tick several channels to measure them together: each is fitted on its own and "
                                  "the kinetics and isotherm show the averages")
        self.kt_start = FloatEdit(0, -1e6, 1e6, 2, 1, " min")
        self.kt_end = FloatEdit(0, -1e6, 1e6, 2, 1, " min")
        self.kt_btn_view = QtWidgets.QPushButton("Use Sensorgram view range")
        self.kt_base = FloatEdit(60, 0, 1e5, 0, 10, " s")
        self.kt_base.setToolTip("Baseline window before the first injection; its mean is set to zero. "
                                "Not used for channels that have a Y offset on the Sensorgram page")
        self.kt_src = QtWidgets.QLabel("")
        self.kt_src.setObjectName("Hint")
        self.kt_src.setWordWrap(True)
        self.s_ktdata = Section("Titration data", "kt_data")
        fd = self.s_ktdata.form()
        fd.addRow("Channels", self.kt_chlist)
        fd.addRow("Start", self.kt_start)
        fd.addRow("End", self.kt_end)
        fd.addRow(self.kt_btn_view)
        fd.addRow("Baseline before 1st inj.", self.kt_base)
        self.s_ktdata.addWidget(self.kt_src)

        self.kt_tbl = QtWidgets.QTableWidget(0, 4)
        self.kt_tbl.setHorizontalHeaderLabels(["Start (min)", "Length (s)", "Conc", "Unit"])
        self.kt_tbl.verticalHeader().setVisible(False)
        self.kt_tbl.horizontalHeader().setStretchLastSection(True)
        self.kt_tbl.setMinimumHeight(170)
        self.kt_len = FloatEdit(120, 1, 1e5, 0, 10, " s")
        self.kt_len.setToolTip("Contact time used when filling injections from events")
        self.kt_btn_fill = QtWidgets.QPushButton("Fill from INJ events in range")
        self.kt_btn_add = QtWidgets.QPushButton("Add")
        self.kt_btn_del = QtWidgets.QPushButton("Remove")
        self.kt_btn_series = QtWidgets.QPushButton("Dilution series…")
        self.kt_btn_series.setToolTip("Fill concentrations as a series: top concentration and dilution factor")
        self.s_ktinj = Section("Injections (low → high)", "kt_inj")
        fl = self.s_ktinj.form()
        fl.addRow("Injection length", self.kt_len)
        self.s_ktinj.addWidget(self.kt_btn_fill)
        self.s_ktinj.addWidget(self.kt_tbl, 1)
        hb = QtWidgets.QHBoxLayout()
        hb.addWidget(self.kt_btn_add)
        hb.addWidget(self.kt_btn_del)
        hb.addWidget(self.kt_btn_series)
        self.s_ktinj.addLayout(hb)

        self.kt_bulk = QtWidgets.QCheckBox("Fit bulk (RI) jump per injection")
        self.kt_bulk.setChecked(True)
        self.kt_drift = QtWidgets.QCheckBox("Fit linear baseline drift")
        self.kt_rep = FloatEdit(10, 1, 1e4, 0, 5, " s")
        self.kt_rep.setToolTip("Isotherm: average the response over this long at the end of each injection")
        self.kt_ka = FloatEdit(1e5, 1, 1e10, 0, 1000)
        self.kt_kd = FloatEdit(1e-3, 1e-7, 10, 6, 1e-4)
        self.kt_btn_fit = QtWidgets.QPushButton("Fit kinetic titration")
        self.kt_btn_exp = QtWidgets.QPushButton("Export data + fit…")
        self.s_ktopts = Section("Fit options", "kt_opts")
        fo = self.s_ktopts.form()
        fo.addRow(self.kt_bulk)
        fo.addRow(self.kt_drift)
        fo.addRow("Initial ka (1/Ms)", self.kt_ka)
        fo.addRow("Initial kd (1/s)", self.kt_kd)
        fo.addRow("Isotherm report window", self.kt_rep)
        gk = QtWidgets.QGridLayout()
        gk.addWidget(primary(self.kt_btn_fit), 0, 0)
        gk.addWidget(self.kt_btn_exp, 0, 1)
        self.s_ktopts.addLayout(gk)

        # ---------------------------------------------------------- results
        self.btn_copy = QtWidgets.QPushButton("Copy results")
        self.btn_img = QtWidgets.QPushButton("Image…")
        self.txt = QtWidgets.QTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMinimumHeight(170)
        s_r = Section("Results", "kin_results")
        s_r.addWidget(self.txt)
        gr = QtWidgets.QHBoxLayout()
        gr.addWidget(self.btn_copy)
        gr.addWidget(self.btn_img)
        s_r.addLayout(gr)

        ctrl = section_panel(s_m, self.s_curves, self.s_mopts, self.s_ktdata, self.s_ktinj, self.s_ktopts, s_r)

        self.plot = make_plot("Time from injection start (s)", "Response")
        self.plot_aff = make_plot("Concentration (M)", "Response at report point", legend=False)
        self.plot_aff.setLogMode(x=True, y=False)
        self.plot_res = make_plot("Time (min)", "Residual", legend=False)
        self.plot_res.setXLink(self.plot)
        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        vs.addWidget(self.plot)
        vs.addWidget(self.plot_aff)
        vs.addWidget(self.plot_res)
        vs.setSizes([600, 300, 200])
        sp = QtWidgets.QSplitter()
        sp.addWidget(vs)
        sp.addWidget(ctrl)
        sp.setStretchFactor(0, 1)
        ctrl.setMinimumWidth(400)
        sp.setSizes([860, 420])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(sp)

        self.cmb_method.currentIndexChanged.connect(self._method_changed)
        self.btn_fit.clicked.connect(self.fit)
        self.btn_aff.clicked.connect(self.affinity)
        self.btn_copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.txt.toPlainText()))
        self.btn_img.clicked.connect(lambda: save_plot_image(self.plot, self, "kinetics"))
        self.kt_btn_view.clicked.connect(self._range_from_view)
        self.kt_btn_fill.clicked.connect(self._fill_from_events)
        self.kt_btn_add.clicked.connect(lambda: self._add_inj_row(self.kt_end.value() - 1, self.kt_len.value(), 0, "nM"))
        self.kt_btn_del.clicked.connect(self._del_inj_row)
        self.kt_btn_series.clicked.connect(self._dilution_series)
        self.kt_btn_fit.clicked.connect(self.fit_titration)
        self.kt_btn_exp.clicked.connect(self.export_titration)
        self.kt_chlist.itemChanged.connect(self._kt_preview)
        self.kt_rep.valueChanged.connect(lambda *a: self._kt_draw())
        for w in (self.kt_start, self.kt_end, self.kt_base):
            w.valueChanged.connect(self._kt_preview)
        self.kt_tbl.itemChanged.connect(self._kt_preview)
        self._method_changed()

    # ------------------------------------------------------------ session
    def set_session(self, s):
        self.s = s
        self.kt_chlist.blockSignals(True)
        self.kt_chlist.clear()
        for i, lab in enumerate(s.labels):
            it = QtWidgets.QListWidgetItem(lab)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if i == 0 else QtCore.Qt.Unchecked)
            self.kt_chlist.addItem(it)
        self.kt_chlist.blockSignals(False)
        if s.n_scans:
            # default range: first to last injection event (+ margins), else the whole run
            inj = [e.time_s for e in s.m.events if e.is_injection_start]
            if inj:
                a, b = inj[0] - 120, min(s.time_s[-1], inj[-1] + 900)
            else:
                a, b = s.time_s[0], s.time_s[-1]
            self.kt_start.setValue(a / 60)
            self.kt_end.setValue(b / 60)
        self.kt_result = None
        self._kt_preview()

    def _method_changed(self, *a):
        kt = self.cmb_method.currentIndex() == 1
        for sct in (self.s_curves, self.s_mopts):
            sct.setVisible(not kt)
        for sct in (self.s_ktdata, self.s_ktinj, self.s_ktopts):
            sct.setVisible(kt)
        self.plot_aff.setVisible(True)
        self.plot_res.setVisible(kt)
        self.plot_aff.setLabel("left", "Response at end of injection / Req" if kt else "Response at report point")
        self.lbl_method.setText(
            "Increasing concentrations injected one after another without regeneration, then one "
            "dissociation. Fitted piecewise with a 1:1 model (ka, kd, Rmax shared)." if kt else
            "Separate injections, one concentration each, cut and baseline-corrected in Advanced Export, "
            "fitted globally with a 1:1 model.")
        self.plot.setLabel("bottom", "Time (min)" if kt else "Time from injection start (s)")
        if kt:
            self._kt_preview()
        else:
            self.redraw()

    # ============================================================ multi-cycle
    def set_curves(self, curves):
        self.cmb_method.setCurrentIndex(0)
        self.curves = [Curve(c["name"], np.asarray(c["t"], float), np.asarray(c["y"], float), c["conc"],
                             c["t_inj_end"]) for c in curves]
        self.result = None
        self._aff_done = False
        self._fill()
        self.redraw()

    def _fill(self):
        self.tbl.blockSignals(True)
        self.tbl.setRowCount(len(self.curves))
        for r, c in enumerate(self.curves):
            it = QtWidgets.QTableWidgetItem()
            it.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            it.setCheckState(QtCore.Qt.Checked if c.include else QtCore.Qt.Unchecked)
            self.tbl.setItem(r, 0, it)
            self.tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(c.name))
            self.tbl.setItem(r, 2, QtWidgets.QTableWidgetItem(f"{c.conc:.4g}"))
            self.tbl.setItem(r, 3, QtWidgets.QTableWidgetItem(f"{c.t_inj_end:.1f}"))
            self.tbl.setItem(r, 4, QtWidgets.QTableWidgetItem(f"{self.report(c):.5g}"))
        self.tbl.resizeColumnsToContents()
        self.tbl.blockSignals(False)

    def _edited(self, it):
        c = self.curves[it.row()]
        try:
            if it.column() == 0:
                c.include = it.checkState() == QtCore.Qt.Checked
            elif it.column() == 1:
                c.name = it.text()
            elif it.column() == 2:
                c.conc = float(it.text())
            elif it.column() == 3:
                c.t_inj_end = float(it.text())
        except ValueError:
            pass
        self.redraw()

    def report(self, c):
        m = (c.t <= c.t_inj_end) & (c.t >= c.t_inj_end - self.sp_rep.value())
        return float(np.nanmean(c.y[m])) if m.any() else np.nan

    def redraw(self):
        if self.cmb_method.currentIndex() == 1:
            return self._kt_draw()
        self.plot.clear()
        self.plot.addLegend(offset=(-10, 10), labelTextSize=pt(9))
        n = max(len(self.curves), 6)
        for k, c in enumerate(self.curves):
            if not c.include:
                continue
            col = pg.intColor(k, hues=n)
            self.plot.plot(c.t, c.y, pen=pg.mkPen(col, width=1.2), name=f"{c.name} {c.conc:.3g} M")
        if self.result:
            for c, yf in self.result["fits"]:
                self.plot.plot(c.t, yf, pen=pg.mkPen(T("plot_fg"), width=1.5, style=QtCore.Qt.DashLine))

    def fit(self):
        if not self.curves:
            info(self, "Send injections from the Advanced export page first.")
            return
        try:
            win = self.sp_win.value() or None
            r = fit_global_11(self.curves, fit_bulk=self.cb_bulk.isChecked(), local_rmax=self.cb_local.isChecked(),
                              ka0=self.sp_ka.value(), kd0=self.sp_kd.value(), t_window=win)
        except Exception as e:
            error(self, f"Fit failed: {e}")
            return
        self.result = r
        e = r["errors"]
        lines = ["1:1 Langmuir global fit (multi-cycle)",
                 f"ka  = {r['ka']:.4g} 1/(M·s)" + (f"  ± {e['ka']:.2g}" if "ka" in e else ""),
                 f"kd  = {r['kd']:.4g} 1/s" + (f"  ± {e['kd']:.2g}" if "kd" in e else ""),
                 f"KD  = {r['KD']:.4g} M",
                 "Rmax = " + ", ".join(f"{v:.4g}" for v in r["Rmax"]),
                 "bulk = " + ", ".join(f"{v:.3g}" for v in r["bulk"]),
                 f"Chi² (reduced) = {r['chi2']:.4g}",
                 f"t½ (dissociation) = {np.log(2) / r['kd']:.4g} s"]
        self.txt.setPlainText("\n".join(lines))
        self.redraw()

    def affinity(self):
        cs = [c for c in self.curves if c.include and c.conc > 0]
        if len(cs) < 2:
            info(self, "Need at least two included curves with concentration > 0.")
            return
        C = np.array([c.conc for c in cs])
        Rq = np.array([self.report(c) for c in cs])
        self.plot_aff.clear()
        self.plot_aff.plot(C, Rq, pen=None, symbol="o", symbolBrush=ch_color(0))
        try:
            KD, Rmax, f = steady_state_affinity(C, Rq)
            cc = np.logspace(np.log10(C.min() / 3), np.log10(C.max() * 3), 200)
            self.plot_aff.plot(cc, f(cc), pen=pg.mkPen(T("plot_fg"), width=1.5))
            self.txt.append(f"\nSteady-state affinity: KD = {KD:.4g} M, Rmax = {Rmax:.4g}")
            self._aff_done = True
        except Exception as e:
            self.txt.append(f"\nAffinity fit failed: {e}")
        self._fill()

    # ====================================================== kinetic titration
    def _range_from_view(self):
        if self.sg is None or self.s is None:
            return
        x0, x1 = self.sg.plot1.getPlotItem().vb.viewRange()[0]
        tu = self.sg.tu()
        self.kt_start.setValue((x0 * tu + self.sg.t_zero) / 60)
        self.kt_end.setValue((x1 * tu + self.sg.t_zero) / 60)
        vis = set(self.sg.visible_channels() or [0])
        self.kt_chlist.blockSignals(True)
        for i in range(self.kt_chlist.count()):
            self.kt_chlist.item(i).setCheckState(QtCore.Qt.Checked if i in vis else QtCore.Qt.Unchecked)
        self.kt_chlist.blockSignals(False)
        self._kt_preview()

    def _add_inj_row(self, start_min, length_s, conc, unit):
        self.kt_tbl.blockSignals(True)
        r = self.kt_tbl.rowCount()
        self.kt_tbl.insertRow(r)
        self.kt_tbl.setItem(r, 0, QtWidgets.QTableWidgetItem(f"{start_min:.3f}"))
        self.kt_tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{length_s:g}"))
        self.kt_tbl.setItem(r, 2, QtWidgets.QTableWidgetItem(f"{conc:g}"))
        cmb = QtWidgets.QComboBox()
        cmb.addItems(list(UNIT_FACTORS))
        cmb.setCurrentText(unit if unit in UNIT_FACTORS else "nM")
        cmb.currentIndexChanged.connect(self._kt_preview)
        self.kt_tbl.setCellWidget(r, 3, cmb)
        self.kt_tbl.blockSignals(False)
        self._kt_preview()

    def _del_inj_row(self):
        rows = sorted({i.row() for i in self.kt_tbl.selectedIndexes()}, reverse=True) or [self.kt_tbl.rowCount() - 1]
        for r in rows:
            if r >= 0:
                self.kt_tbl.removeRow(r)
        self._kt_preview()

    def _fill_from_events(self):
        if self.s is None:
            return
        a, b = self.kt_start.value() * 60, self.kt_end.value() * 60
        evs = [e for e in self.s.m.events if e.is_injection_start and a <= e.time_s <= b]
        if not evs:
            info(self, "No injection (INJ) events inside the Start–End range. Add rows by hand or widen the range.")
            return
        self.kt_tbl.setRowCount(0)
        for e in evs:
            unit = e.conc_unit if e.conc_unit in UNIT_FACTORS else "nM"
            self._add_inj_row(e.time_s / 60, self.kt_len.value(), e.concentration, unit)

    def _dilution_series(self):
        n = self.kt_tbl.rowCount()
        if n == 0:
            info(self, "Add the injections first.")
            return
        top, ok = QtWidgets.QInputDialog.getDouble(self, "Dilution series", "Highest (last) concentration:", 100, 0, 1e12, 4)
        if not ok:
            return
        fac, ok = QtWidgets.QInputDialog.getDouble(self, "Dilution series", "Dilution factor between injections:", 2, 1.01, 1000, 3)
        if not ok:
            return
        self.kt_tbl.blockSignals(True)
        for r in range(n):
            self.kt_tbl.setItem(r, 2, QtWidgets.QTableWidgetItem(f"{top / fac ** (n - 1 - r):.6g}"))
        self.kt_tbl.blockSignals(False)
        self._kt_preview()

    def schedule(self):
        """[(t_start_s, t_end_s, conc_M)] sorted, from the injection table."""
        out = []
        for r in range(self.kt_tbl.rowCount()):
            try:
                st = float(self.kt_tbl.item(r, 0).text()) * 60
                ln = float(self.kt_tbl.item(r, 1).text())
                c = float(self.kt_tbl.item(r, 2).text())
            except (AttributeError, ValueError):
                continue
            cmb = self.kt_tbl.cellWidget(r, 3)
            unit = cmb.currentText() if cmb else "nM"
            out.append((st, st + ln, conc_to_molar(c, unit)))
        return sorted(out)

    def kt_channels(self):
        """Ticked channels (at least the first one)."""
        out = [i for i in range(self.kt_chlist.count())
               if self.kt_chlist.item(i).checkState() == QtCore.Qt.Checked]
        return out or ([0] if self.kt_chlist.count() else [])

    def kt_data(self, ch=None):
        """(t_s, y, name, unit) for one channel in the titration window, baseline set to zero before
        the first injection."""
        s = self.s
        if ch is None:
            ch = (self.kt_channels() or [0])[0]
        name = self.sg.cmb_p1.currentText() if self.sg else "PeakMinAngle"
        _, y = self.sg.processed(name, ch)
        own_offset = bool(self.sg.offsets.get(ch, 0.0))
        t = s.time_s
        a, b = self.kt_start.value() * 60, self.kt_end.value() * 60
        m = (t >= a) & (t <= b) & np.isfinite(y)
        t, y = t[m], np.asarray(y, float)[m]
        sch = self.schedule()
        if sch and t.size and not own_offset:
            t0 = sch[0][0]
            bm = (t >= t0 - self.kt_base.value()) & (t < t0)
            if bm.any():
                y = y - np.nanmean(y[bm])
        unit = self.sg.scale_for(name)[1] if self.sg else ""
        chans = self.kt_channels()
        who = ", ".join(self.s.labels[c].split(" ")[0] for c in chans)
        self.kt_src.setText(f"Data: {name} ({unit}) of {who}, with the Sensorgram's reference, smoothing, spike "
                            f"removal, scaling and Y offsets (channels with no offset are zeroed on the baseline "
                            f"before the 1st injection)." + (f"  {len(chans)} channels are fitted separately and "
                                                      "averaged." if len(chans) > 1 else ""))
        return t, y, name, unit

    def _kt_preview(self, *a):
        if self.cmb_method.currentIndex() != 1:
            return
        self.kt_result = None
        self._kt_draw()

    def _kt_draw(self):
        self.plot.clear()
        self.plot_res.clear()
        self.plot_aff.clear()
        if self.s is None or not self.s.params or self.sg is None:
            return
        self.plot.addLegend(offset=(-10, 10), labelTextSize=pt(9))
        chans = self.kt_channels()
        multi = len(chans) > 1
        sch = self.schedule()
        data = {ch: self.kt_data(ch) for ch in chans}
        name, unit = data[chans[0]][2], data[chans[0]][3]
        self.plot.setLabel("left", f"Δ {name} ({unit})")
        # shaded band, coloured start line and label for every injection; same bands on the residuals
        for k, (a, b, c) in enumerate(sch):
            for pl, labelled in ((self.plot, True), (self.plot_res, False)):
                reg = pg.LinearRegionItem((a / 60, b / 60), movable=False, brush=pg.mkBrush(inj_color(k, 45)))
                for ln in reg.lines:
                    ln.setPen(pg.mkPen(None))
                reg.setZValue(-20)
                pl.addItem(reg, ignoreBounds=True)
                ln = pg.InfiniteLine(a / 60, angle=90, pen=pg.mkPen(inj_color(k), width=1.5, style=QtCore.Qt.DashLine))
                if labelled:
                    pg.InfLineLabel(ln, f"{k + 1}: {fmt_molar(c)}", position=0.93, anchors=[(0, 0), (0, 0)],
                                    color=inj_color(k), fill=pg.mkBrush(255, 255, 255, 210))
                ln.setZValue(-10)
                pl.addItem(ln, ignoreBounds=True)
        res = self.kt_result
        for ch in chans:
            t, y = data[ch][0], data[ch][1]
            if multi:
                # several channels: one colour per channel, injections shown by the bands
                self.plot.plot(t / 60, y, pen=pg.mkPen(ch_color(ch), width=1.3), name=self.s.labels[ch].split(" ")[0])
            else:
                self.plot.plot(t / 60, y, pen=pg.mkPen(ch_color(ch), width=1.2), name="buffer / dissociation")
                for k, (a, b, c) in enumerate(sch):
                    m = (t >= a) & (t <= b)
                    if m.any():
                        self.plot.plot(t[m] / 60, y[m], pen=pg.mkPen(inj_color(k), width=1.6),
                                       name=f"inj {k + 1}: {fmt_molar(c)}")
            if res is not None and ch in res["per"]:
                r = res["per"][ch]
                self.plot.plot(r["t"] / 60, r["fit"], pen=pg.mkPen(T("plot_fg"), width=1.6, style=QtCore.Qt.DashLine),
                               name="1:1 fit" if ch == chans[0] else None)
                self.plot_res.plot(r["t"] / 60, r["y"] - r["fit"],
                                   pen=pg.mkPen(ch_color(ch) if multi else T("plot_fg"), width=1))
        if res is not None:
            self.plot_res.addItem(pg.InfiniteLine(0, angle=0, pen=pg.mkPen(T("axis"))))
        self._kt_isotherm(data, sch, unit)

    # ------------------------------------------------------------ isotherm
    def _iso_rows(self, data, sch):
        """Per-injection isotherm values averaged over the ticked channels.

        One channel : error = standard error from the noise of the averaged points (propagated
                      through the extrapolation for Req).
        Several     : error = standard deviation between channels; SEM = SD/√n is used to weight the fit."""
        res = self.kt_result
        per = {}
        for ch, (t, y, _, _) in data.items():
            r = res["per"].get(ch) if res is not None else None
            for row in titration_isotherm(t, y, sch, self.kt_rep.value(), r):
                if row["conc"] > 0:
                    per.setdefault(row["k"], []).append(row)
        rows = []
        for k in sorted(per):
            rs = per[k]
            n = len(rs)
            out = {"k": k, "conc": rs[0]["conc"], "n": n}
            for key in ("observed", "Req", "frac"):
                v = np.array([r[key] for r in rs], float)
                v = v[np.isfinite(v)]
                out[key] = float(v.mean()) if v.size else np.nan
                out[key + "_n"] = int(v.size)
                if v.size > 1:
                    out[key + "_err"] = float(v.std(ddof=1))
                    out[key + "_sem"] = out[key + "_err"] / np.sqrt(v.size)
                else:
                    se = rs[0].get(key + "_se", np.nan) if key != "frac" else np.nan
                    out[key + "_err"] = out[key + "_sem"] = float(se) if se is not None else np.nan
            out["values"] = {key: [r[key] for r in rs] for key in ("observed", "Req")}
            rows.append(out)
        return rows

    def _kt_isotherm(self, data, sch, unit):
        """Response vs concentration, one point per injection, with Langmuir fits."""
        p = self.plot_aff
        p.clear()
        p.setLogMode(x=True, y=False)
        p.setLabel("bottom", "Concentration (M)")
        p.setLabel("left", f"Response ({unit})")
        if p.plotItem.legend is None:
            p.addLegend(offset=(8, 4), labelTextSize=pt(8))
        p.plotItem.legend.clear()
        rows = self._iso_rows(data, sch)
        n_ch = len(data)
        self.kt_iso = {"rows": rows, "fits": {}, "n_ch": n_ch}
        if not rows:
            return
        C = np.array([r["conc"] for r in rows])
        obs = np.array([r["observed"] for r in rows])
        oer = np.array([r["observed_err"] for r in rows])
        osem = np.array([r["observed_sem"] for r in rows])
        Req = np.array([r["Req"] for r in rows])
        Rer = np.array([r["Req_err"] for r in rows])
        Rsem = np.array([r["Req_sem"] for r in rows])
        cc = np.logspace(np.log10(C.min() / 5), np.log10(C.max() * 5), 300)
        tag = f" (mean of {n_ch})" if n_ch > 1 else ""
        if n_ch > 1 and np.isfinite(oer).any():
            ok = np.isfinite(oer)
            p.addItem(pg.ErrorBarItem(x=np.log10(C[ok]), y=obs[ok], height=2 * oer[ok], beam=0.03,
                                      pen=pg.mkPen(T("muted"), width=1)))
        for k, r in enumerate(rows):
            p.plot([r["conc"]], [r["observed"]], pen=None, symbol="s", symbolSize=9, symbolBrush=None,
                   symbolPen=pg.mkPen(inj_color(r["k"]), width=1.8),
                   name=f"end of injection{tag}" if k == 0 else None)
        res = self.kt_result
        if res is not None and np.isfinite(Req).any():
            ok = np.isfinite(Req)
            p.addItem(pg.ErrorBarItem(x=np.log10(C[ok]), y=Req[ok], height=2 * np.nan_to_num(Rer[ok]),
                                      beam=0.04, pen=pg.mkPen(T("muted"), width=1)))
            for k, r in enumerate(rows):
                if np.isfinite(r["Req"]):
                    p.plot([r["conc"]], [r["Req"]], pen=None, symbol="o", symbolSize=10, symbolBrush=inj_color(r["k"]),
                           symbolPen=pg.mkPen(T("plot_fg"), width=0.8),
                           name=f"Req, extrapolated{tag}" if k == 0 else None)
            m = res["mean"]
            p.plot(cc, m["Rmax"] * cc / (cc + m["KD"]), pen=pg.mkPen(T("muted"), width=1.4, style=QtCore.Qt.DashLine),
                   name=f"from kinetic fit{tag}: KD {fmt_molar(m['KD'])}")
        for key, vals, sig, style, label in (("Req", Req, Rsem, QtCore.Qt.SolidLine, "Langmuir fit to Req"),
                                              ("observed", obs, osem, QtCore.Qt.DotLine, "Langmuir fit to end of inj.")):
            ok = np.isfinite(vals)
            if ok.sum() < 2:
                continue
            s_ = sig[ok] if np.all(np.isfinite(sig[ok])) and np.all(sig[ok] > 0) else None
            try:
                KD, Rmax, f, st = steady_state_affinity(C[ok], vals[ok], sigma=s_, full=True)
            except Exception:  # noqa: BLE001
                continue
            st["undetermined"] = KD > 10 * C[ok].max()
            self.kt_iso["fits"][key] = (KD, Rmax, st)
            p.plot(cc, f(cc), pen=pg.mkPen(T("plot_fg"), width=2 if key == "Req" else 1.4, style=style),
                   name=f"{label}: " + ("no saturation, KD not determined" if st["undetermined"]
                                        else f"KD {fmt_molar(KD)}"))
        vals = np.concatenate([(obs + np.nan_to_num(oer))[np.isfinite(obs)], (Req + np.nan_to_num(Rer))[np.isfinite(Req)]])
        if vals.size:
            lo, hi = min(0.0, float(np.nanmin(np.concatenate([obs, Req[np.isfinite(Req)] - np.nan_to_num(Rer[np.isfinite(Req)])])))), float(vals.max())
            span = (hi - lo) or 1.0
            p.setXRange(np.log10(cc[0]), np.log10(cc[-1]), padding=0)
            p.setYRange(lo - 0.05 * span, hi + 1.3 * span, padding=0)
        best = next((v for k_, v in self.kt_iso["fits"].items() if not v[2].get("undetermined")), None)
        if best:
            p.addItem(pg.InfiniteLine(np.log10(best[0]), angle=90,
                                      pen=pg.mkPen(T("plot_fg"), width=1, style=QtCore.Qt.DotLine)), ignoreBounds=True)

    def isotherm_text(self, unit):
        iso = getattr(self, "kt_iso", None)
        if not iso or not iso["rows"]:
            return []
        n_ch = iso["n_ch"]
        err = "SD" if n_ch > 1 else "SE"
        out = ["", f"Isotherm (one point per injection{', mean of %d channels' % n_ch if n_ch > 1 else ''})",
               f"{'#':>2} {'conc':>9} {'end of inj.':>11} {'± ' + err:>8} {'% of eq.':>8} {'Req':>10} {'± ' + err:>8}"]
        for r in iso["rows"]:
            def f(v, fmt):
                return format(v, fmt) if np.isfinite(v) else "–"
            out.append(f"{r['k'] + 1:>2} {fmt_molar(r['conc']):>9} {f(r['observed'], '.4g'):>11} "
                       f"{f(r['observed_err'], '.2g'):>8} {f(100 * r['frac'], '.1f'):>8} {f(r['Req'], '.4g'):>10} "
                       f"{f(r['Req_err'], '.2g'):>8}")
        for key, lab in (("Req", "Steady-state KD (Langmuir fit to extrapolated Req)"),
                         ("observed", "Apparent KD (Langmuir fit to end-of-injection response)")):
            if key in iso["fits"]:
                KD, Rmax, st = iso["fits"][key]
                if st.get("undetermined"):
                    out.append(f"{lab}: not determined. The points rise almost linearly (no saturation), so the "
                               f"fitted KD runs above 10× the highest concentration.")
                    continue
                out.append(f"{lab}: KD = {KD:.4g} M ({KD * 1e9:.4g} nM) ± {st['KD_se']:.2g}, "
                           f"Rmax = {Rmax:.4g} {unit}, R² = {st['r2']:.3f}")
        if n_ch > 1:
            out.append(f"Error bars and ± are the SD between the {n_ch} channels; the Langmuir fits are weighted by "
                       f"the SEM (SD/√{n_ch}).")
        else:
            out.append("Error bars and ± are standard errors from the signal noise (RMS residual over the averaged "
                       "points), propagated through the extrapolation for Req. They do not include the uncertainty "
                       "of kobs. Tick several channels to get replicate SDs instead.")
        fr = [r["frac"] for r in iso["rows"] if np.isfinite(r["frac"])]
        if fr and max(fr) < 0.9:
            out.append(f"Note: the injections reached at most {100 * max(fr):.0f}% of equilibrium, so the end-of-injection "
                       "response is not a steady-state value and the apparent KD is biased. Req is extrapolated with "
                       "kobs from the kinetic fit, and its error grows as the % of equilibrium falls. The kinetic "
                       "KD = kd/ka uses all the data and is the better estimate for this run.")
        return out

    # ------------------------------------------------------------ fit
    def fit_titration(self):
        if self.s is None:
            return
        sch = self.schedule()
        if not sch:
            info(self, "Add the injections first (Fill from INJ events, or Add).")
            return
        chans = self.kt_channels()
        per, failed = {}, []
        name = unit = ""
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            for ch in chans:
                t, y, name, unit = self.kt_data(ch)
                if t.size < 10:
                    failed.append(f"{self.s.labels[ch]}: too few points in the Start–End range")
                    continue
                try:
                    per[ch] = fit_titration(t, y, sch, fit_bulk=self.kt_bulk.isChecked(),
                                            fit_drift=self.kt_drift.isChecked(),
                                            ka0=self.kt_ka.value(), kd0=self.kt_kd.value())
                except Exception as e:  # noqa: BLE001
                    failed.append(f"{self.s.labels[ch]}: {e}")
                QtWidgets.QApplication.processEvents()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not per:
            error(self, "Fit failed:\n" + "\n".join(failed))
            return
        keys = ("ka", "kd", "KD", "Rmax", "rms", "chi2")
        mean, sd = {}, {}
        for key in keys:
            v = np.array([per[c][key] for c in per], float)
            mean[key] = float(v.mean())
            sd[key] = float(v.std(ddof=1)) if v.size > 1 else np.nan
        self.kt_result = {"per": per, "mean": mean, "sd": sd, "chans": list(per)}
        n = len(per)
        concs = ", ".join(f"{c * 1e9:.3g}" for _, _, c in sch)
        lines = ["1:1 kinetic titration (single-cycle) fit",
                 f"Data: {name} ({unit})   injections: {len(sch)}, concentrations (nM): {concs}"]
        if n == 1:
            ch = next(iter(per))
            r = per[ch]
            e = r["errors"]
            lines += [f"Channel: {self.s.labels[ch]}",
                      f"ka  = {r['ka']:.4g} 1/(M·s)" + (f"  ± {e['ka']:.2g}" if "ka" in e else ""),
                      f"kd  = {r['kd']:.4g} 1/s" + (f"  ± {e['kd']:.2g}" if "kd" in e else ""),
                      f"KD  = {r['KD']:.4g} M  ({r['KD'] * 1e9:.4g} nM)",
                      f"Rmax = {r['Rmax']:.4g} {unit}" + (f"  ± {e['Rmax']:.2g}" if "Rmax" in e else "")]
            if r["bulk"]:
                lines.append("bulk = " + ", ".join(f"{v:.3g}" for v in r["bulk"]))
            if self.kt_drift.isChecked():
                lines.append(f"drift = {r['drift'] * 60:.4g} {unit}/min")
            lines += [f"RMS residual = {r['rms']:.4g} {unit}", f"Chi² (reduced) = {r['chi2']:.4g}",
                      f"t½ (dissociation) = {np.log(2) / r['kd']:.4g} s",
                      "(± here = standard errors of the fit)"]
        else:
            lines.append(f"Channels fitted separately: {n}")
            lines.append(f"{'channel':<10} {'ka (1/Ms)':>11} {'kd (1/s)':>11} {'KD (nM)':>9} {'Rmax':>9} {'RMS':>9}")
            for ch, r in per.items():
                lines.append(f"{self.s.labels[ch].split(' ')[0]:<10} {r['ka']:>11.4g} {r['kd']:>11.4g} "
                             f"{r['KD'] * 1e9:>9.4g} {r['Rmax']:>9.4g} {r['rms']:>9.3g}")
            sem = {k: sd[k] / np.sqrt(n) for k in keys}
            lines += [f"Mean of {n} channels (± SD, SEM in brackets):",
                      f"ka  = {mean['ka']:.4g} ± {sd['ka']:.2g} ({sem['ka']:.2g}) 1/(M·s)",
                      f"kd  = {mean['kd']:.4g} ± {sd['kd']:.2g} ({sem['kd']:.2g}) 1/s",
                      f"KD  = {mean['KD']:.4g} ± {sd['KD']:.2g} ({sem['KD']:.2g}) M  "
                      f"({mean['KD'] * 1e9:.4g} ± {sd['KD'] * 1e9:.2g} nM)",
                      f"Rmax = {mean['Rmax']:.4g} ± {sd['Rmax']:.2g} ({sem['Rmax']:.2g}) {unit}",
                      f"t½ (dissociation, from mean kd) = {np.log(2) / mean['kd']:.4g} s"]
        if failed:
            lines += ["", "Not fitted:"] + failed
        self._kt_draw()
        lines += self.isotherm_text(unit)
        self.txt.setPlainText("\n".join(lines))

    # ------------------------------------------------------------------ export
    def _titration_tables(self):
        """Report as clean tables: list of (title, header, rows). Numbers stay numbers."""
        res, iso = self.kt_result, getattr(self, "kt_iso", None)
        sch = self.schedule()
        chans = self.kt_channels()
        name = self.sg.cmb_p1.currentText() if self.sg else ""
        unit = self.sg.scale_for(name)[1] if self.sg else ""
        lab = lambda c: self.s.labels[c].split(" ")[0]  # noqa: E731

        def num(v, nd=None):
            if v is None:
                return ""
            try:
                v = float(v)
            except (TypeError, ValueError):
                return v
            if not np.isfinite(v):
                return ""
            return round(v, nd) if nd is not None else float(f"{v:.6g}")

        out = [("Kinetic titration (single-cycle) report", ["Item", "Value"], [
            ["Source file", os.path.basename(self.s.m.path)],
            ["Exported", time.strftime("%Y-%m-%d %H:%M")],
            ["Parameter", name],
            ["Response unit", unit],
            ["Channels", ", ".join(lab(c) for c in chans)],
            ["Fit window (min)", f"{self.kt_start.value():g} – {self.kt_end.value():g}"],
            ["Model", "1:1 Langmuir, piecewise over the injections"
                      + (", bulk jump per injection" if self.kt_bulk.isChecked() else "")
                      + (", linear drift" if self.kt_drift.isChecked() else "")],
            ["Isotherm report window (s)", num(self.kt_rep.value())],
        ])]
        out.append(("Injections", ["#", "Start (min)", "End (min)", "Duration (s)", "Concentration (nM)"],
                    [[k + 1, num(a / 60, 3), num(b / 60, 3), num(b - a, 1), num(c * 1e9)]
                     for k, (a, b, c) in enumerate(sch)]))
        if res is not None:
            rows = []
            for ch, r in res["per"].items():
                e = r.get("errors", {})
                rows.append([lab(ch), num(r["ka"]), num(e.get("ka")), num(r["kd"]), num(e.get("kd")),
                             num(r["KD"] * 1e9), num(r["Rmax"]), num(e.get("Rmax")), num(r["rms"]),
                             num(np.log(2) / r["kd"] / 60)])
            n = len(res["per"])
            if n > 1:
                m, sd = res["mean"], res["sd"]
                rows.append(["Mean", num(m["ka"]), "", num(m["kd"]), "", num(m["KD"] * 1e9), num(m["Rmax"]), "",
                             num(m["rms"]), num(np.log(2) / m["kd"] / 60)])
                rows.append(["SD", num(sd["ka"]), "", num(sd["kd"]), "", num(sd["KD"] * 1e9), num(sd["Rmax"]), "",
                             num(sd["rms"]), ""])
                rows.append(["SEM", num(sd["ka"] / np.sqrt(n)), "", num(sd["kd"] / np.sqrt(n)), "",
                             num(sd["KD"] * 1e9 / np.sqrt(n)), num(sd["Rmax"] / np.sqrt(n)), "", "", ""])
            out.append(("Kinetic fit (SE = standard error of the fit)",
                        ["Channel", "ka (1/(M·s))", "ka SE", "kd (1/s)", "kd SE", "KD (nM)",
                         f"Rmax ({unit})", "Rmax SE", f"RMS residual ({unit})", "t½ dissociation (min)"], rows))
        if iso and iso["rows"]:
            e = "SD" if iso["n_ch"] > 1 else "SE"
            rows = []
            for r in iso["rows"]:
                rows.append([r["k"] + 1, num(r["conc"] * 1e9), r["n"], num(r["observed"]), num(r["observed_err"]),
                             num(100 * r["frac"], 1), num(r["Req"]), num(r["Req_err"])])
            hdr = ["#", "Concentration (nM)", "Channels", f"End of injection ({unit})", e,
                   "% of equilibrium", f"Req extrapolated ({unit})", e]
            if iso["n_ch"] > 1:
                cl = [lab(c) for c in res["per"]] if res is not None else []
                if all(len(r["values"]["Req"]) == len(cl) for r in iso["rows"]):
                    hdr += [f"Req {c}" for c in cl]
                    for row, r in zip(rows, iso["rows"]):
                        row += [num(v) for v in r["values"]["Req"]]
            out.append((f"Isotherm, one point per injection ({e} = "
                        + ("standard deviation between channels)" if e == "SD" else "standard error from the noise)"),
                        hdr, rows))
            fr = []
            names = {"Req": "Langmuir fit to Req", "observed": "Langmuir fit to end of injection"}
            for key, (KD, Rmax, st) in iso["fits"].items():
                und = st.get("undetermined")
                fr.append([names.get(key, key), "" if und else num(KD * 1e9), "" if und else num(st["KD_se"] * 1e9),
                           "" if und else num(Rmax), num(st["r2"], 4), "no saturation, KD not determined" if und else "ok"])
            if res is not None:
                fr.append(["Kinetic fit, KD = kd/ka", num(res["mean"]["KD"] * 1e9),
                           num(res["sd"]["KD"] * 1e9) if len(res["per"]) > 1 else "", num(res["mean"]["Rmax"]), "",
                           "mean ± SD of channels" if len(res["per"]) > 1 else "ok"])
            out.append(("Affinity", ["Method", "KD (nM)", "± (nM)", f"Rmax ({unit})", "R²", "Note"], fr))
        return out

    def _titration_trace(self):
        """Time (min) plus response, fit and residual per channel on one shared time axis."""
        res = self.kt_result
        tall = self.s.time_s
        idx_all, cols, hdr = None, [], []
        for ch in self.kt_channels():
            t, y, _, unit = self.kt_data(ch)
            lab = self.s.labels[ch].split(" ")[0]
            i = np.searchsorted(tall, t)
            idx_all = i if idx_all is None else np.union1d(idx_all, i)
            entry = [(f"{lab} response ({unit})", i, y)]
            r = res["per"].get(ch) if res is not None else None
            if r is not None and len(r["t"]) == len(t):
                entry += [(f"{lab} fit ({unit})", i, r["fit"]), (f"{lab} residual ({unit})", i, y - r["fit"])]
            cols += entry
        if idx_all is None:
            return [], []
        pos = {v: j for j, v in enumerate(idx_all)}
        data = [np.round(tall[idx_all] / 60, 5)]
        for h, i, v in cols:
            col = np.full(idx_all.size, np.nan)
            col[[pos[k] for k in i]] = v
            data.append(col)
            hdr.append(h)
        return ["Time (min)"] + hdr, data

    def export_titration(self):
        if self.s is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export kinetic titration", os.path.splitext(self.s.m.path)[0] + "_titration.xlsx",
            "Excel (*.xlsx);;CSV (*.csv)")
        if not fn:
            return
        tables = self._titration_tables()
        thdr, tcols = self._titration_trace()
        try:
            if fn.lower().endswith(".xlsx"):
                self._titration_xlsx(fn, tables, thdr, tcols)
                info(self, f"Saved {fn}\n\nSheets: Summary, Isotherm, Sensorgram")
            else:
                import csv
                with open(fn, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    for k, (title, hdr, rows) in enumerate(tables):
                        if k:
                            w.writerow([])
                        w.writerow([title])
                        w.writerow(hdr)
                        w.writerows(rows)
                tn = os.path.splitext(fn)[0] + "_sensorgram.csv"
                exporters.export_curves_csv(tn, tcols, thdr)
                info(self, f"Saved\n{fn}  (report and isotherm)\n{tn}  (sensorgram, fit and residuals)")
        except PermissionError:
            error(self, f"Could not write {fn}.\nIs it open in Excel?")

    @staticmethod
    def _titration_xlsx(fn, tables, thdr, tcols):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        bold, title_f = Font(bold=True, color="FFFFFF"), Font(bold=True, size=12)
        fill = PatternFill("solid", fgColor="3B5B85")
        band = PatternFill("solid", fgColor="EEF2F7")
        thin = Border(bottom=Side(style="thin", color="9AA8BA"))

        def put(ws, r, title, hdr, rows):
            ws.cell(row=r, column=1, value=title).font = title_f
            r += 1
            for j, h in enumerate(hdr, 1):
                c = ws.cell(row=r, column=j, value=h)
                c.font, c.fill = bold, fill
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.row_dimensions[r].height = 30
            for i, row in enumerate(rows):
                for j, v in enumerate(row, 1):
                    c = ws.cell(row=r + 1 + i, column=j, value=None if v == "" else v)
                    if isinstance(v, float):
                        c.number_format = "0.000E+00" if (v != 0 and (abs(v) < 1e-2 or abs(v) >= 1e5)) else "0.0###"
                    if i % 2:
                        c.fill = band
                    if str(row[0]) in ("Mean", "SD", "SEM"):
                        c.font = Font(bold=True)
                    c.border = thin
            return r + len(rows) + 2

        def widths(ws, first=16, other=14):
            for j in range(1, ws.max_column + 1):
                ws.column_dimensions[get_column_letter(j)].width = first if j == 1 else other

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        r = 1
        iso = [t for t in tables if t[0].startswith(("Isotherm", "Affinity"))]
        for t in tables:
            if t not in iso:
                r = put(ws, r, *t)
        widths(ws, 26, 15)
        ws.column_dimensions["B"].width = 34
        if iso:
            wi = wb.create_sheet("Isotherm")
            r = 1
            for t in iso:
                r = put(wi, r, *t)
            widths(wi, 30, 15)
        if thdr:
            wt = wb.create_sheet("Sensorgram")
            for j, h in enumerate(thdr, 1):
                c = wt.cell(row=1, column=j, value=h)
                c.font, c.fill = bold, fill
                c.alignment = Alignment(horizontal="center", wrap_text=True)
            wt.row_dimensions[1].height = 30
            for j, col in enumerate(tcols, 1):
                for i, v in enumerate(col, 2):
                    if np.isfinite(v):
                        wt.cell(row=i, column=j, value=float(v))
            wt.freeze_panes = "B2"
            widths(wt, 12, 16)
        wb.save(fn)
