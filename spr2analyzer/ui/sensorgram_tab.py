"""Sensorgram page: MP-SPR parameters vs time, referencing, offsets, scaling, events."""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .. import exporters
from ..analysis import PARAM_NAMES, ANGLE_PARAMS, moving_average, noise_rms, despike
from ..session import EXTRA_SERIES
from .event_lane import CodeLegend, EventLane, EventList
from .timeplot import make_time_plot
from .theme import Section, primary, section_panel, set_row_visible
from .common import (ChannelChecks, Crosshair, FloatEdit, ch_color, make_plot, swatch_icon,
                     save_widget_image, info, arrays_to_clipboard)

SERIES = PARAM_NAMES + EXTRA_SERIES + ["PeakMinIntensity-TirIntensity"]
TIME_UNITS = {"s": 1.0, "min": 60.0, "h": 3600.0}


def is_angle(name):
    return name in ANGLE_PARAMS or name == "PureKinetics"


class SensorgramTab(QtWidgets.QWidget):
    eventPicked = QtCore.Signal(float)
    sendToExport = QtCore.Signal()

    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.s = None
        self.offsets = {}          # ch -> y offset (display units)
        self.t_zero = 0.0          # seconds
        self._busy = False

        # --- controls
        self.cmb_p1 = QtWidgets.QComboBox()
        self.cmb_p1.addItems(SERIES)
        self.cmb_p2 = QtWidgets.QComboBox()
        self.cmb_p2.addItems(SERIES)
        self.cmb_p2.setCurrentText("TirAngle")
        self.cb_double = QtWidgets.QCheckBox("Double graph")
        self.chk_ch = ChannelChecks()

        self.cmb_ref = QtWidgets.QComboBox()
        self.sp_gain = FloatEdit(1.0, -100, 100, 4, 0.05)
        # PureKinetics = PeakMinAngle - G_c * TirAngle, one gain G_c per channel (built in set_session)
        self.sp_pkgain = QtWidgets.QWidget()
        self.pk_form = QtWidgets.QFormLayout(self.sp_pkgain)
        self.pk_form.setContentsMargins(0, 2, 0, 2)
        self.pk_form.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.pk_form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.pk_spins = []                     # gain rows + buttons are built per file in _build_pk_gains
        self.sp_fixed = FloatEdit(0.0, 0, 90, 4, 0.01, " °")
        self.btn_fixed_sf = QtWidgets.QPushButton("Use steepest fall")

        self.cmb_time = QtWidgets.QComboBox()
        self.cmb_time.addItems(list(TIME_UNITS))
        self.cmb_time.setCurrentText("min")
        self.btn_zero_t = QtWidgets.QPushButton("t=0 at cursor")
        self.btn_reset_t = QtWidgets.QPushButton("Reset t")

        self.cmb_scale = QtWidgets.QComboBox()
        self.cmb_scale.addItems(["Normalised (deg / R)", "Custom", "Surface coverage (ng/cm²)", "millidegrees"])
        self.sp_fa = FloatEdit(1000.0, -1e9, 1e9, 4, 10)
        self.sp_fi = FloatEdit(1500.0, -1e9, 1e9, 4, 10)
        self.ed_unit = QtWidgets.QLineEdit("custom")

        self.sp_smooth = QtWidgets.QSpinBox()
        self.sp_smooth.setRange(1, 501)
        self.sp_smooth.setToolTip("Moving-average window (scans)")
        self.cb_despike = QtWidgets.QCheckBox("Remove spikes (bubbles/glitches)")
        self.cb_despike.setToolTip("Removes disturbed scans (air bubbles / light drops, detected from the reflectance "
                                   "levels of each channel) and short single-trace glitches; gaps are interpolated")

        self.tbl_off = QtWidgets.QTableWidget(0, 2)
        self.tbl_off.setHorizontalHeaderLabels(["Channel", "Y offset"])
        self.tbl_off.horizontalHeader().setStretchLastSection(True)
        self.tbl_off.verticalHeader().setVisible(False)
        self.tbl_off.verticalHeader().setDefaultSectionSize(24)
        self.btn_auto_off = QtWidgets.QPushButton("Auto-offset at cursor")
        self.btn_auto_off.setToolTip("Shift every channel to 0 at the time cursor")
        self.btn_clear_off = QtWidgets.QPushButton("Clear offsets")

        self.cb_events = QtWidgets.QCheckBox("Event lane")
        self.cb_events.setChecked(True)
        self.cb_events.setToolTip("Numbered event badges above the graph (click one for details)")
        self.cb_evlabels = QtWidgets.QCheckBox("Faint event lines")
        self.cb_evlabels.setChecked(False)
        self.cb_region = QtWidgets.QCheckBox("Statistics region")

        self.btn_csv = QtWidgets.QPushButton("Export data…")
        self.btn_img = QtWidgets.QPushButton("Image…")
        self.btn_copy = QtWidgets.QPushButton("Copy data")
        self.btn_adv = QtWidgets.QPushButton("Open in Advanced Export ▶")

        # ---- collapsible side panel ------------------------------------------
        sec_g = Section("Graphs", "sg_graphs")
        fg = sec_g.form()
        fg.addRow("Graph 1", self.cmb_p1)
        fg.addRow(self.cb_double, self.cmb_p2)
        fg.addRow(self.sp_pkgain)            # spans the row: one gain per channel
        self.fa_w = QtWidgets.QWidget()
        fa = QtWidgets.QHBoxLayout(self.fa_w)
        fa.setContentsMargins(0, 0, 0, 0)
        fa.addWidget(self.sp_fixed, 1)
        fa.addWidget(self.btn_fixed_sf)
        fg.addRow("Fixed angle", self.fa_w)
        self.form_graphs = fg

        sec_r = Section("Reference channel", "sg_ref")
        fr = sec_r.form()
        fr.addRow("Reference", self.cmb_ref)
        fr.addRow("Reference gain", self.sp_gain)
        self.form_ref = fr

        sec_t = Section("Time axis", "sg_time")
        ft = sec_t.form()
        ft.addRow("Units", self.cmb_time)
        tl = QtWidgets.QHBoxLayout()
        tl.addWidget(self.btn_zero_t)
        tl.addWidget(self.btn_reset_t)
        sec_t.addLayout(tl)

        sec_p = Section("Processing", "sg_proc")
        fp = sec_p.form()
        fp.addRow("Smoothing", self.sp_smooth)
        fp.addRow(self.cb_despike)

        sec_s = Section("Scaling", "sg_scale")
        fs = sec_s.form()
        fs.addRow("Mode", self.cmb_scale)
        fs.addRow("Angle factor", self.sp_fa)
        fs.addRow("Intensity factor", self.sp_fi)
        fs.addRow("Unit label", self.ed_unit)
        self.form_scale = fs

        sec_o = Section("Offsets", "sg_offsets")
        sec_o.addWidget(self.tbl_off)
        ob = QtWidgets.QHBoxLayout()
        ob.addWidget(self.btn_auto_off)
        ob.addWidget(self.btn_clear_off)
        sec_o.addLayout(ob)

        sec_st = Section("Statistics region", "sg_stats", expanded=False)
        sec_st.addWidget(self.cb_region)
        self.tbl_stats = QtWidgets.QTableWidget(0, 6)
        self.tbl_stats.setHorizontalHeaderLabels(["Ch", "Mean", "Δ (end-start)", "Slope /min", "Noise RMS", "N"])
        self.tbl_stats.verticalHeader().setVisible(False)
        self.tbl_stats.setMaximumHeight(140)
        self.tbl_stats.setVisible(False)
        sec_st.addWidget(self.tbl_stats)

        sec_e = Section("Export", "sg_export")
        g = QtWidgets.QGridLayout()
        g.addWidget(primary(self.btn_csv), 0, 0)
        g.addWidget(self.btn_img, 0, 1)
        g.addWidget(self.btn_copy, 1, 0)
        self.btn_adv.setFlat(True)
        g.addWidget(self.btn_adv, 1, 1)
        sec_e.addLayout(g)
        scroll = section_panel(sec_g, sec_r, sec_t, sec_p, sec_s, sec_o, sec_st, sec_e)

        # --- events side panel: code legend + numbered list
        sec_types = Section("Event types", "sg_evtypes")
        self.legend = CodeLegend(hub, columns=1)
        sec_types.addWidget(self.legend)
        eb = QtWidgets.QHBoxLayout()
        eb.addWidget(self.cb_events)
        eb.addWidget(self.cb_evlabels)
        sec_types.addLayout(eb)
        sec_list = Section("Numbered event list", "sg_evlist")
        self.ed_evfilter = QtWidgets.QLineEdit()
        self.ed_evfilter.setPlaceholderText("Filter events…")
        self.ed_evfilter.setClearButtonEnabled(True)
        sec_list.addWidget(self.ed_evfilter)
        self.evlist = EventList(hub, full=False)
        self.evlist.setMinimumHeight(260)
        sec_list.addWidget(self.evlist, 1)
        hint_ev = QtWidgets.QLabel("Click: highlight &amp; centre · double-click or click a badge: details")
        hint_ev.setObjectName("Hint")
        hint_ev.setWordWrap(True)
        sec_list.addWidget(hint_ev)
        self.ed_evfilter.textChanged.connect(self.evlist.set_filter)
        evw = section_panel(sec_types, sec_list, stretch=False)

        side = QtWidgets.QTabWidget()
        side.setObjectName("SideTabs")
        side.addTab(scroll, "Display")
        side.addTab(evw, "Events")
        side.setMinimumWidth(380)
        self.side = side

        # --- plots
        self.plot1 = make_time_plot("Time (min)", "")
        self.plot2 = make_time_plot("Time (min)", "")
        self.plot1.setObjectName("sensorgram")
        self.plot2.setObjectName("sensorgram_2")
        self.tbl_off.setObjectName("offsets")
        self.tbl_stats.setObjectName("region_statistics")
        self.plot2.setXLink(self.plot1)
        self.plot2.setVisible(False)
        self.lane = EventLane(hub, [self.plot1, self.plot2], lambda t: (t - self.t_zero) / self.tu())
        from .theme import T
        self.cursor = pg.InfiniteLine(angle=90, movable=True, pen=pg.mkPen(T("plot_fg"), width=1.5),
                                      label="cursor", labelOpts={"position": 0.05, "color": T("plot_fg")})
        self.plot1.addItem(self.cursor, ignoreBounds=True)
        self.region = pg.LinearRegionItem(brush=pg.mkBrush(100, 160, 255, 40))
        self.region.setVisible(False)
        self.plot1.addItem(self.region, ignoreBounds=True)
        self.xy = QtWidgets.QLabel(" ")
        Crosshair(self.plot1, self.xy, "t = {:.4f}   y = {:.6g}")

        pw = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(pw)
        pl.setContentsMargins(6, 4, 0, 0)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.chk_ch, 1)
        nav_tip = ("Mouse wheel / drag: zoom and pan time · Shift + wheel / drag: Y axis (pins the Y range) · "
                   "double-click: move the cursor · right-click: copy / save data and image")
        self.plot1.setToolTip(nav_tip)
        self.plot2.setToolTip(nav_tip)
        pl.addLayout(top)
        pl.addWidget(self.lane)
        pl.setSpacing(0)
        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        vs.addWidget(self.plot1)
        vs.addWidget(self.plot2)
        pl.addWidget(vs, 1)
        pl.addWidget(self.xy)
        self.plot_area = vs

        sp = QtWidgets.QSplitter()
        sp.addWidget(pw)
        sp.addWidget(side)
        sp.setStretchFactor(0, 1)
        sp.setSizes([1000, 380])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(sp)

        # --- signals
        # anything that changes the y data range re-autoscales the y axis (keeps x zoom)
        for w in (self.cmb_p1, self.cmb_p2, self.cmb_ref, self.cmb_scale):
            w.currentIndexChanged.connect(self.redraw_rescale)
        for w in (self.sp_gain, self.sp_fa, self.sp_fi):
            w.valueChanged.connect(self.redraw_rescale)
        self.sp_smooth.valueChanged.connect(self.redraw)
        self.cmb_time.currentIndexChanged.connect(self._time_unit_changed)

        self.sp_fixed.valueChanged.connect(self._fixed_changed)
        self.btn_fixed_sf.clicked.connect(self._fixed_sf)
        self.ed_unit.editingFinished.connect(self.redraw)
        self.cb_double.toggled.connect(self._double)
        self.chk_ch.changed.connect(self.redraw)
        self.cb_events.toggled.connect(self.lane.setVisible)
        self.cb_despike.toggled.connect(self.redraw)
        self.cb_evlabels.toggled.connect(self.lane.set_show_lines)
        self.cb_region.toggled.connect(self._region_toggled)
        self.region.sigRegionChanged.connect(self.update_stats)
        self.btn_auto_off.clicked.connect(self.auto_offset)
        self.btn_clear_off.clicked.connect(self.clear_offsets)
        self.tbl_off.itemChanged.connect(self._offset_edited)
        self.btn_zero_t.clicked.connect(self._zero_t)
        self.btn_reset_t.clicked.connect(self._reset_t)
        self.btn_csv.clicked.connect(self.export_data)
        self.btn_img.clicked.connect(lambda: save_widget_image(self.plot_area, self, "sensorgram"))
        self.btn_copy.clicked.connect(self.copy_data)
        self.btn_adv.clicked.connect(self.sendToExport)
        for w in (self.cmb_p1, self.cmb_p2, self.cmb_ref, self.cmb_scale):
            w.currentIndexChanged.connect(self._update_visibility)
        self.cb_double.toggled.connect(self._update_visibility)
        self._update_visibility()
        # double-click anywhere on either graph moves the time cursor there
        self.plot1.tvb.sigDoubleClicked.connect(self.cursor.setPos)
        self.plot2.tvb.sigDoubleClicked.connect(self.cursor.setPos)

    def apply_theme(self):
        from .theme import T
        self.cursor.setPen(pg.mkPen(T("plot_fg"), width=1.5))
        self.cursor.label.setColor(T("plot_fg"))
        self.chk_ch.recolor()
        self.lane.setBackground(T("lane"))
        self.redraw()

    def _update_visibility(self, *a):
        """Show controls only when they apply."""
        shown = [self.cmb_p1.currentText()] + ([self.cmb_p2.currentText()] if self.cb_double.isChecked() else [])
        fa_only = bool(self.s is not None and self.s.fixed_only)
        # fixed-angle files: only intensity at the preset angle exists, so the Operation list is hidden
        set_row_visible(self.form_graphs, self.cmb_p1, not fa_only)
        set_row_visible(self.form_graphs, self.cmb_p2, not fa_only)
        if fa_only:
            shown = []
        set_row_visible(self.form_graphs, self.sp_pkgain, "PureKinetics" in shown)
        set_row_visible(self.form_graphs, self.fa_w, "FixedAngleIntensity" in shown)
        set_row_visible(self.form_ref, self.sp_gain, self.cmb_ref.currentIndex() > 0)
        custom = self.cmb_scale.currentIndex() == 1
        for w in (self.sp_fa, self.sp_fi, self.ed_unit):
            set_row_visible(self.form_scale, w, custom)

    # ----------------------------------------------------------------- setup
    def set_session(self, s):
        self.s = s
        self._busy = True
        self.chk_ch.set_channels(s.labels)
        self.cmb_ref.clear()
        self.cmb_ref.addItem("None")
        self.cmb_ref.addItems(s.labels)
        self.offsets = {c: 0.0 for c in range(s.n_channels)}
        self.tbl_off.blockSignals(True)
        self.tbl_off.setRowCount(s.n_channels)
        for c in range(s.n_channels):
            it = QtWidgets.QTableWidgetItem(s.labels[c])
            it.setFlags(QtCore.Qt.ItemIsEnabled)
            self.tbl_off.setItem(c, 0, it)
            self.tbl_off.setItem(c, 1, QtWidgets.QTableWidgetItem("0"))
        self.tbl_off.blockSignals(False)
        self.tbl_off.setFixedHeight(self.tbl_off.horizontalHeader().sizeHint().height() + 24 * s.n_channels + 6)
        self.t_zero = 0.0
        # the parameter lists hold only what this file can give (fixed angle: FixedAngleIntensity)
        avail = list(s.available_series()) if s.fixed_only else list(SERIES)
        for cmb in (self.cmb_p1, self.cmb_p2):
            cur = cmb.currentText()
            if [cmb.itemText(i) for i in range(cmb.count())] != avail:
                cmb.blockSignals(True)
                cmb.clear()
                cmb.addItems(avail)
                cmb.setCurrentText(cur if cur in avail else avail[0])
                cmb.blockSignals(False)
        if s.fixed_only:
            self.cb_double.setChecked(False)
            self.cmb_p1.setCurrentText("FixedAngleIntensity")
        elif self.cmb_p1.currentText() == "FixedAngleIntensity" and getattr(self, "_was_fa_only", False):
            self.cmb_p1.setCurrentText("PeakMinAngle")
        self._was_fa_only = s.fixed_only
        self._build_pk_gains()
        if s.fixed_angle is None and s.n_scans and 0 in s.params:
            s.fixed_angle = float(np.nanmedian(s.params[0]["SteepestFallAngle"][:5]))
        self.sp_fixed.blockSignals(True)
        self.sp_fixed.setValue(s.fixed_angle or 0)
        self.sp_fixed.blockSignals(False)
        self._busy = False
        self._update_visibility()
        if len(s.time_s):
            self.cursor.setPos(s.time_s[0] / self.tu())
        self.redraw()
        self.lane.rebuild()
        self.autoscale()

    def refresh(self):
        self.redraw()

    def tu(self):
        return TIME_UNITS[self.cmb_time.currentText()]

    # ---------------------------------------------------------- processing
    def scale_for(self, name):
        mode = self.cmb_scale.currentIndex()
        ang = is_angle(name)
        if mode == 0:
            return 1.0, ("deg" if ang else "R")
        if mode == 1:
            return (self.sp_fa.value() if ang else self.sp_fi.value()), self.ed_unit.text()
        if mode == 2:
            return (1000.0 if ang else 1500.0), "ng/cm²"
        return (1000.0 if ang else 1.0), ("mdeg" if ang else "R")

    def raw_series(self, name, ch):
        s = self.s
        if s.fixed_only and name not in s.available_series():
            name = "FixedAngleIntensity"          # e.g. a saved analysis made on an angular-scan file
        if name == "PeakMinIntensity-TirIntensity":
            return s.series("PeakMinIntensity", ch) - s.series("TirIntensity", ch)
        return s.series(name, ch)

    def processed(self, name, ch, apply_offset=True):
        """(t in current unit, y in display units) after smoothing, referencing, scaling, offset."""
        s = self.s
        y = np.asarray(self.raw_series(name, ch), float)
        n = self.sp_smooth.value()
        ref = self.cmb_ref.currentIndex() - 1
        if self.cb_despike.isChecked():
            y = despike(y, s.bad_mask(ch))
        if ref >= 0 and ref != ch:
            yr = np.asarray(self.raw_series(name, ref), float)
            if self.cb_despike.isChecked():
                yr = despike(yr, s.bad_mask(ref))
            y = y - self.sp_gain.value() * yr
        if n > 1:
            y = moving_average(y, n)
        f, _ = self.scale_for(name)
        y = y * f
        if apply_offset:
            y = y + self.offsets.get(ch, 0.0)
        t = (s.time_s - self.t_zero) / self.tu()
        return t, y

    def visible_channels(self):
        ref = self.cmb_ref.currentIndex() - 1
        return [c for c in self.chk_ch.selected() if c != ref]

    def ylabel(self, name):
        _, unit = self.scale_for(name)
        ref = self.cmb_ref.currentIndex() - 1
        r = f" − {self.sp_gain.value():g}×ref" if ref >= 0 else ""
        return f"{name}{r} ({unit})"

    # ---------------------------------------------------------------- plot
    def redraw(self):
        if self.s is None or self._busy or not self.s.has_sensorgram:
            return
        s = self.s
        tu = self.cmb_time.currentText()
        for plot, cmb in ((self.plot1, self.cmb_p1), (self.plot2, self.cmb_p2)):
            if plot is self.plot2 and not self.cb_double.isChecked():
                continue
            name = cmb.currentText()
            pi = plot.getPlotItem()
            for it in list(pi.listDataItems()):
                pi.removeItem(it)
            if pi.legend is not None:
                pi.legend.clear()
            for c in self.visible_channels():
                t, y = self.processed(name, c)
                plot.plot(t, y, pen=pg.mkPen(ch_color(c), width=1.4), name=s.labels[c])
            plot.setLabel("left", self.ylabel(name))
            plot.setLabel("bottom", f"Time ({tu})" + (" [shifted]" if self.t_zero else ""))
        self.update_stats()

    def redraw_rescale(self, *a):
        """Redraw after the parameter / reference / scaling changed: a pinned Y range from
        the previous quantity is meaningless (e.g. PeakMinAngle ~69 deg vs PureKinetics
        ~8 deg), so release the pin and return to automatic Y.  Time zoom is kept."""
        self.redraw()
        for p in (self.plot1, self.plot2):
            p.tvb.set_pinned(False)

    def autoscale(self):
        for p in (self.plot1, self.plot2):
            p.tvb.enableAutoRange(x=True)
            p.tvb.set_pinned(False)

    def _time_unit_changed(self):
        self.redraw()
        self.lane.rebuild()
        self.autoscale()

    def _shift_time(self, new_t0):
        """Change the time origin (seconds) keeping the same data in view."""
        old = self.t_zero
        vb = self.plot1.getPlotItem().vb
        x0, x1 = vb.viewRange()[0]
        d = (new_t0 - old) / self.tu()
        self.cursor.setPos(self.cursor.value() - d)
        self.t_zero = new_t0
        self.redraw()
        self.lane.rebuild()
        vb.setXRange(x0 - d, x1 - d, padding=0)

    def event_time_x(self, idx):
        return (self.hub.items[idx]["ev"].time_s - self.t_zero) / self.tu()

    def center_event(self, idx):
        x = self.event_time_x(idx)
        vb = self.plot1.getPlotItem().vb
        a, b = vb.viewRange()[0]
        if not (a <= x <= b):
            w = b - a
            vb.setXRange(x - w / 2, x + w / 2, padding=0)
        self.cursor.setPos(x)

    def zoom_event(self, idx):
        """Zoom to ~2 min before to ~10 min after the event (or to the next injection)."""
        e = self.hub.items[idx]["ev"]
        t0 = e.time_s - 120
        t1 = e.time_s + 600
        x0, x1 = (t0 - self.t_zero) / self.tu(), (t1 - self.t_zero) / self.tu()
        self.plot1.tvb.push_history(force=True)
        self.plot1.getPlotItem().vb.setXRange(x0, x1, padding=0)
        self.cursor.setPos(self.event_time_x(idx))

    def tzero_event(self, idx):
        self._shift_time(self.hub.items[idx]["ev"].time_s)

    def _double(self, on):
        self.plot2.setVisible(on)
        self.redraw()
        self.lane.rebuild()
        if on:
            self.plot2.tvb.set_pinned(False)

    def _build_pk_gains(self):
        while self.pk_form.rowCount():
            self.pk_form.removeRow(0)              # deletes the old labels/spins (and button row)
        self.btn_pk_all = QtWidgets.QPushButton("All = Ch1")
        self.btn_pk_all.setToolTip("Copy channel 1's gain to every channel")
        self.btn_pk_est = QtWidgets.QPushButton("Estimate from region")
        self.btn_pk_est.setToolTip("For each channel, G = slope of PeakMinAngle vs TirAngle inside the "
                                   "Statistics region. Place the region over a pure bulk change "
                                   "(e.g. a DMSO or buffer step with no binding).")
        self.btn_pk_all.clicked.connect(self._pk_all)
        self.btn_pk_est.clicked.connect(self._pk_estimate)
        self.pk_spins = []
        for c in range(self.s.n_channels):
            lab = QtWidgets.QLabel(f"G  Ch{c + 1}")
            ic = QtWidgets.QLabel()
            ic.setPixmap(swatch_icon(ch_color(c)).pixmap(10, 10))
            box = QtWidgets.QWidget()
            hb = QtWidgets.QHBoxLayout(box)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(6)
            hb.addWidget(ic)
            hb.addWidget(lab)
            lab = box
            lab.setToolTip(self.s.labels[c])
            sp = FloatEdit(self.s.pure_gain.get(c, 1.0), -100, 100, 4, 0.01)
            sp.setToolTip(f"{self.s.labels[c]}:  PureKinetics = PeakMinAngle − G × TirAngle")
            sp.valueChanged.connect(lambda v, ch=c: self._pk_gain(ch, v))
            self.pk_form.addRow(lab, sp)
            self.pk_spins.append(sp)
        hb = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(hb)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.btn_pk_all)
        hl.addWidget(self.btn_pk_est)
        self.pk_form.addRow(hb)

    def _pk_gain(self, ch, v):
        if self.s:
            self.s.pure_gain[ch] = float(v)
            self.redraw_rescale()

    def _pk_all(self):
        if not self.pk_spins:
            return
        g = self.pk_spins[0].value()
        for sp in self.pk_spins[1:]:
            sp.blockSignals(True)
            sp.setValue(g)
            sp.blockSignals(False)
        for c in range(len(self.pk_spins)):
            self.s.pure_gain[c] = g
        self.redraw_rescale()

    def _pk_estimate(self):
        """G_c = slope of PeakMinAngle vs TirAngle in the statistics region (bulk response ratio)."""
        if self.s is None:
            return
        if not self.cb_region.isChecked():
            self.cb_region.setChecked(True)
            info(self, "Drag the blue Statistics region over a pure bulk change (for example a DMSO or "
                       "buffer step on a surface without binding), then press Estimate again.")
            return
        a, b = self.region.getRegion()
        t = (self.s.time_s - self.t_zero) / self.tu()
        m = (t >= a) & (t <= b)
        msg = []
        for c, sp in enumerate(self.pk_spins):
            pk = np.asarray(self.s.series("PeakMinAngle", c), float)
            tir = np.asarray(self.s.series("TirAngle", c), float)
            if self.cb_despike.isChecked():
                bm = self.s.bad_mask(c)
                pk, tir = despike(pk, bm), despike(tir, bm)
            ok = m & np.isfinite(pk) & np.isfinite(tir)
            if ok.sum() < 5 or np.ptp(tir[ok]) < 1e-4:
                msg.append(f"Ch{c + 1}: TIR barely changes in the region; gain kept")
                continue
            g = float(np.polyfit(tir[ok], pk[ok], 1)[0])
            sp.blockSignals(True)
            sp.setValue(g)
            sp.blockSignals(False)
            self.s.pure_gain[c] = g
            r = np.corrcoef(tir[ok], pk[ok])[0, 1]
            msg.append(f"Ch{c + 1}: G = {g:.4f}  (r = {r:.3f}, ΔTIR = {np.ptp(tir[ok]) * 1000:.1f} mdeg)")
        self.redraw_rescale()
        info(self, "PureKinetics gains from the region:" + chr(10) + chr(10).join(msg))

    def _fixed_changed(self, v):
        if self.s:
            self.s.fixed_angle = v
            self.redraw_rescale()

    def _fixed_sf(self):
        if self.s and self.s.params and not self.s.fixed_only:
            ch = (self.chk_ch.selected() or [0])[0]
            sf = float(np.nanmedian(self.s.params[ch]["SteepestFallAngle"][:5]))
            self.sp_fixed.setValue(sf)
            self.cmb_p1.setCurrentText("FixedAngleIntensity")

    def _zero_t(self):
        if self.s:
            self._shift_time(self.t_zero + self.cursor.value() * self.tu())

    def _reset_t(self):
        if self.s:
            self._shift_time(0.0)

    # -------------------------------------------------------------- offsets
    def auto_offset(self):
        if self.s is None:
            return
        name = self.cmb_p1.currentText()
        tc = self.cursor.value()
        for c in range(self.s.n_channels):
            t, y = self.processed(name, c, apply_offset=False)
            i = int(np.argmin(np.abs(t - tc)))
            lo, hi = max(0, i - 2), min(len(y), i + 3)
            v = np.nanmean(y[lo:hi])
            self.offsets[c] = -float(v) if np.isfinite(v) else 0.0
        self._fill_offsets()
        self.redraw()

    def clear_offsets(self):
        if self.s is None:
            return
        self.offsets = {c: 0.0 for c in range(self.s.n_channels)}
        self._fill_offsets()
        self.redraw()

    def _fill_offsets(self):
        self.tbl_off.blockSignals(True)
        for c in range(self.s.n_channels):
            self.tbl_off.setItem(c, 1, QtWidgets.QTableWidgetItem(f"{self.offsets[c]:.6g}"))
        self.tbl_off.blockSignals(False)

    def _offset_edited(self, it):
        if it.column() == 1:
            try:
                self.offsets[it.row()] = float(it.text())
            except ValueError:
                pass
            self.redraw()

    # ------------------------------------------------------------- stats
    def _region_toggled(self, on):
        self.region.setVisible(on)
        self.tbl_stats.setVisible(on)
        if on and self.s is not None:
            vr = self.plot1.getPlotItem().vb.viewRange()[0]
            w = vr[1] - vr[0]
            self.region.setRegion([vr[0] + 0.4 * w, vr[0] + 0.6 * w])
        self.update_stats()

    def update_stats(self):
        if not self.cb_region.isChecked() or self.s is None or not self.s.has_sensorgram:
            return
        a, b = self.region.getRegion()
        name = self.cmb_p1.currentText()
        chans = self.visible_channels()
        self.tbl_stats.setRowCount(len(chans))
        for r, c in enumerate(chans):
            t, y = self.processed(name, c)
            m = (t >= a) & (t <= b) & np.isfinite(y)
            vals = ["-"] * 5
            if m.sum() >= 2:
                tt, yy = t[m], y[m]
                slope = np.polyfit(tt * self.tu() / 60.0, yy, 1)[0]
                vals = [f"{np.mean(yy):.6g}", f"{yy[-1] - yy[0]:.6g}", f"{slope:.4g}",
                        f"{noise_rms(yy, min(20, max(3, m.sum() // 5))):.3g}", str(int(m.sum()))]
            self.tbl_stats.setItem(r, 0, QtWidgets.QTableWidgetItem(f"ch{c + 1}"))
            for k, v in enumerate(vals):
                self.tbl_stats.setItem(r, k + 1, QtWidgets.QTableWidgetItem(v))

    # ------------------------------------------------------------- export
    def _export_cols(self, all_params=False):
        s = self.s
        tu = self.cmb_time.currentText()
        hdr = [f"Time ({tu})"]
        t0 = (s.time_s - self.t_zero) / self.tu()
        cols = [t0]
        names = (self.s.available_series() + (["PeakMinIntensity-TirIntensity"] if self.s.params else [])) if all_params else [self.cmb_p1.currentText()] + (
            [self.cmb_p2.currentText()] if self.cb_double.isChecked() else [])
        for name in names:
            for c in self.visible_channels():
                _, y = self.processed(name, c)
                hdr.append(f"{name} {s.labels[c]} ({self.scale_for(name)[1]})")
                cols.append(y)
        return hdr, cols

    def export_data(self):
        if self.s is None:
            return
        fn, flt = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export sensorgram", os.path.splitext(self.s.m.path)[0] + "_sensorgram.csv",
            "CSV (*.csv);;Tab-separated (*.txt);;Excel workbook (*.xlsx)")
        if not fn:
            return
        r = QtWidgets.QMessageBox.question(self, "Export", "Export ALL parameters (Yes) or only the displayed graph(s) (No)?")
        allp = r == QtWidgets.QMessageBox.Yes
        hdr, cols = self._export_cols(allp)
        from .export_all import processing_text
        vis = ", ".join(self.s.labels[c] for c in self.visible_channels())
        meta = exporters.meta_header(self.s.m.path, vis, processing_text(self))
        tbl = [(None, hdr, exporters.cols_to_rows(cols))]
        if fn.lower().endswith(".xlsx"):
            ev = self.s.m.events
            sheets = {"Sensorgram": {"meta": meta, "tables": tbl},
                      "Events": {"meta": meta, "tables": [(None, ["Time (s)", "Time (min)", "Comment", "Sample", "Concentration",
                                                                  "Unit", "Flow (µL/min)", "Valves"],
                                                           [[e.time_s, e.time_s / 60, e.comment, e.sample, e.concentration,
                                                             e.conc_unit, e.flow_ul_min, e.flow_channels] for e in ev])]}}
            exporters.write_workbook(fn, sheets)
        else:
            exporters.write_tables_csv(fn, tbl, meta)
        info(self, f"Saved {fn}")

    def copy_data(self):
        hdr, cols = self._export_cols(False)
        arrays_to_clipboard(hdr, cols)
