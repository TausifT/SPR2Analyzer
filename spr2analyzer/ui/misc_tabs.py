"""Instrument (temperature / flow) page and Settings page."""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..analysis import AnalysisSettings
from .theme import Section, primary, section_panel, series_pen
from .common import FloatEdit, make_plot, save_widget_image, ch_color
from .event_lane import EventLane
from .timeplot import make_time_plot


class InstrumentTab(QtWidgets.QWidget):
    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.s = None
        self.p_temp = make_time_plot("Time (min)", "Temperature (°C)")
        self.p_flow = make_time_plot("Time (min)", "Pump speed (µL/min)")
        self.p_misc = make_time_plot("Time (min)", "")
        self.p_temp.setObjectName("temperature")
        self.p_flow.setObjectName("pump_speed")
        self.p_misc.setObjectName("scan_metadata")
        self.p_flow.setXLink(self.p_temp)
        self.p_misc.setXLink(self.p_temp)
        self.cmb_misc = QtWidgets.QComboBox()
        self.cmb_misc.currentIndexChanged.connect(self._misc)
        self.lane = EventLane(hub, [self.p_temp, self.p_flow, self.p_misc], lambda t: t / 60.0)
        self.btn_img = QtWidgets.QPushButton("Image…")
        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        tw = QtWidgets.QWidget()
        twl = QtWidgets.QVBoxLayout(tw)
        twl.setContentsMargins(0, 0, 0, 0)
        twl.setSpacing(0)
        twl.addWidget(self.lane)
        twl.addWidget(self.p_temp, 1)
        vs.addWidget(tw)
        vs.addWidget(self.p_flow)
        w = QtWidgets.QWidget()
        wl = QtWidgets.QVBoxLayout(w)
        wl.setContentsMargins(0, 0, 0, 0)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel("Other scan metadata:"))
        h.addWidget(self.cmb_misc, 1)
        h.addWidget(self.btn_img)
        wl.addLayout(h)
        wl.addWidget(self.p_misc)
        vs.addWidget(w)
        self.area = vs
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(vs)
        self.btn_img.clicked.connect(lambda: save_widget_image(self.area, self, "instrument"))

    def set_session(self, s):
        self.s = s
        t = s.time_s / 60
        self.p_temp.clear()
        self.p_temp.addLegend(offset=(-10, 10), labelTextSize="9pt")
        T = s.temperatures()
        from .theme import T as tok
        pal = tok("ch")
        cols = {"laser": pal[3], "flow": pal[0], "prism": pal[1]}
        for k, v in T.items():
            nm = k.split()[0]
            style = QtCore.Qt.DashLine if k.endswith("set") else QtCore.Qt.SolidLine
            self.p_temp.plot(t, v, pen=pg.mkPen(cols.get(nm, tok("plot_fg")), width=1.3, style=style), name=k)
        self.p_flow.clear()
        if "pump_v" in s.m.meta:
            self.p_flow.plot(t, s.m.meta["pump_v"], pen=pg.mkPen(pal[2], width=1.3), stepMode=None)
        self.cmb_misc.blockSignals(True)
        self.cmb_misc.clear()
        for k, v in s.m.meta.items():
            if v.dtype != object and np.nanstd(v.astype(float)) > 0:
                self.cmb_misc.addItem(k)
        self.cmb_misc.blockSignals(False)
        self.lane.rebuild()
        self._misc()

    def _misc(self):
        self.p_misc.clear()
        if self.s is None or self.cmb_misc.count() == 0:
            return
        k = self.cmb_misc.currentText()
        self.p_misc.plot(self.s.time_s / 60, self.s.m.meta[k], pen=series_pen("ref", dash=False))
        self.p_misc.setLabel("left", k)


