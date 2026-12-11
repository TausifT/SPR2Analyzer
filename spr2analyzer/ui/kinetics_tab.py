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
from ..kinetics import (Curve, TITRATION_MODELS, UNIT_FACTORS, conc_to_molar, fit_global_11, fit_titration,
                        steady_state_affinity, titration_isotherm)

# extra parameters reported per titration model: (key, column label, scale)
MODEL_EXTRAS = {
    "1:1": [],
    "mt": [("km", "km (resp./(M·s))", 1.0)],
    "hill": [("n", "Hill n", 1.0)],
    "het": [("KD2", "KD site 2 (nM)", 1e9), ("Rmax1", "Rmax site 1", 1.0), ("Rmax2", "Rmax site 2", 1.0)],
    "opa": [("KD_ss", "KD from plateaus (nM)", 1e9), ("kd_diss", "kd from dissociation (1/s)", 1.0),
            ("kd_diss_upper", "kd upper limit (1/s)", 1.0)],
}


def kd_label(model):
    return "K½" if model == "hill" else "KD"
from .theme import Section, T, primary, pt, section_panel, series_pen, set_tone
from .common import FloatEdit, ch_color, make_plot, save_plot_image, info, error, plot_hint, ramp_colors

METHODS = ["Multi-cycle (separate injections)", "Kinetic titration (single-cycle)"]

# injections are coloured along a sequential, colour-blind-safe ramp (viridis 0-0.85), so the
# concentration order is visible; INJ_N steps before the ramp repeats
INJ_N = 8


