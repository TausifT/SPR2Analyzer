"""Layer solver: Fresnel multilayer fitting of measured SPR curves (thickness / refractive index)."""
from __future__ import annotations

import json
import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..fresnel import (Layer, LayerModel, MATERIALS, default_gold_model, fit_model, material_nk,
                       model_curve)
from .theme import Section, primary, danger, section_panel, series_pen
from .common import FloatEdit, make_plot, save_plot_image, info, error, ch_color, plot_hint

COLS = ["Layer", "n", "k", "d (nm)", "fit n", "fit k", "fit d"]


class LayerTab(QtWidgets.QWidget):
    def __init__(self, curves_tab, parent=None):
        super().__init__(parent)
        self.ct = curves_tab
        self.s = None
        self.model = None
        self.track = None

        self.cmb_ch = QtWidgets.QComboBox()
        self.sp_scan = QtWidgets.QSpinBox()
        self.sp_scan.setRange(-1, 0)
        self.sp_scan.setSpecialValueText("Init scan")
        self.btn_from_sel = QtWidgets.QPushButton("Use scan selected in SPR Curves")
        self.lbl_wl = QtWidgets.QLabel("")

        self.tbl = QtWidgets.QTableWidget(0, len(COLS))
        self.tbl.setHorizontalHeaderLabels(COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.btn_add = QtWidgets.QPushButton("Insert layer")
        self.btn_del = QtWidgets.QPushButton("Remove layer")
        self.cmb_mat = QtWidgets.QComboBox()
        self.cmb_mat.addItems(["(fill n,k from material…)"] + list(MATERIALS))
        self.cmb_preset = QtWidgets.QComboBox()
        self.cmb_preset.addItems(["Gold sensor in water", "Gold sensor in PBS", "Gold sensor in air",
                                  "Gold + adlayer in PBS"])
        self.btn_preset = QtWidgets.QPushButton("Load preset")

        self.cb_off = QtWidgets.QCheckBox("Fit angle offset")
        self.cb_off.setChecked(True)
        self.cb_scale = QtWidgets.QCheckBox("Fit intensity scale")
        self.cb_scale.setChecked(True)
        self.cb_bg = QtWidgets.QCheckBox("Fit background")
        self.sp_off = FloatEdit(0, -5, 5, 4, 0.01, " °")
        self.sp_scale = FloatEdit(1, 0.1, 3, 4, 0.01)
        self.sp_bg = FloatEdit(0, -1, 1, 4, 0.01)

        self.btn_sim = QtWidgets.QPushButton("Simulate")
        self.btn_fit = QtWidgets.QPushButton("Fit")
        self.btn_save = QtWidgets.QPushButton("Save model…")
        self.btn_load = QtWidgets.QPushButton("Load model…")
        self.btn_img = QtWidgets.QPushButton("Image…")
        self.txt = QtWidgets.QTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMaximumHeight(160)

        self.sp_step = QtWidgets.QSpinBox()
        self.sp_step.setRange(1, 10000)
        self.sp_step.setValue(50)
        self.sp_step.setPrefix("every ")
        self.sp_step.setSuffix(" scans")
        self.btn_track = QtWidgets.QPushButton("Fit over time")
        self.btn_track.setToolTip("Re-fit the free parameters for every Nth scan and plot them vs time")

        self.plot = make_plot("Angle (deg)", "Reflectance")
        self.region = pg.LinearRegionItem(brush=pg.mkBrush(255, 200, 0, 40))
        self.plot.addItem(self.region, ignoreBounds=True)
        self.plot_res = make_plot("Angle (deg)", "Residual", legend=False)
        plot_hint(self.plot_res, "Residuals appear after Fit")
        self.plot_res.setXLink(self.plot)
        self.plot_track = make_plot("Time (min)", "Fitted value")
        self.plot_track.setVisible(False)

        s_data = Section("Data", "ls_data")
        f = s_data.form()
        f.addRow("Channel", self.cmb_ch)
        f.addRow("Scan", self.sp_scan)
        f.addRow(self.btn_from_sel)
        f.addRow("λ / prism", self.lbl_wl)
        s_stack = Section("Layer stack", "ls_stack")
        pr = QtWidgets.QHBoxLayout()
        pr.addWidget(self.cmb_preset, 1)
        pr.addWidget(self.btn_preset)
        s_stack.addLayout(pr)
        hint = QtWidgets.QLabel("Top row = prism, bottom row = bulk medium")
        hint.setObjectName("Hint")
        s_stack.addWidget(hint)
        self.tbl.setMinimumHeight(170)
        s_stack.addWidget(self.tbl, 1)
        lb = QtWidgets.QHBoxLayout()
        lb.addWidget(self.btn_add)
        lb.addWidget(danger(self.btn_del))
        lb.addWidget(self.cmb_mat, 1)
        s_stack.addLayout(lb)
        s_opt = Section("Fit options", "ls_opts")
        g = QtWidgets.QGridLayout()
        g.addWidget(self.cb_off, 0, 0)
        g.addWidget(self.sp_off, 0, 1)
        g.addWidget(self.cb_scale, 1, 0)
        g.addWidget(self.sp_scale, 1, 1)
        g.addWidget(self.cb_bg, 2, 0)
        g.addWidget(self.sp_bg, 2, 1)
        s_opt.addLayout(g)
        s_run = Section("Run", "ls_run")
        bb = QtWidgets.QGridLayout()
        bb.addWidget(self.btn_sim, 0, 0)
        bb.addWidget(primary(self.btn_fit), 0, 1)
        bb.addWidget(self.btn_save, 1, 0)
        bb.addWidget(self.btn_load, 1, 1)
        bb.addWidget(self.btn_img, 2, 0)
        s_run.addLayout(bb)
        s_trk = Section("Fit over time", "ls_track", expanded=False)
        tr = QtWidgets.QHBoxLayout()
        tr.addWidget(self.sp_step, 1)
        tr.addWidget(self.btn_track)
        s_trk.addLayout(tr)
        s_res = Section("Results", "ls_results")
        self.txt.setMinimumHeight(130)
        s_res.addWidget(self.txt)
        ctrl = section_panel(s_data, s_stack, s_opt, s_run, s_trk, s_res)

        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        vs.addWidget(self.plot)
        vs.addWidget(self.plot_res)
        vs.addWidget(self.plot_track)
        vs.setSizes([600, 150, 300])
        sp = QtWidgets.QSplitter()
        sp.addWidget(vs)
        sp.addWidget(ctrl)
        sp.setStretchFactor(0, 1)
        ctrl.setMinimumWidth(420)
        sp.setSizes([830, 460])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(sp)

        self.cmb_ch.currentIndexChanged.connect(self._ch_changed)
        self.sp_scan.valueChanged.connect(self.redraw)
        self.btn_from_sel.clicked.connect(self._from_sel)
        self.btn_preset.clicked.connect(self.load_preset)
        self.btn_add.clicked.connect(self._insert)
        self.btn_del.clicked.connect(self._remove)
        self.cmb_mat.activated.connect(self._fill_material)
        self.btn_sim.clicked.connect(self.simulate)
        self.btn_fit.clicked.connect(self.fit)
        self.btn_save.clicked.connect(self.save_model)
        self.btn_load.clicked.connect(self.load_model)
        self.btn_img.clicked.connect(lambda: save_plot_image(self.plot, self, "layer_fit"))
        self.btn_track.clicked.connect(self.fit_over_time)

    # -------------------------------------------------------------- session
    def set_session(self, s):
        self.s = s
        self.cmb_ch.blockSignals(True)
        self.cmb_ch.clear()
        self.cmb_ch.addItems(s.labels)
        self.cmb_ch.blockSignals(False)
        self.sp_scan.setRange(-1 if s.m.init_raw is not None else 0, max(0, s.n_scans - 1))
        self.sp_scan.setValue(0 if s.n_scans else -1)
        self.load_preset()
        self._ch_changed()

    def wl(self):
        return self.s.angle_model.wavelengths[self.cmb_ch.currentIndex()]

    def prism_n(self):
        return self.s.angle_model.n(self.cmb_ch.currentIndex())

    def _ch_changed(self):
        if self.s is None:
            return
        self.lbl_wl.setText(f"{self.wl():.0f} nm, prism n = {self.prism_n():.5f}")
        if self.model is not None:
            self.model.wavelength_nm = self.wl()
            self.model.layers[0].n = self.prism_n()
            self._model_to_table()
        self.redraw(reset_region=True)

    def _from_sel(self):
        sc = self.ct.selected_scans()
        if sc:
            self.sp_scan.setValue(sc[-1])

    def data(self):
        th, y = self.s.scan_curve(self.sp_scan.value(), self.cmb_ch.currentIndex())
        return np.asarray(th, float), np.asarray(y, float)

    # --------------------------------------------------------------- table
    def _model_to_table(self):
        m = self.model
        self.tbl.setRowCount(len(m.layers))
        for r, L in enumerate(m.layers):
            vals = [L.name, f"{L.n:.5f}", f"{L.k:.5f}", f"{L.d_nm:.3f}"]
            for c, v in enumerate(vals):
                self.tbl.setItem(r, c, QtWidgets.QTableWidgetItem(v))
            for c, flag in enumerate((L.fit_n, L.fit_k, L.fit_d)):
                it = QtWidgets.QTableWidgetItem()
                it.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
                it.setCheckState(QtCore.Qt.Checked if flag else QtCore.Qt.Unchecked)
                self.tbl.setItem(r, 4 + c, it)
        self.tbl.resizeColumnsToContents()
        self.sp_off.setValue(m.angle_offset)
        self.sp_scale.setValue(m.scale)
        self.sp_bg.setValue(m.background)
        self.cb_off.setChecked(m.fit_offset)
        self.cb_scale.setChecked(m.fit_scale)
        self.cb_bg.setChecked(m.fit_background)

    def _table_to_model(self):
        layers = []
        for r in range(self.tbl.rowCount()):
            def txt(c, d="0"):
                it = self.tbl.item(r, c)
                return it.text() if it else d

            def chk(c):
                it = self.tbl.item(r, c)
                return bool(it and it.checkState() == QtCore.Qt.Checked)
            try:
                layers.append(Layer(txt(0, "layer"), float(txt(1)), float(txt(2)), float(txt(3)),
                                    chk(4), chk(5), chk(6)))
            except ValueError:
                raise ValueError(f"Invalid number in row {r + 1}")
        self.model = LayerModel(layers=layers, wavelength_nm=self.wl(), angle_offset=self.sp_off.value(),
                                scale=self.sp_scale.value(), background=self.sp_bg.value(),
                                fit_offset=self.cb_off.isChecked(), fit_scale=self.cb_scale.isChecked(),
                                fit_background=self.cb_bg.isChecked())
        return self.model

    def load_preset(self):
        if self.s is None:
            return
        p = self.cmb_preset.currentIndex()
        medium = ["Water", "PBS", "Air", "PBS"][p]
        m = default_gold_model(self.wl(), self.prism_n(), medium)
        if p == 3:
            for L in m.layers:
                L.fit_n = L.fit_k = L.fit_d = False
            nk = material_nk("Protein", self.wl())
            m.layers.insert(3, Layer("Adlayer", nk[0], 0.0, 5.0, fit_d=True))
        self.model = m
        self._model_to_table()
        self.redraw()

    def _insert(self):
        r = max(1, self.tbl.currentRow() if self.tbl.currentRow() > 0 else self.tbl.rowCount() - 1)
        self.tbl.insertRow(r)
        for c, v in enumerate(["New layer", "1.45", "0", "5"]):
            self.tbl.setItem(r, c, QtWidgets.QTableWidgetItem(v))
        for c in range(3):
            it = QtWidgets.QTableWidgetItem()
            it.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            it.setCheckState(QtCore.Qt.Checked if c == 2 else QtCore.Qt.Unchecked)
            self.tbl.setItem(r, 4 + c, it)

    def _remove(self):
        r = self.tbl.currentRow()
        if 0 < r < self.tbl.rowCount() - 1:
            self.tbl.removeRow(r)

    def _fill_material(self, idx):
        if idx <= 0:
            return
        r = self.tbl.currentRow()
        if r < 0:
            info(self, "Select a layer row first.")
            return
        name = self.cmb_mat.currentText()
        nk = material_nk(name, self.wl())
        self.tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{nk[0]:.5f}"))
        self.tbl.setItem(r, 2, QtWidgets.QTableWidgetItem(f"{nk[1]:.5f}"))
        if r > 0:
            self.tbl.setItem(r, 0, QtWidgets.QTableWidgetItem(name))
        self.cmb_mat.setCurrentIndex(0)

    # ---------------------------------------------------------------- plot
    def redraw(self, reset_region=False, fitted=None):
        if self.s is None:
            return
        th, y = self.data()
        self.plot.clear()
        self.plot.addLegend(offset=(-10, 10), labelTextSize="9pt")
        self.plot.addItem(self.region, ignoreBounds=True)
        c = self.cmb_ch.currentIndex()
        self.plot.plot(th, y, pen=None, symbol="o", symbolSize=3, symbolBrush=ch_color(c), symbolPen=None,
                       name="measured")
        if reset_region or self.region.getRegion() == (0, 1):
            pk = th[np.nanargmin(y)]
            self.region.setRegion([max(th[0], pk - 6), min(th[-1], pk + 5)])
        self.plot_res.clear()
        if fitted is not None:
            mdl = fitted
            yy = model_curve(mdl, th)
            self.plot.plot(th, yy, pen=series_pen("fit"), name="model")
            a, b = self.region.getRegion()
            m = (th >= a) & (th <= b)
            self.plot_res.plot(th[m], (y - yy)[m], pen=series_pen("resid"))

    def simulate(self):
        try:
            mdl = self._table_to_model()
        except ValueError as e:
            error(self, str(e))
            return
        self.redraw(fitted=mdl)

    def _sel(self):
        th, y = self.data()
        a, b = self.region.getRegion()
        m = (th >= a) & (th <= b) & np.isfinite(y)
        return th[m], y[m]

    def fit(self):
        try:
            mdl = self._table_to_model()
        except ValueError as e:
            error(self, str(e))
            return
        th, y = self._sel()
        if th.size < 10:
            error(self, "Select a wider angle range (yellow region).")
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            fm, inf = fit_model(mdl, th, y)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.model = fm
        self._model_to_table()
        self.redraw(fitted=fm)
        lines = [f"RMS residual = {inf['rms']:.5f}   ({inf.get('message', '')})"]
        for (i, a), v in inf["params"].items():
            nm = fm.layers[i].name if i >= 0 else "global"
            err = inf["errors"].get((i, a))
            lines.append(f"{nm} {a} = {v:.5g}" + (f" ± {err:.2g}" if err is not None else ""))
        self.txt.setPlainText("\n".join(lines))

    def fit_over_time(self):
        if self.s is None or self.s.n_scans == 0:
            return
        try:
            base = self._table_to_model()
        except ValueError as e:
            error(self, str(e))
            return
        c = self.cmb_ch.currentIndex()
        a, b = self.region.getRegion()
        th = self.s.theta[c]
        msk = (th >= a) & (th <= b)
        scans = list(range(0, self.s.n_scans, self.sp_step.value()))
        prog = QtWidgets.QProgressDialog("Fitting scans…", "Cancel", 0, len(scans), self)
        prog.setWindowModality(QtCore.Qt.WindowModal)
        res = {}
        mdl = base
        times = []
        for k, sc in enumerate(scans):
            prog.setValue(k)
            QtWidgets.QApplication.processEvents()
            if prog.wasCanceled():
                break
            y = self.s.R(c)[sc].astype(float)
            mdl, inf = fit_model(mdl, th[msk], y[msk])
            times.append(self.s.time_s[sc] / 60)
            for (i, at), v in inf["params"].items():
                nm = f"{mdl.layers[i].name if i >= 0 else 'global'} {at}"
                res.setdefault(nm, []).append(v)
        prog.close()
        self.track = (np.array(times), {k: np.array(v) for k, v in res.items()})
        self.plot_track.setVisible(True)
        self.plot_track.clear()
        self.plot_track.addLegend(offset=(-10, 10), labelTextSize="9pt")
        for k, (nm, v) in enumerate(res.items()):
            if "offset" in nm or "scale" in nm or "background" in nm:
                continue
            self.plot_track.plot(self.track[0][:len(v)], v, pen=pg.intColor(k), symbol="o", symbolSize=4, name=nm)
        self.txt.append(f"\nFitted {len(times)} scans; values plotted vs time (bottom).")

    # ------------------------------------------------------------ save/load
    def save_model(self):
        try:
            mdl = self._table_to_model()
        except ValueError as e:
            error(self, str(e))
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save layer model", "model.json", "JSON (*.json)")
        if fn:
            json.dump(mdl.to_dict(), open(fn, "w"), indent=1)

    def load_model(self):
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load layer model", "", "JSON (*.json)")
        if fn:
            self.model = LayerModel.from_dict(json.load(open(fn)))
            self._model_to_table()
            self.simulate()