class SettingsTab(QtWidgets.QWidget):
    apply = QtCore.Signal()
    clearCacheRequested = QtCore.Signal()
    populateCacheRequested = QtCore.Signal()
    rebuildIndexRequested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.s = None
        d = AnalysisSettings()
        self.sp_pk = FloatEdit(d.peak_fit_halfwidth_deg, 0.02, 5, 3, 0.05, " °")
        self.sp_sm = QtWidgets.QSpinBox()
        self.sp_sm.setRange(5, 201)
        self.sp_sm.setSingleStep(2)
        self.sp_sm.setValue(d.smooth_points)
        self.sp_tsm = QtWidgets.QSpinBox()
        self.sp_tsm.setRange(5, 201)
        self.sp_tsm.setSingleStep(2)
        self.sp_tsm.setValue(d.tir_smooth_points)
        self.sp_thw = QtWidgets.QSpinBox()
        self.sp_thw.setRange(1, 50)
        self.sp_thw.setValue(d.tir_fit_halfwidth)
        self.sp_shw = QtWidgets.QSpinBox()
        self.sp_shw.setRange(1, 50)
        self.sp_shw.setValue(d.sf_fit_halfwidth)
        self.sp_tlo = FloatEdit(d.tir_level_offset_deg, 0, 5, 3, 0.05, " °")
        self.sp_cl = FloatEdit(d.centroid_level, 0.01, 1.5, 3, 0.05)
        self.sp_wl = FloatEdit(d.width_level, 0.01, 1, 3, 0.05)
        self.sp_wp = FloatEdit(d.weighted_power, 0.1, 10, 2, 0.5)
        self.cb_tirmin = QtWidgets.QCheckBox("Search SPR minimum only above the TIR edge")
        self.cb_tirmin.setChecked(d.min_search_from_tir)
        self.cb_norm = QtWidgets.QCheckBox("Normalise with instrument calibration spectrum (R = value·10000/calibration)")
        self.cb_norm.setChecked(True)

        self.sp_k = FloatEdit(22.27720403e-4, 1e-5, 1, 9, 1e-6, " °/step")
        self.sp_apex = FloatEdit(60.0, 10, 90, 4, 0.1, " °")
        self.sp_nair = FloatEdit(1.000273, 0.9, 1.1, 6, 1e-5)
        self.sp_goff = FloatEdit(0.0, -10, 10, 4, 0.01, " °")
        self.tbl = QtWidgets.QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Channel", "λ (nm)", "TIR calib pos (steps)", "Prism n (blank = auto)"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.verticalHeader().setVisible(False)
        self.btn_apply = QtWidgets.QPushButton("Apply && recompute")
        primary(self.btn_apply)
        self.btn_defaults = QtWidgets.QPushButton("Restore defaults")

        g1 = Section("MP-SPR parameter calculation", "set_params")
        f1 = g1.form()
        f1.addRow("Peak parabola half-width", self.sp_pk)
        f1.addRow("Smoothing window (points)", self.sp_sm)
        f1.addRow("TIR derivative window (points)", self.sp_tsm)
        f1.addRow("TIR locate half-width (points)", self.sp_thw)
        f1.addRow("Steepest-fall locate half-width (points)", self.sp_shw)
        f1.addRow("TIR intensity read offset", self.sp_tlo)
        f1.addRow("Centroid level (R)", self.sp_cl)
        f1.addRow("Peak width level", self.sp_wl)
        f1.addRow("Weighted centroid power", self.sp_wp)
        f1.addRow(self.cb_tirmin)
        f1.addRow(self.cb_norm)
        g2 = Section("Angle conversion (stepper → internal angle)", "set_angle")
        lbl = QtWidgets.QLabel(
            "θ = apex + asin( sin(k·(pos − TIRpos) + ext₀) / n_prism ),  ext₀ chosen so that θ(TIRpos) = asin(n_air/n_prism).<br>"
            "TIR positions and wavelengths are read from the file (prm_set P1500).")
        lbl.setObjectName("Hint")
        lbl.setWordWrap(True)
        g2.addWidget(lbl)
        f2 = g2.form()
        f2.addRow("k", self.sp_k)
        f2.addRow("Prism apex angle", self.sp_apex)
        f2.addRow("n (air at calibration)", self.sp_nair)
        f2.addRow("Global angle offset", self.sp_goff)
        g2.addWidget(self.tbl)
        lay = QtWidgets.QVBoxLayout(self)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(g1, 1, QtCore.Qt.AlignTop)
        h.addWidget(g2, 1, QtCore.Qt.AlignTop)
        lay.addLayout(h)
        b = QtWidgets.QHBoxLayout()
        b.addStretch(1)
        b.addWidget(self.btn_defaults)
        b.addWidget(self.btn_apply)
        lay.addLayout(b)

        # --- cache and search index (Data Viewer Settings page)
        g3 = Section("Cache and search index", "set_cache")
        self.lbl_cache = QtWidgets.QLabel("")
        self.lbl_cache.setObjectName("Hint")
        self.lbl_cache.setWordWrap(True)
        g3.addWidget(self.lbl_cache)
        self.btn_clear_cache = QtWidgets.QPushButton("Clear cache")
        self.btn_clear_cache.setToolTip("Delete the cached copies of opened files (the .spr2 files are not touched)")
        self.btn_populate = QtWidgets.QPushButton("Populate cache")
        self.btn_populate.setToolTip("Read every measurement of the Browser folder once in the background so "
                                     "it opens instantly later (can take a long time; can be cancelled)")
        self.btn_reindex = QtWidgets.QPushButton("Rebuild search index")
        self.btn_reindex.setToolTip("Re-read the headers and events of every file in the Browser folder; "
                                    "deleted files disappear from the list")
        cl = QtWidgets.QHBoxLayout()
        cl.addWidget(self.btn_clear_cache)
        cl.addWidget(self.btn_populate)
        cl.addWidget(self.btn_reindex)
        cl.addStretch(1)
        g3.addLayout(cl)
        self.cache_prog = QtWidgets.QProgressBar()
        self.cache_prog.setVisible(False)
        self.btn_cache_cancel = QtWidgets.QPushButton("Cancel")
        self.btn_cache_cancel.setVisible(False)
        pl = QtWidgets.QHBoxLayout()
        pl.addWidget(self.cache_prog, 1)
        pl.addWidget(self.btn_cache_cancel)
        g3.addLayout(pl)
        lay.addWidget(g3)
        lay.addStretch(1)
        self.btn_clear_cache.clicked.connect(self.clearCacheRequested)
        self.btn_populate.clicked.connect(self.populateCacheRequested)
        self.btn_reindex.clicked.connect(self.rebuildIndexRequested)
        self.update_cache_info()
        self.btn_apply.clicked.connect(self._apply)
        self.btn_defaults.clicked.connect(self._defaults)

    def update_cache_info(self):
        try:
            from ..paths import cache_dir
            d = cache_dir()
            files = [f for f in os.listdir(d) if f.endswith(".npz")]
            size = sum(os.path.getsize(os.path.join(d, f)) for f in files)
            self.lbl_cache.setText(f"Cache folder: {d}<br>{len(files)} cached file(s), {size / 1e6:.0f} MB")
        except OSError:
            self.lbl_cache.setText("")

    def set_session(self, s):
        self.s = s
        am = s.angle_model
        self.sp_k.setValue(am.k_deg_per_step)
        self.sp_apex.setValue(am.prism_apex)
        self.sp_nair.setValue(am.n_air)
        self.sp_goff.setValue(am.offset_deg)
        self.tbl.setRowCount(s.n_channels)
        for c in range(s.n_channels):
            it = QtWidgets.QTableWidgetItem(s.labels[c])
            it.setFlags(QtCore.Qt.ItemIsEnabled)
            self.tbl.setItem(c, 0, it)
            self.tbl.setItem(c, 1, QtWidgets.QTableWidgetItem(f"{am.wavelengths[c]:g}"))
            self.tbl.setItem(c, 2, QtWidgets.QTableWidgetItem(f"{am.tir_pos[c]:g}"))
            nov = am.n_override[c] if am.n_override and c < len(am.n_override) and am.n_override[c] else ""
            self.tbl.setItem(c, 3, QtWidgets.QTableWidgetItem(str(nov)))

    def _defaults(self):
        d = AnalysisSettings()
        self.sp_pk.setValue(d.peak_fit_halfwidth_deg)
        self.sp_sm.setValue(d.smooth_points)
        self.sp_tsm.setValue(d.tir_smooth_points)
        self.sp_thw.setValue(d.tir_fit_halfwidth)
        self.sp_shw.setValue(d.sf_fit_halfwidth)
        self.sp_tlo.setValue(d.tir_level_offset_deg)
        self.sp_cl.setValue(d.centroid_level)
        self.sp_wl.setValue(d.width_level)
        self.sp_wp.setValue(d.weighted_power)
        self.cb_tirmin.setChecked(d.min_search_from_tir)
        self.cb_norm.setChecked(True)
        if self.s is not None:
            from ..angle import AngleModel
            self.s.angle_model = AngleModel.from_measurement(self.s.m)
            self.set_session(self.s)

    def _apply(self):
        if self.s is None:
            return
        s = self.s
        s.settings = AnalysisSettings(
            peak_fit_halfwidth_deg=self.sp_pk.value(), smooth_points=self.sp_sm.value(),
            tir_smooth_points=self.sp_tsm.value(), tir_fit_halfwidth=self.sp_thw.value(),
            sf_fit_halfwidth=self.sp_shw.value(), tir_level_offset_deg=self.sp_tlo.value(),
            centroid_level=self.sp_cl.value(), width_level=self.sp_wl.value(),
            weighted_power=self.sp_wp.value(), min_search_from_tir=self.cb_tirmin.isChecked())
        s.normalize = self.cb_norm.isChecked()
        am = s.angle_model
        am.k_deg_per_step = self.sp_k.value()
        am.prism_apex = self.sp_apex.value()
        am.n_air = self.sp_nair.value()
        am.offset_deg = self.sp_goff.value()
        nov = []
        for c in range(s.n_channels):
            try:
                am.wavelengths[c] = float(self.tbl.item(c, 1).text())
                am.tir_pos[c] = float(self.tbl.item(c, 2).text())
            except (ValueError, AttributeError):
                pass
            t = self.tbl.item(c, 3).text().strip() if self.tbl.item(c, 3) else ""
            try:
                nov.append(float(t) if t else None)
            except ValueError:
                nov.append(None)
        am.n_override = nov
        s.refresh_axes()
        self.apply.emit()