def inj_color(k, alpha=None, n=None):
    n = max(2, n or INJ_N)
    c = QtGui.QColor(ramp_colors(n)[k % n])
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
        self.lbl_status = QtWidgets.QLabel("")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setVisible(False)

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
        self.kt_delay = FloatEdit(0, -600, 600, 1, 1, " s")
        self.kt_delay.setToolTip("Sensing delay: the time between the injection start in the table (or the INJ event) "
                                 "and the moment the sample reaches the sensor. It is added to every injection's start "
                                 "and end. The shaded injections on the graph move with it, so set it until each "
                                 "shaded block starts where the response starts to change.")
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
        fl2 = QtWidgets.QFormLayout()
        fl2.addRow("Sensing delay (offset)", self.kt_delay)
        self.s_ktinj.addLayout(fl2)

        self.kt_model = QtWidgets.QComboBox()
        for key, lab in TITRATION_MODELS.items():
            self.kt_model.addItem(lab, key)
        self.kt_model.setToolTip(
            "1:1 Langmuir: A + B ⇌ AB.\n"
            "1:1 + mass transport: binding limited by transport of analyte to the surface (adds km).\n"
            "Cooperative (Hill): rate ∝ Cⁿ, for responses that rise faster than the concentration "
            "(oligomers, avidity, cooperativity). Reports K½ and n.\n"
            "Heterogeneous ligand: two independent 1:1 sites with their own ka, kd and Rmax.\n"
            "One-phase association, each injection: every injection fitted on its own with "
            "Y = Y0 + (Plateau − Y0)(1 − e^(−kobs·t)), as in GraphPad Prism. ka and kd come from a straight "
            "line through kobs vs C, and KD also from a Langmuir fit to the plateaus.")
        self.kt_anchor = QtWidgets.QCheckBox("Start each injection at the measured response")
        self.kt_anchor.setChecked(True)
        self.kt_anchor.setToolTip("The model restarts from the measured response at every injection start and end, "
                                  "so each injection's fit starts where its data start. Untick for one continuous "
                                  "model curve through the whole titration.")
        self.kt_model.currentIndexChanged.connect(
            lambda *_: [w.setEnabled(self.kt_model.currentData() != "opa")
                        for w in (self.kt_anchor, self.kt_bulk, self.kt_drift)])
        self.kt_bulk = QtWidgets.QCheckBox("Fit bulk (RI) jump per injection")
        self.kt_bulk.setChecked(True)
        self.kt_drift = QtWidgets.QCheckBox("Fit linear baseline drift")
        self.kt_rep = FloatEdit(10, 1, 1e4, 0, 5, " s")
        self.kt_rep.setToolTip("Isotherm: average the response over this long at the end of each injection")
        self.kt_ka = FloatEdit(1e5, 1, 1e10, 0, 1000)
        self.kt_kd = FloatEdit(1e-3, 1e-7, 10, 6, 1e-4)
        self.kt_btn_fit = QtWidgets.QPushButton("Fit kinetic titration")
        self.kt_btn_exp = QtWidgets.QPushButton("Export data + fit…")
        self.kt_btn_curves = QtWidgets.QPushButton("Export individual curves…")
        self.kt_btn_curves.setToolTip("Cut the titration into one curve per injection (time from injection start), "
                                      "for every ticked channel, and save them for Excel, TraceDrawer or Scrubber")
        self.s_ktopts = Section("Fit options", "kt_opts")
        fo = self.s_ktopts.form()
        fo.addRow("Model", self.kt_model)
        fo.addRow(self.kt_anchor)
        fo.addRow(self.kt_bulk)
        fo.addRow(self.kt_drift)
        fo.addRow("Initial ka (1/Ms)", self.kt_ka)
        fo.addRow("Initial kd (1/s)", self.kt_kd)
        fo.addRow("Isotherm report window", self.kt_rep)
        gk = QtWidgets.QGridLayout()
        gk.addWidget(primary(self.kt_btn_fit), 0, 0)
        gk.addWidget(primary(self.kt_btn_exp), 0, 1)
        gk.addWidget(self.kt_btn_curves, 1, 0, 1, 2)
        self.s_ktopts.addLayout(gk)

        # ---------------------------------------------------------- results
        self.btn_copy = QtWidgets.QPushButton("Copy results")
        self.btn_img = QtWidgets.QPushButton("Image…")
        self.txt = QtWidgets.QTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMinimumHeight(170)
        s_r = Section("Results", "kin_results")
        s_r.addWidget(self.lbl_status)
        s_r.addWidget(self.txt)
        gr = QtWidgets.QHBoxLayout()
        gr.addWidget(self.btn_copy)
        gr.addWidget(self.btn_img)
        s_r.addLayout(gr)

        ctrl = section_panel(s_m, self.s_curves, self.s_mopts, self.s_ktdata, self.s_ktinj, self.s_ktopts, s_r)

        self.plot = make_plot("Time from injection start (s)", "Response")
        self.plot_aff = make_plot("Concentration (M)", "Response at report point", legend=False)
        self.plot_aff.getPlotItem().clean_tables = self.isotherm_csv_tables
        self.plot_aff.setLogMode(x=True, y=False)
        self.plot_res = make_plot("Time (min)", "Residual", legend=False)
        plot_hint(self.plot, "Fit runs on curves sent from Advanced Export")
        plot_hint(self.plot_aff, "Steady-state affinity appears here after a fit")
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
        self.kt_btn_curves.clicked.connect(self.export_curves_dialog)
        self.kt_chlist.itemChanged.connect(self._kt_preview)
        self.kt_rep.valueChanged.connect(lambda *a: self._kt_draw())
        for w in (self.kt_start, self.kt_end, self.kt_base, self.kt_delay):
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
        if not self.curves:
            plot_hint(self.plot, "Fit runs on curves sent from Advanced Export")
            return
        cols = ramp_colors(len(self.curves))
        order = np.argsort(np.argsort([c.conc for c in self.curves], kind="stable"))
        for k, c in enumerate(self.curves):
            if not c.include:
                continue
            self.plot.plot(c.t, c.y, pen=pg.mkPen(cols[order[k]], width=1.4), name=f"{fmt_molar(c.conc)}  ({c.name})")
        if self.result:
            for c, yf in self.result["fits"]:
                self.plot.plot(c.t, yf, pen=series_pen("fit"))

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
        cs = [c.conc for c in self.curves if c.include and c.conc > 0]
        if cs and not (min(cs) / 10 <= r["KD"] <= max(cs) * 10):
            self.lbl_status.setText(f"Fit done, but KD = {r['KD']:.3g} M is far outside the concentration range "
                                    f"({min(cs):.3g} to {max(cs):.3g} M): treat it with care.")
            set_tone(self.lbl_status, "warn")
        else:
            self.lbl_status.setText(f"Fit done: KD = {r['KD']:.3g} M, reduced chi² = {r['chi2']:.3g}")
            set_tone(self.lbl_status, "ok")
        self.lbl_status.setVisible(True)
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
            d = self.kt_delay.value()          # sample reaches the sensor this much later
            out.append((st + d, st + d + ln, conc_to_molar(c, unit)))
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
        if self.s is None or not self.s.has_sensorgram or self.sg is None:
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
                reg = pg.LinearRegionItem((a / 60, b / 60), movable=False, brush=pg.mkBrush(inj_color(k, 45, len(sch))))
                for ln in reg.lines:
                    ln.setPen(pg.mkPen(None))
                reg.setZValue(-20)
                pl.addItem(reg, ignoreBounds=True)
                ln = pg.InfiniteLine(a / 60, angle=90, pen=pg.mkPen(inj_color(k, None, len(sch)), width=1.5, style=QtCore.Qt.DashLine))
                if labelled:
                    pg.InfLineLabel(ln, f"{k + 1}: {fmt_molar(c)}", position=0.93, anchors=[(0, 0), (0, 0)],
                                    color=inj_color(k, None, len(sch)), fill=pg.mkBrush(255, 255, 255, 210))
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
                        self.plot.plot(t[m] / 60, y[m], pen=pg.mkPen(inj_color(k, None, len(sch)), width=1.6),
                                       name=f"inj {k + 1}: {fmt_molar(c)}")
            if res is not None and ch in res["per"]:
                r = res["per"][ch]
                self.plot.plot(r["t"] / 60, r["fit"], connect="finite", pen=series_pen("fit"),
                               name=f"{TITRATION_MODELS[r['model']]} fit" if ch == chans[0] else None)
                self.plot_res.plot(r["t"] / 60, r["y"] - r["fit"], connect="finite",
                                   pen=pg.mkPen(ch_color(ch), width=1) if multi else series_pen("resid"))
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
        self.kt_iso["curves"] = {"cc": cc}
        tag = f" (mean of {n_ch})" if n_ch > 1 else ""
        if n_ch > 1 and np.isfinite(oer).any():
            ok = np.isfinite(oer)
            p.addItem(pg.ErrorBarItem(x=np.log10(C[ok]), y=obs[ok], height=2 * oer[ok], beam=0.03,
                                      pen=pg.mkPen(T("muted"), width=1)))
        for k, r in enumerate(rows):
            p.plot([r["conc"]], [r["observed"]], pen=None, symbol="s", symbolSize=9, symbolBrush=None,
                   symbolPen=pg.mkPen(inj_color(r["k"], None, len(sch)), width=1.8),
                   name=f"end of injection{tag}" if k == 0 else None)
        res = self.kt_result
        if res is not None and np.isfinite(Req).any():
            ok = np.isfinite(Req)
            p.addItem(pg.ErrorBarItem(x=np.log10(C[ok]), y=Req[ok], height=2 * np.nan_to_num(Rer[ok]),
                                      beam=0.04, pen=pg.mkPen(T("muted"), width=1)))
            for k, r in enumerate(rows):
                if np.isfinite(r["Req"]):
                    p.plot([r["conc"]], [r["Req"]], pen=None, symbol="o", symbolSize=10, symbolBrush=inj_color(r["k"], None, len(sch)),
                           symbolPen=pg.mkPen(T("plot_fg"), width=0.8),
                           name=f"Req, extrapolated{tag}" if k == 0 else None)
            m = res["mean"]
            yy = res["eq"](cc) if "eq" in res else m["Rmax"] * cc / (cc + m["KD"])
            self.kt_iso["curves"][f"From kinetic fit, {TITRATION_MODELS[res.get('model', '1:1')]}"] = np.asarray(yy, float)
            p.plot(cc, yy, pen=pg.mkPen(T("muted"), width=1.1, style=QtCore.Qt.DashLine),
                   name=f"from kinetic fit{tag}: {kd_label(res.get('model', '1:1'))} {fmt_molar(m['KD'])}")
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
            self.kt_iso["curves"][label] = f(cc)
            p.plot(cc, f(cc), pen=(pg.mkPen(T("accent"), width=2.8) if key == "Req"
                                   else pg.mkPen(T("muted"), width=1.1, style=style)),
                   name=f"{label}: " + ("no saturation, KD not determined" if st["undetermined"]
                                        else f"KD {fmt_molar(KD)}"))
        vals = np.concatenate([(obs + np.nan_to_num(oer))[np.isfinite(obs)], (Req + np.nan_to_num(Rer))[np.isfinite(Req)]])
        if vals.size:
            lo, hi = min(0.0, float(np.nanmin(np.concatenate([obs, Req[np.isfinite(Req)] - np.nan_to_num(Rer[np.isfinite(Req)])])))), float(vals.max())
            span = (hi - lo) or 1.0
            p.setXRange(np.log10(cc[0]), np.log10(cc[-1]), padding=0)
            p.setYRange(lo - 0.05 * span, hi + 1.3 * span, padding=0)
        # per-channel Langmuir fits to Req, for the spread between replicate channels
        req_ch = {}
        chans = list(data)
        if n_ch > 1 and all(len(r["values"]["Req"]) == len(chans) for r in rows):
            for i, ch in enumerate(chans):
                v = np.array([r["values"]["Req"][i] for r in rows], float)
                ok = np.isfinite(v)
                if ok.sum() < 2:
                    continue
                try:
                    KD_i, Rm_i, _, st_i = steady_state_affinity(C[ok], v[ok], full=True)
                except Exception:  # noqa: BLE001
                    continue
                st_i["undetermined"] = KD_i > 10 * C[ok].max()
                req_ch[ch] = (KD_i, Rm_i, st_i)
        self.kt_iso["req_ch"] = req_ch
        fr = self.kt_iso["fits"].get("Req")
        if fr is not None:
            p.setTitle(f"KD from Req: {fmt_molar(fr[0])}" if not fr[2].get("undetermined")
                       else "KD from Req: not determined (no saturation)", size=f"{pt(9)}pt")
        else:
            p.setTitle(None)
        best = fr if (fr is not None and not fr[2].get("undetermined")) else None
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
                                            ka0=self.kt_ka.value(), kd0=self.kt_kd.value(),
                                            model=self.kt_model.currentData() or "1:1",
                                            anchor=self.kt_anchor.isChecked())
                except Exception as e:  # noqa: BLE001
                    failed.append(f"{self.s.labels[ch]}: {e}")
                QtWidgets.QApplication.processEvents()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not per:
            error(self, "Fit failed:\n" + "\n".join(failed))
            return
        model = next(iter(per.values()))["model"]
        mlabel = TITRATION_MODELS[model]
        K = kd_label(model)
        extras = MODEL_EXTRAS[model]
        keys = ("ka", "kd", "KD", "Rmax", "rms", "chi2") + tuple(k for k, _, _ in extras)
        mean, sd = {}, {}
        for key in keys:
            v = np.array([per[c][key] for c in per], float)
            mean[key] = float(v.mean())
            sd[key] = float(v.std(ddof=1)) if v.size > 1 else np.nan
        self.kt_result = {"per": per, "mean": mean, "sd": sd, "chans": list(per), "model": model,
                          "eq": lambda C: np.mean([r["eq"](C) for r in per.values()], axis=0)}
        n = len(per)
        concs = ", ".join(f"{c * 1e9:.3g}" for _, _, c in sch)
        ka_unit = "1/(Mⁿ·s)" if model == "hill" else "1/(M·s)"
        lines = [f"Kinetic titration (single-cycle) fit, model: {mlabel}",
                 f"Data: {name} ({unit})   injections: {len(sch)}, concentrations (nM): {concs}"]
        if n == 1:
            ch = next(iter(per))
            r = per[ch]
            e = r["errors"]

            def pm(key, fmt=".2g", scale=1.0):
                return f"  ± {e[key] * scale:{fmt}}" if key in e and np.isfinite(e[key]) else ""
            lines += [f"Channel: {self.s.labels[ch]}",
                      f"ka  = {r['ka']:.4g} {ka_unit}" + pm("ka"),
                      f"kd  = {r['kd']:.4g} 1/s" + pm("kd"),
                      f"{K}  = {r['KD']:.4g} M  ({r['KD'] * 1e9:.4g}" + pm("KD", ".2g", 1e9) + " nM)",
                      f"Rmax = {r['Rmax']:.4g} {unit}" + pm("Rmax")]
            if model == "hill":
                lines.append(f"Hill n = {r['n']:.3g}" + pm("n") + "   (n > 1: the response rises faster than C)")
            if model == "mt":
                lines.append(f"km = {r['km']:.4g} {unit}/(M·s)" + pm("km") +
                             f"   (transport limits binding when ka·Rmax/km = {r['ka'] * r['Rmax'] / r['km']:.3g} ≫ 1)")
            if model == "het":
                lines += [f"site 1: ka {r['ka']:.4g}, kd {r['kd']:.4g}, KD {r['KD'] * 1e9:.4g} nM, Rmax {r['Rmax1']:.4g}",
                          f"site 2: ka {r['ka2']:.4g}, kd {r['kd2']:.4g}, KD {r['KD2'] * 1e9:.4g} nM, Rmax {r['Rmax2']:.4g}"]
            if r["bulk"]:
                lines.append("bulk = " + ", ".join(f"{v:.3g}" for v in r["bulk"]))
            if self.kt_drift.isChecked():
                lines.append(f"drift = {r['drift'] * 60:.4g} {unit}/min")
            lines += [f"RMS residual = {r['rms']:.4g} {unit}", f"Chi² (reduced) = {r['chi2']:.4g}",
                      f"t½ (dissociation) = {np.log(2) / r['kd']:.4g} s",
                      "(± here = standard errors of the fit)"]
        else:
            lines.append(f"Channels fitted separately: {n}")
            ex_h = "".join(f" {lab_:>10.10}" for _, lab_, _ in extras)
            lines.append(f"{'channel':<10} {'ka':>11} {'kd (1/s)':>11} {K + ' (nM)':>9} {'Rmax':>9} {'RMS':>9}{ex_h}")
            for ch, r in per.items():
                ex_v = "".join(f" {r[k] * f:>10.4g}" for k, _, f in extras)
                lines.append(f"{self.s.labels[ch].split(' ')[0]:<10} {r['ka']:>11.4g} {r['kd']:>11.4g} "
                             f"{r['KD'] * 1e9:>9.4g} {r['Rmax']:>9.4g} {r['rms']:>9.3g}{ex_v}")
            sem = {k: sd[k] / np.sqrt(n) for k in keys}
            lines += [f"Mean of {n} channels (± SD, SEM in brackets):",
                      f"ka  = {mean['ka']:.4g} ± {sd['ka']:.2g} ({sem['ka']:.2g}) {ka_unit}",
                      f"kd  = {mean['kd']:.4g} ± {sd['kd']:.2g} ({sem['kd']:.2g}) 1/s",
                      f"{K}  = {mean['KD']:.4g} ± {sd['KD']:.2g} ({sem['KD']:.2g}) M  "
                      f"({mean['KD'] * 1e9:.4g} ± {sd['KD'] * 1e9:.2g} nM)",
                      f"Rmax = {mean['Rmax']:.4g} ± {sd['Rmax']:.2g} ({sem['Rmax']:.2g}) {unit}"]
            for k, lab_, f in extras:
                lines.append(f"{lab_} = {mean[k] * f:.4g} ± {sd[k] * f:.2g} ({sem[k] * f:.2g})")
            lines.append(f"t½ (dissociation, from mean kd) = {np.log(2) / mean['kd']:.4g} s")
        if model == "opa":
            lines.append("")
            lines.append("Each injection on its own: Y = Y0 + (Plateau − Y0)(1 − exp(−kobs·t)), t from injection start")
            lines.append(f"{'channel':<8} {'#':>2} {'conc':>9} {'kobs (1/s)':>11} {'± SE':>9} {'t½ (s)':>8} "
                         f"{'Y0':>9} {'Plateau':>9} {'Span':>9} {'RMS':>8}")
            for ch, r in per.items():
                for sg in r["segments"]:
                    lines.append(f"{self.s.labels[ch].split(' ')[0]:<8} {sg['k'] + 1:>2} {fmt_molar(sg['conc']):>9} "
                                 f"{sg['kobs']:>11.4g} {sg['kobs_se']:>9.2g} {sg['half_time']:>8.4g} "
                                 f"{sg['Y0']:>9.4g} {sg['plateau']:>9.4g} {sg['span']:>9.4g} {sg['rms']:>8.3g}")
            lines.append("ka and kd: weighted straight line kobs = ka·C + kd. KD from plateaus: Langmuir fit "
                         "Plateau = Rmax·C/(KD + C); Rmax is from that fit.")
            lines.append("Dissociation after the last injection: R = Y0·exp(−kd·t) towards the baseline "
                         "(first 10 s left out for the bulk jump)")
            for ch, r in per.items():
                d_ = r.get("diss")
                lab_ = self.s.labels[ch].split(" ")[0]
                if not d_:
                    lines.append(f"{lab_}: too little data after the last injection (extend End)")
                elif d_["measurable"]:
                    lines.append(f"{lab_}: kd = {d_['kd']:.4g} ± {d_['kd_se']:.2g} 1/s, t½ = {d_['half_time']:.4g} s, "
                                 f"over {d_['length'] / 60:.1f} min, decay {d_['drop']:.3g} {unit}")
                else:
                    lines.append(f"{lab_}: no measurable decay in {d_['length'] / 60:.1f} min "
                                 f"(fitted decay {d_['drop']:.2g} {unit}, noise {d_['rms']:.2g}): "
                                 f"kd < {d_['kd_upper']:.2g} 1/s")
        elif not all(r.get("anchored") for r in per.values()):
            lines.append("The model runs continuously through the titration (not restarted at each injection).")
        for w_ in dict.fromkeys(w_ for r in per.values() for w_ in r.get("warnings", [])
                                if not w_.startswith("Dissociation:")):
            lines.append("Warning: " + w_)
        if model == "opa" and all(r.get("diss") and not r["diss"]["measurable"] for r in per.values()):
            ul = max(r["diss"]["kd_upper"] for r in per.values())
            ka_m = mean["ka"]
            lines.append(f"Warning: nothing measurably dissociates, so kd < {ul:.2g} 1/s "
                         f"(t½ > {np.log(2) / ul / 3600:.3g} h)" +
                         (f" and KD = kd/ka < {ul / ka_m * 1e9:.3g} nM" if ka_m > 0 else "") +
                         ". A longer dissociation is needed to measure kd.")
        stuck = sorted({p_ for r in per.values() for p_ in r.get("at_limit", [])})
        if "kd" in stuck:
            lines.append(f"Warning: kd ran to its lower limit (1e-7 1/s) on at least one channel. There is too little "
                         f"dissociation in the data to measure kd, so {K} is not determined (it is an upper limit).")
        if "ka" in stuck:
            lines.append("Warning: ka ran to a limit of its range on at least one channel; the fit is not reliable.")
        if model == "1:1":
            lines.append("If the fit misses the shape (e.g. near-straight segments while the data curve), try another "
                         "model: the 1:1 rate can only grow in proportion to the concentration.")
        if failed:
            lines += ["", "Not fitted:"] + failed
        self._kt_draw()
        lines[2:2] = self.req_headline(unit)
        lines += self.isotherm_text(unit)
        self.txt.setPlainText("\n".join(lines))

    def req_headline(self, unit):
        """The affinity from the Langmuir fit to Req, shown first in the results."""
        iso = getattr(self, "kt_iso", None)
        out = ["", "AFFINITY: Langmuir fit to Req (equilibrium response per injection)"]
        if not iso or "Req" not in iso["fits"]:
            return out + ["  not available: fewer than 2 injections with a Req", ""]
        KD, Rmax, st = iso["fits"]["Req"]
        n_pts = st.get("n", 0)
        if st.get("undetermined"):
            out.append(f"  KD not determined: Req still rises almost linearly at the top concentration "
                       f"(fitted KD > 10× highest concentration). {n_pts} points.")
        else:
            out.append(f"  KD   = {KD * 1e9:.4g} ± {st['KD_se'] * 1e9:.2g} nM   ({KD:.3e} M)")
            out.append(f"  Rmax = {Rmax:.4g} ± {st['Rmax_se']:.2g} {unit}    R² = {st['r2']:.3f}    {n_pts} points"
                       + (f", fitted to the mean of {iso['n_ch']} channels" if iso["n_ch"] > 1 else ""))
        rc = iso.get("req_ch") or {}
        if rc:
            parts = [f"{self.s.labels[c].split(' ')[0]} " +
                     ("not determined" if v[2].get("undetermined") else f"{v[0] * 1e9:.4g} nM") for c, v in rc.items()]
            out.append("  Per channel: " + ", ".join(parts))
            kds = np.array([v[0] for v in rc.values() if not v[2].get("undetermined")])
            if kds.size > 1:
                out.append(f"  Mean of channel fits: KD = {kds.mean() * 1e9:.4g} ± {kds.std(ddof=1) * 1e9:.2g} nM (SD), "
                           f"SEM {kds.std(ddof=1) / np.sqrt(kds.size) * 1e9:.2g} nM")
        fr = [r["frac"] for r in iso["rows"] if np.isfinite(r["frac"])]
        if fr and min(fr) < 0.5:
            low = [str(r["k"] + 1) for r in iso["rows"] if np.isfinite(r["frac"]) and r["frac"] < 0.5]
            out.append(f"  Injection(s) {', '.join(low)} reached under 50% of equilibrium, so their Req is a long "
                       "extrapolation (see the isotherm table below).")
        return out + [""]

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
            ["Model", TITRATION_MODELS.get(res["model"] if res else self.kt_model.currentData(), "1:1 Langmuir")
                      + ", piecewise over the injections"
                      + (", bulk jump per injection" if self.kt_bulk.isChecked() else "")
                      + (", linear drift" if self.kt_drift.isChecked() else "")],
            ["Isotherm report window (s)", num(self.kt_rep.value())],
            ["Sensing delay added to injection times (s)", num(self.kt_delay.value())],
            ["KD, Langmuir fit to Req (nM)", (lambda f_: "" if f_ is None else
                                              ("not determined" if f_[2].get("undetermined")
                                               else f"{f_[0] * 1e9:.4g} ± {f_[2]['KD_se'] * 1e9:.2g}"))(
                (iso or {}).get("fits", {}).get("Req"))],
        ])]
        out.append(("Injections", ["#", "Start at sensor (min)", "End at sensor (min)", "Duration (s)", "Concentration (nM)"],
                    [[k + 1, num(a / 60, 3), num(b / 60, 3), num(b - a, 1), num(c * 1e9)]
                     for k, (a, b, c) in enumerate(sch)]))
        if res is not None:
            model = res.get("model", "1:1")
            K = kd_label(model)
            extras = MODEL_EXTRAS[model]
            rows = []
            for ch, r in res["per"].items():
                e = r.get("errors", {})
                rows.append([lab(ch), num(r["ka"]), num(e.get("ka")), num(r["kd"]), num(e.get("kd")),
                             num(r["KD"] * 1e9), num(e.get("KD", np.nan) * 1e9), num(r["Rmax"]), num(e.get("Rmax")),
                             num(r["rms"]), num(np.log(2) / r["kd"] / 60)] + [num(r[k] * f) for k, _, f in extras])
            n = len(res["per"])
            if n > 1:
                m, sd = res["mean"], res["sd"]
                rows.append(["Mean", num(m["ka"]), "", num(m["kd"]), "", num(m["KD"] * 1e9), "", num(m["Rmax"]), "",
                             num(m["rms"]), num(np.log(2) / m["kd"] / 60)] + [num(m[k] * f) for k, _, f in extras])
                rows.append(["SD", num(sd["ka"]), "", num(sd["kd"]), "", num(sd["KD"] * 1e9), "", num(sd["Rmax"]), "",
                             num(sd["rms"]), ""] + [num(sd[k] * f) for k, _, f in extras])
                rows.append(["SEM", num(sd["ka"] / np.sqrt(n)), "", num(sd["kd"] / np.sqrt(n)), "",
                             num(sd["KD"] * 1e9 / np.sqrt(n)), "", num(sd["Rmax"] / np.sqrt(n)), "", "", ""]
                            + [num(sd[k] * f / np.sqrt(n)) for k, _, f in extras])
            out.append((f"Kinetic fit, {TITRATION_MODELS[model]} (SE = standard error of the fit)",
                        ["Channel", "ka (1/(Mⁿ·s))" if model == "hill" else "ka (1/(M·s))", "ka SE", "kd (1/s)",
                         "kd SE", f"{K} (nM)", f"{K} SE (nM)", f"Rmax ({unit})", "Rmax SE",
                         f"RMS residual ({unit})", "t½ dissociation (min)"] + [lab_ for _, lab_, _ in extras], rows))
        if res is not None and res.get("model") == "opa":
            rows = []
            for ch, r in res["per"].items():
                for sg in r["segments"]:
                    rows.append([lab(ch), sg["k"] + 1, num(sg["conc"] * 1e9), num(sg["kobs"]), num(sg["kobs_se"]),
                                 num(sg["half_time"]), num(sg["Y0"]), num(sg["plateau"]), num(sg["plateau_se"]),
                                 num(sg["span"]), num(sg["rms"])])
            out.append(("One-phase association per injection: Y = Y0 + (Plateau − Y0)(1 − exp(−kobs·t))",
                        ["Channel", "#", "Concentration (nM)", "kobs (1/s)", "kobs SE", "t½ (s)", f"Y0 ({unit})",
                         f"Plateau ({unit})", "Plateau SE", f"Span ({unit})", f"RMS ({unit})"], rows))
        if iso and iso["rows"]:
            aff_at = len(out)          # the Affinity table goes before the isotherm table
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
            names = {"Req": "Langmuir fit to Req (main result)", "observed": "Langmuir fit to end of injection"}
            for key in ("Req", "observed"):
                if key not in iso["fits"]:
                    continue
                KD, Rmax, st = iso["fits"][key]
                und = st.get("undetermined")
                fr.append([names[key], "" if und else num(KD * 1e9), "" if und else num(st["KD_se"] * 1e9),
                           "" if und else num(Rmax), num(st["r2"], 4), "no saturation, KD not determined" if und else "ok"])
                if key == "Req":
                    for c, (KDc, Rc, stc) in (iso.get("req_ch") or {}).items():
                        u = stc.get("undetermined")
                        fr.append([f"  Req fit, {lab(c)} only", "" if u else num(KDc * 1e9),
                                   "" if u else num(stc["KD_se"] * 1e9), "" if u else num(Rc), num(stc["r2"], 4),
                                   "no saturation" if u else "ok"])
            if res is not None:
                fr.append([f"Kinetic fit ({TITRATION_MODELS[res.get('model', '1:1')]})", num(res["mean"]["KD"] * 1e9),
                           num(res["sd"]["KD"] * 1e9) if len(res["per"]) > 1 else "", num(res["mean"]["Rmax"]), "",
                           "mean ± SD of channels" if len(res["per"]) > 1 else "ok"])
            out.insert(aff_at, ("Affinity", ["Method", "KD (nM)", "± (nM)", f"Rmax ({unit})", "R²", "Note"], fr))
        return out

    def isotherm_csv_tables(self):
        """Clean CSV for the isotherm graph's right-click Export: affinity results, the points,
        and the fitted curves on one concentration column."""
        iso = getattr(self, "kt_iso", None)
        if not iso or not iso.get("rows"):
            return None
        out = [t for t in self._titration_tables() if t[0].startswith(("Affinity", "Isotherm"))]
        cur = iso.get("curves") or {}
        if len(cur) > 1:
            cc = cur["cc"]
            idx = np.unique(np.linspace(0, cc.size - 1, 61).round().astype(int))
            names = [k for k in cur if k != "cc"]
            unit = self.sg.scale_for(self.sg.cmb_p1.currentText())[1] if self.sg else ""
            out.append(("Fitted curves", ["Concentration (nM)"] + [f"{n} ({unit})" for n in names],
                        [[float(cc[i] * 1e9)] + [float(cur[n][i]) for n in names] for i in idx]))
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

    def titration_curves(self, zero=True, include_fit=True):
        """One curve per injection and channel: from the injection start to the next injection
        (the last one runs to the end of the window, so it includes the dissociation).
        Time is in seconds from the injection start. zero=True starts each curve at 0."""
        if self.s is None:
            return []
        sch = self.schedule()
        res = self.kt_result
        out = []
        for ch in self.kt_channels():
            t, y, name, unit = self.kt_data(ch)
            if not t.size:
                continue
            lab = self.s.labels[ch].split(" ")[0]
            r = res["per"].get(ch) if res is not None else None
            fit = r["fit"] if (r is not None and len(r["t"]) == len(t)) else None
            for k, (a, b, c) in enumerate(sch):
                stop = sch[k + 1][0] if k + 1 < len(sch) else t[-1] + 1e-9
                m = (t >= a) & (t < stop)
                if m.sum() < 3:
                    continue
                tt, yy = t[m] - a, y[m].copy()
                ff = fit[m].copy() if (fit is not None and include_fit) else None
                y0 = float(np.mean(yy[:3])) if zero else 0.0
                if ff is not None and zero:
                    ff = ff - y0
                out.append(dict(name=f"{lab} {k + 1} {fmt_molar(c)}", ch=ch, channel=lab, k=k + 1, conc=c,
                                t=tt, y=yy - y0, fit=ff, t_inj_start=0.0, t_inj_end=b - a, unit=unit,
                                start_min=a / 60))
        return out

    def export_curves_dialog(self):
        if self.s is None:
            return
        if not self.schedule():
            info(self, "Add the injections first (Fill from INJ events, or Add).")
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Export individual curves")
        fl = QtWidgets.QFormLayout(dlg)
        cmb = QtWidgets.QComboBox()
        cmb.addItems(["Excel (.xlsx)", "CSV (.csv)", "TraceDrawer text (.txt)", "Scrubber2 text (.txt)"])
        cb_zero = QtWidgets.QCheckBox("Start each curve at zero")
        cb_zero.setChecked(True)
        cb_zero.setToolTip("Subtract each curve's response at its injection start, so the curves overlay")
        cb_fit = QtWidgets.QCheckBox("Include the fitted curves (Excel and CSV)")
        cb_fit.setChecked(self.kt_result is not None)
        cb_fit.setEnabled(self.kt_result is not None)
        n_ch = len(self.kt_channels())
        lbl = QtWidgets.QLabel(f"{len(self.schedule())} injections × {n_ch} channel{'s' if n_ch > 1 else ''}. "
                               "Each curve runs from its injection start to the next injection; the last one "
                               "includes the dissociation.")
        lbl.setWordWrap(True)
        fl.addRow(lbl)
        fl.addRow("Format", cmb)
        fl.addRow(cb_zero)
        fl.addRow(cb_fit)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        fl.addRow(bb)
        if not dlg.exec():
            return
        self.export_curves(cmb.currentIndex(), cb_zero.isChecked(), cb_fit.isChecked())

    def export_curves(self, fmt=0, zero=True, include_fit=True, fn=None):
        curves = self.titration_curves(zero, include_fit)
        if not curves:
            info(self, "No data in the titration window.")
            return
        ext, flt = [(".xlsx", "Excel (*.xlsx)"), (".csv", "CSV (*.csv)"), (".txt", "TraceDrawer text (*.txt)"),
                    (".txt", "Scrubber2 text (*.txt)")][fmt]
        if fn is None:
            sug = os.path.splitext(self.s.m.path)[0] + ("_curves_scrubber" if fmt == 3 else
                                                        "_curves_tracedrawer" if fmt == 2 else "_curves") + ext
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export individual curves", sug, flt)
            if not fn:
                return
        unit = curves[0]["unit"]
        try:
            if fmt == 2:
                exporters.export_tracedrawer_txt(fn, curves, unit)
            elif fmt == 3:
                exporters.export_scrubber(fn, curves, f"Response ({unit})")
            else:
                hdr, cols = [], []
                for c in curves:
                    hdr += [f"{c['name']} time (s)", f"{c['name']} response ({unit})"]
                    cols += [np.round(c["t"], 3), c["y"]]
                    if c["fit"] is not None:
                        hdr.append(f"{c['name']} fit ({unit})")
                        cols.append(c["fit"])
                if fmt == 1:
                    exporters.export_curves_csv(fn, cols, hdr)
                else:
                    info_rows = [["Curve", "Channel", "Injection", "Concentration (nM)", "Injection start (min)",
                                  "Contact time (s)", "Curve length (s)", "Zeroed at start"]]
                    for c in curves:
                        info_rows.append([c["name"], c["channel"], c["k"], float(c["conc"] * 1e9),
                                          round(c["start_min"], 3), round(c["t_inj_end"], 1),
                                          round(float(c["t"][-1]), 1), "yes" if zero else "no"])
                    self._curves_xlsx(fn, info_rows, hdr, cols)
        except PermissionError:
            error(self, f"Could not write {fn}.\nIs it open in another program?")
            return
        info(self, f"Saved {len(curves)} curves to\n{fn}")

    @staticmethod
    def _curves_xlsx(fn, info_rows, hdr, cols):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        wb = Workbook()
        ws = wb.active
        ws.title = "Curves"
        head_font, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="3B5B85")
        for j, h in enumerate(hdr, 1):
            c = ws.cell(row=1, column=j, value=h)
            c.font, c.fill = head_font, fill
            c.alignment = Alignment(horizontal="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = 14
        ws.row_dimensions[1].height = 45
        for j, col in enumerate(cols, 1):
            for i, v in enumerate(col, 2):
                if v is not None and np.isfinite(v):
                    ws.cell(row=i, column=j, value=float(v))
        ws.freeze_panes = "A2"
        wi = wb.create_sheet("Curve list")
        for i, row in enumerate(info_rows, 1):
            for j, v in enumerate(row, 1):
                c = wi.cell(row=i, column=j, value=v)
                if i == 1:
                    c.font, c.fill = head_font, fill
        for j in range(1, len(info_rows[0]) + 1):
            wi.column_dimensions[get_column_letter(j)].width = 18
        wb.save(fn)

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
