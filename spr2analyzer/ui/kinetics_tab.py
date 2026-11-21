"""Kinetics / affinity analysis (TraceDrawer-style).

Two methods:
* Multi-cycle  - separate injections (one concentration each, regenerated between), sent from
                 Advanced Export, fitted globally with a 1:1 model + steady-state affinity.
* Kinetic titration (single-cycle) - increasing concentrations injected one after another
                 without regeneration, then one dissociation; fitted piecewise with a 1:1 model.
"""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import exporters
from ..kinetics import (Curve, UNIT_FACTORS, conc_to_molar, fit_global_11, fit_titration,
                        steady_state_affinity)
from .theme import Section, T, primary, pt, section_panel
from .common import FloatEdit, ch_color, make_plot, save_plot_image, info, error

METHODS = ["Multi-cycle (separate injections)", "Kinetic titration (single-cycle)"]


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
        self.kt_ch = QtWidgets.QComboBox()
        self.kt_start = FloatEdit(0, -1e6, 1e6, 2, 1, " min")
        self.kt_end = FloatEdit(0, -1e6, 1e6, 2, 1, " min")
        self.kt_btn_view = QtWidgets.QPushButton("Use Sensorgram view range")
        self.kt_base = FloatEdit(60, 0, 1e5, 0, 10, " s")
        self.kt_base.setToolTip("Baseline window before the first injection; its mean is set to zero")
        self.kt_src = QtWidgets.QLabel("")
        self.kt_src.setObjectName("Hint")
        self.kt_src.setWordWrap(True)
        self.s_ktdata = Section("Titration data", "kt_data")
        fd = self.s_ktdata.form()
        fd.addRow("Channel", self.kt_ch)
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
        for w in (self.kt_ch,):
            w.currentIndexChanged.connect(self._kt_preview)
        for w in (self.kt_start, self.kt_end, self.kt_base):
            w.valueChanged.connect(self._kt_preview)
        self.kt_tbl.itemChanged.connect(self._kt_preview)
        self._method_changed()

    # ------------------------------------------------------------ session
    def set_session(self, s):
        self.s = s
        self.kt_ch.blockSignals(True)
        self.kt_ch.clear()
        self.kt_ch.addItems(s.labels)
        self.kt_ch.blockSignals(False)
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
        self.plot_aff.setVisible(not kt)
        self.plot_res.setVisible(kt)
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
        ch = (self.sg.visible_channels() or [0])[0]
        self.kt_ch.setCurrentIndex(ch)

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

    def kt_data(self):
        """(t_s, y) for the titration window, baseline set to zero before the first injection."""
        s = self.s
        ch = max(0, self.kt_ch.currentIndex())
        name = self.sg.cmb_p1.currentText() if self.sg else "PeakMinAngle"
        _, y = self.sg.processed(name, ch, apply_offset=False)
        t = s.time_s
        a, b = self.kt_start.value() * 60, self.kt_end.value() * 60
        m = (t >= a) & (t <= b) & np.isfinite(y)
        t, y = t[m], np.asarray(y, float)[m]
        sch = self.schedule()
        if sch and t.size:
            t0 = sch[0][0]
            bm = (t >= t0 - self.kt_base.value()) & (t < t0)
            if bm.any():
                y = y - np.nanmean(y[bm])
        unit = self.sg.scale_for(name)[1] if self.sg else ""
        self.kt_src.setText(f"Data: {name} ({unit}) of {self.s.labels[ch]}, with the Sensorgram's reference, "
                            f"smoothing, spike removal and scaling.")
        return t, y, name, unit

    def _kt_preview(self, *a):
        if self.cmb_method.currentIndex() != 1:
            return
        self.kt_result = None
        self._kt_draw()

    def _kt_draw(self):
        self.plot.clear()
        self.plot_res.clear()
        if self.s is None or not self.s.params or self.sg is None:
            return
        self.plot.addLegend(offset=(-10, 10), labelTextSize=pt(9))
        t, y, name, unit = self.kt_data()
        ch = max(0, self.kt_ch.currentIndex())
        self.plot.setLabel("left", f"Δ {name} ({unit})")
        for k, (a, b, c) in enumerate(self.schedule()):
            reg = pg.LinearRegionItem((a / 60, b / 60), movable=False,
                                      brush=pg.mkBrush(QtGui.QColor(T("accent")).lighter(100)))
            br = QtGui.QColor(T("accent"))
            br.setAlpha(35)
            reg.setBrush(pg.mkBrush(br))
            for ln in reg.lines:
                ln.setPen(pg.mkPen(None))
            self.plot.addItem(reg, ignoreBounds=True)
            lab = pg.TextItem(f"{c * 1e9:.3g} nM", color=T("muted"), anchor=(0, 0))
            lab.setPos(a / 60, 0)
            self.plot.addItem(lab, ignoreBounds=True)
        self.plot.plot(t / 60, y, pen=pg.mkPen(ch_color(ch), width=1.4), name="data")
        if self.kt_result is not None:
            r = self.kt_result
            self.plot.plot(r["t"] / 60, r["fit"], pen=pg.mkPen(T("plot_fg"), width=1.8, style=QtCore.Qt.DashLine),
                           name="1:1 fit")
            self.plot_res.plot(r["t"] / 60, r["y"] - r["fit"], pen=pg.mkPen(ch_color(1), width=1))
            self.plot_res.addItem(pg.InfiniteLine(0, angle=0, pen=pg.mkPen(T("axis"))))

    def fit_titration(self):
        if self.s is None:
            return
        sch = self.schedule()
        if not sch:
            info(self, "Add the injections first (Fill from INJ events, or Add).")
            return
        t, y, name, unit = self.kt_data()
        if t.size < 10:
            error(self, "Too few points in the Start–End range.")
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            r = fit_titration(t, y, sch, fit_bulk=self.kt_bulk.isChecked(), fit_drift=self.kt_drift.isChecked(),
                              ka0=self.kt_ka.value(), kd0=self.kt_kd.value())
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            error(self, f"Fit failed: {e}")
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.kt_result = r
        e = r["errors"]
        concs = ", ".join(f"{c * 1e9:.3g}" for _, _, c in sch)
        lines = ["1:1 kinetic titration (single-cycle) fit",
                 f"Channel: {self.s.labels[max(0, self.kt_ch.currentIndex())]}   data: {name} ({unit})",
                 f"Injections: {len(sch)}  concentrations (nM): {concs}",
                 f"ka  = {r['ka']:.4g} 1/(M·s)" + (f"  ± {e['ka']:.2g}" if "ka" in e else ""),
                 f"kd  = {r['kd']:.4g} 1/s" + (f"  ± {e['kd']:.2g}" if "kd" in e else ""),
                 f"KD  = {r['KD']:.4g} M  ({r['KD'] * 1e9:.4g} nM)",
                 f"Rmax = {r['Rmax']:.4g} {unit}" + (f"  ± {e['Rmax']:.2g}" if "Rmax" in e else "")]
        if r["bulk"]:
            lines.append("bulk = " + ", ".join(f"{v:.3g}" for v in r["bulk"]))
        if self.kt_drift.isChecked():
            lines.append(f"drift = {r['drift'] * 60:.4g} {unit}/min")
        lines += [f"RMS residual = {r['rms']:.4g} {unit}", f"Chi² (reduced) = {r['chi2']:.4g}",
                  f"t½ (dissociation) = {np.log(2) / r['kd']:.4g} s"]
        self.txt.setPlainText("\n".join(lines))
        self._kt_draw()

    def export_titration(self):
        if self.s is None:
            return
        t, y, name, unit = self.kt_data()
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export kinetic titration", os.path.splitext(self.s.m.path)[0] + "_titration.csv",
            "CSV (*.csv);;Excel (*.xlsx)")
        if not fn:
            return
        hdr = ["Time (s)", f"Response ({unit})"]
        cols = [t, y]
        if self.kt_result is not None and len(self.kt_result["t"]) == len(t):
            hdr += ["Fit", "Residual"]
            cols += [self.kt_result["fit"], y - self.kt_result["fit"]]
        meta = [f"Source: {self.s.m.path}"] + [f"Injection {k + 1}: start {a:.1f} s, end {b:.1f} s, C = {c:.4g} M"
                                              for k, (a, b, c) in enumerate(self.schedule())]
        meta += self.txt.toPlainText().splitlines()
        if fn.lower().endswith(".xlsx"):
            exporters.export_xlsx(fn, {"Titration": (hdr, cols, meta)})
        else:
            exporters.export_curves_csv(fn, cols, hdr, meta)
        info(self, f"Saved {fn}")
