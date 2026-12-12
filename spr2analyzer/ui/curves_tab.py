"""SPR-curve viewer (Data Viewer 'SPR-curve' page)."""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import exporters
from .theme import MOD_KEY, Section, T, primary, pt, section_panel
from .common import (ChannelChecks, Crosshair, ch_color, lighter, make_plot, save_plot_image, info,
                     arrays_to_clipboard)


class ScanModel(QtCore.QAbstractTableModel):
    def __init__(self, session=None):
        super().__init__()
        self.s = session

    def set_session(self, s):
        self.beginResetModel()
        self.s = s
        self.endResetModel()

    def has_init(self):
        return self.s is not None and self.s.m.init_raw is not None

    def rowCount(self, parent=QtCore.QModelIndex()):
        if self.s is None:
            return 0
        return self.s.n_scans + (1 if self.has_init() else 0)

    def columnCount(self, parent=QtCore.QModelIndex()):
        if self.s is None:
            return 0
        return 2 + self.s.n_channels

    def scan_of_row(self, row):
        return row - 1 if self.has_init() else row

    def row_of_scan(self, scan):
        return scan + 1 if self.has_init() else scan

    def headerData(self, sec, orient, role=QtCore.Qt.DisplayRole):
        if role != QtCore.Qt.DisplayRole or orient != QtCore.Qt.Horizontal:
            return None
        if sec == 0:
            return "Scan"
        if sec == 1:
            return "Time (min)"
        return f"Min X ch{sec - 1}"

    def data(self, idx, role=QtCore.Qt.DisplayRole):
        if role not in (QtCore.Qt.DisplayRole, QtCore.Qt.ForegroundRole):
            return None
        sc = self.scan_of_row(idx.row())
        col = idx.column()
        if role == QtCore.Qt.ForegroundRole:
            if col >= 2:
                return QtGui.QBrush(QtGui.QColor(ch_color(col - 2)))
            return None
        if sc < 0:
            return {0: "Init scan", 1: "-"}.get(col, "")
        if col == 0:
            return str(sc)
        if col == 1:
            return f"{self.s.time_s[sc] / 60:.3f}"
        p = self.s.params.get(col - 2)
        if p is None:
            return ""
        v = p["PeakMinAngle"][sc]
        return f"{v:.4f}" if np.isfinite(v) else "-"


class CurvesTab(QtWidgets.QWidget):
    scanSelected = QtCore.Signal(int)
    calibrationRequested = QtCore.Signal(str)      # path of another calibration, "" = file's own

    MARKERS = [("PeakMinAngle", "PeakMinIntensity", "o", "Peak min"),
               ("TirAngle", "TirIntensity", "t", "TIR"),
               ("SteepestFallAngle", "SteepestFallIntensity", "d", "Steepest fall"),
               ("Centroid", None, "+", "Centroid")]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.s = None
        self._busy = False

        self.model = ScanModel()
        self.table = QtWidgets.QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(18)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)

        self.chk_ch = ChannelChecks()
        self.chk_ch.changed.connect(self.redraw)

        self.cb_compare = QtWidgets.QCheckBox("Compare with scan")
        self.sl_compare = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sl_compare.setEnabled(False)
        self.lbl_compare = QtWidgets.QLabel("-")
        self.cb_compare.toggled.connect(self.sl_compare.setEnabled)
        self.cb_compare.toggled.connect(self.redraw)
        self.sl_compare.valueChanged.connect(self._compare_changed)

        self.sp_hist = QtWidgets.QSpinBox()
        self.sp_hist.setRange(0, 200)
        self.sp_hist.setPrefix("History: ")
        self.sp_hist.valueChanged.connect(self.redraw)
        self.cb_first = QtWidgets.QCheckBox("Show first scan")
        self.cb_first.toggled.connect(self.redraw)
        self.cb_init = QtWidgets.QCheckBox("Show init scan")
        self.cb_init.toggled.connect(self.redraw)
        self.cb_markers = QtWidgets.QCheckBox("Show MP-SPR markers")
        self.cb_markers.setChecked(True)
        self.cb_markers.toggled.connect(self.redraw)
        self.cb_fullinit = QtWidgets.QCheckBox("Full init range")
        self.cb_fullinit.setToolTip("Show the whole initial scan range instead of zooming to the AS range")
        self.cb_fullinit.toggled.connect(self.redraw)

        self.cmb_x = QtWidgets.QComboBox()
        self.cmb_x.addItems(["Angle (deg)", "Stepper position"])
        self.cmb_x.currentIndexChanged.connect(self.redraw)
        self.cmb_y = QtWidgets.QComboBox()
        self.cmb_y.addItems(["Reflectance (calibrated)", "Raw file value", "Calibration spectrum (counts)",
                             "Derivative dR/dθ"])
        self.cmb_y.currentIndexChanged.connect(self.redraw)

        self.plot = make_plot("Angle (deg)", "Reflectance")
        self.xy = QtWidgets.QLabel(" ")
        Crosshair(self.plot, self.xy)

        self.btn_dto = QtWidgets.QPushButton("Export .dto…")
        self.btn_dto.setToolTip("Winspall-compatible angle/intensity files, one per scan & channel")
        self.btn_csv = QtWidgets.QPushButton("Export CSV…")
        self.btn_img = QtWidgets.QPushButton("Image…")
        self.btn_copy = QtWidgets.QPushButton("Copy data")
        self.btn_dto.clicked.connect(self.export_dto)
        self.btn_csv.clicked.connect(self.export_csv)
        self.btn_img.clicked.connect(lambda: save_plot_image(self.plot, self, "spr_curves"))
        self.btn_copy.clicked.connect(self.copy_data)
        self.plot.setObjectName("spr_curves")
        self.table.setObjectName("scan_list")

        # "Select calibration": use the calibration of another measurement / calibration file
        self.cb_cal = QtWidgets.QCheckBox("Select calibration")
        self.cb_cal.setToolTip("Convert to reflectance with the calibration spectrum of another .spr2 file or a "
                               "calibration text file (position, counts per channel), e.g. after the instrument "
                               "was re-calibrated")
        self.btn_cal = QtWidgets.QPushButton("Choose…")
        self.btn_cal.setEnabled(False)
        self.lbl_cal = QtWidgets.QLabel("Using the file's own calibration")
        self.lbl_cal.setObjectName("Hint")
        self.lbl_cal.setWordWrap(True)
        self.cb_cal.toggled.connect(self._cal_toggled)
        self.btn_cal.clicked.connect(self.choose_calibration)

        s_scans = Section("Scans", "cv_scans")
        hint = QtWidgets.QLabel(f"{MOD_KEY}/Shift-click to select several")
        hint.setObjectName("Hint")
        s_scans.addWidget(hint)
        self.table.setMinimumHeight(280)
        s_scans.addWidget(self.table, 1)
        s_cmp = Section("Compare && history", "cv_compare")
        g = QtWidgets.QGridLayout()
        g.addWidget(self.cb_compare, 0, 0)
        g.addWidget(self.lbl_compare, 0, 1)
        g.addWidget(self.sl_compare, 1, 0, 1, 2)
        g.addWidget(self.sp_hist, 2, 0)
        g.addWidget(self.cb_first, 2, 1)
        g.addWidget(self.cb_init, 3, 0)
        g.addWidget(self.cb_fullinit, 3, 1)
        s_cmp.addLayout(g)
        s_cal = Section("Calibration", "cv_calib")
        cl = QtWidgets.QHBoxLayout()
        cl.addWidget(self.cb_cal, 1)
        cl.addWidget(self.btn_cal)
        s_cal.addLayout(cl)
        s_cal.addWidget(self.lbl_cal)
        s_exp = Section("Export", "cv_export")
        bl = QtWidgets.QGridLayout()
        bl.addWidget(primary(self.btn_dto), 0, 0, 1, 3)
        bl.addWidget(self.btn_csv, 1, 0)
        bl.addWidget(self.btn_img, 1, 1)
        bl.addWidget(self.btn_copy, 1, 2)
        s_exp.addLayout(bl)
        left = section_panel(s_scans, s_cmp, s_cal, s_exp, stretch=False)

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.chk_ch, 1)
        top.addWidget(self.cb_markers)
        top.addWidget(QtWidgets.QLabel("X:"))
        top.addWidget(self.cmb_x)
        top.addWidget(QtWidgets.QLabel("Y:"))
        top.addWidget(self.cmb_y)
        rl.addLayout(top)
        rl.addWidget(self.plot, 1)
        self.lbl_params = QtWidgets.QLabel("")
        self.lbl_params.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.lbl_params.setWordWrap(True)
        rl.addWidget(self.lbl_params)
        rl.addWidget(self.xy)

        sp = QtWidgets.QSplitter()
        sp.addWidget(left)
        sp.addWidget(right)
        sp.setStretchFactor(1, 1)
        left.setMinimumWidth(360)
        sp.setSizes([340, 900])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(sp)

    # ------------------------------------------------------------------ data
    def set_session(self, s):
        self.s = s
        self.cb_cal.blockSignals(True)
        self.cb_cal.setChecked(bool(s.calibration_source))
        self.cb_cal.blockSignals(False)
        self.btn_cal.setEnabled(bool(s.calibration_source))
        self.lbl_cal.setText(f"Calibration from {os.path.basename(s.calibration_source)}" if s.calibration_source
                             else "Using the file's own calibration")
        self.model.set_session(s)
        self.table.selectionModel().selectionChanged.connect(self._sel_changed)
        self.chk_ch.set_channels(s.labels)
        self.sl_compare.setRange(0, max(0, s.n_scans - 1))
        self.sl_compare.setValue(0)
        if s.n_scans:
            self.table.selectRow(self.model.row_of_scan(0))
        elif self.model.has_init():
            self.table.selectRow(0)
        self.redraw()

    def refresh(self):
        self.model.set_session(self.s)
        self.table.selectionModel().selectionChanged.connect(self._sel_changed)
        self.redraw()

    def _cal_toggled(self, on):
        self.btn_cal.setEnabled(on)
        if on:
            if not self.choose_calibration():
                self.cb_cal.blockSignals(True)
                self.cb_cal.setChecked(False)
                self.cb_cal.blockSignals(False)
                self.btn_cal.setEnabled(False)
        elif self.s is not None and self.s.calibration_source:
            self.calibrationRequested.emit("")

    def choose_calibration(self):
        if self.s is None:
            return False
        d = os.path.dirname(self.s.calibration_source or self.s.m.path)
        if os.path.isdir(r"C:\SPR-Navi\Config\Calib") and not self.s.calibration_source:
            d = r"C:\SPR-Navi\Config\Calib"
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select calibration", d,
            "Measurement or calibration file (*.spr2 *.txt *.csv *.dat *.cal);;All files (*)")
        if not fn:
            return False
        self.calibrationRequested.emit(fn)
        return True

    def selected_scans(self):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.model.scan_of_row(r) for r in rows]

    def select_scan(self, scan, compare=False):
        if self.s is None:
            return
        if compare:
            self.cb_compare.setChecked(True)
            self.sl_compare.setValue(max(0, scan))
        else:
            r = self.model.row_of_scan(scan)
            self.table.selectRow(r)
            self.table.scrollTo(self.model.index(r, 0))

    def _sel_changed(self, *a):
        sc = self.selected_scans()
        if sc:
            self.scanSelected.emit(sc[-1])
        self.redraw()

    def _compare_changed(self, v):
        if self.s is not None and self.s.n_scans:
            self.lbl_compare.setText(f"#{v}  t = {self.s.time_s[v] / 60:.2f} min")
        self.redraw()

    # ------------------------------------------------------------------ plot
    def _curve(self, scan, ch):
        s = self.s
        ymode = self.cmb_y.currentIndex()
        if scan < 0:
            th = s.init_theta[ch]
            pos = s.m.init_pos
            raw = s.m.init_raw[ch].astype(float)
            cal = s.init_cal[ch] if s.init_cal is not None else None
        else:
            th = s.theta[ch]
            pos = s.m.pos
            raw = s.m.raw[scan, ch].astype(float)
            cal = s.cal[ch] if s.cal is not None else None
        x = th if self.cmb_x.currentIndex() == 0 else pos
        if ymode == 1:
            y = raw
        elif ymode == 2:
            y = cal if cal is not None else np.full_like(raw, np.nan)
        else:
            y = raw * 10000.0 / cal if (cal is not None and s.normalize) else raw
            if ymode == 3:
                y = np.gradient(y, th)
        return x, y

    def redraw(self):
        if self.s is None or self._busy:
            return
        s = self.s
        p = self.plot
        p.clear()
        p.addLegend(offset=(-10, 10), labelTextSize=pt(9))
        chans = self.chk_ch.selected()
        sel = self.selected_scans()[-60:]
        xm = self.cmb_x.currentIndex()
        ymode = self.cmb_y.currentIndex()
        p.setLabel("bottom", "Angle (deg)" if xm == 0 else "Stepper position (steps)")
        p.setLabel("left", ["Reflectance", "File value (normalised counts)", "Calibration counts",
                            "dR/dθ (1/deg)"][ymode])

        if ymode == 2:
            for c in chans:
                if s.m.calib_counts is None:
                    break
                cal_pos = s.m.calib_pos
                x = s.angle_model.angle(cal_pos, c) if xm == 0 else cal_pos
                p.plot(x, s.m.calib_counts[c], pen=pg.mkPen(ch_color(c), width=1.5), name=f"{s.labels[c]} calib")
            return

        extra = []
        if self.cb_init.isChecked() and s.m.init_raw is not None:
            extra.append((-1, "init", QtCore.Qt.DotLine))
        if self.cb_first.isChecked() and s.n_scans:
            extra.append((0, "first", QtCore.Qt.DashLine))
        if sel and self.sp_hist.value() > 0 and sel[-1] >= 0:
            last = sel[-1]
            for k in range(1, self.sp_hist.value() + 1):
                if last - k >= 0:
                    extra.append((last - k, "hist", QtCore.Qt.SolidLine))
        if self.cb_compare.isChecked() and s.n_scans:
            extra.append((self.sl_compare.value(), "compare", QtCore.Qt.SolidLine))

        info_lines = []
        for c in chans:
            col = ch_color(c)
            for scan, kind, style in extra:
                x, y = self._curve(scan, c)
                if kind == "hist":
                    pen = pg.mkPen(lighter(col, 175), width=1)
                    p.plot(x, y, pen=pen)
                else:
                    pen = pg.mkPen(lighter(col, 140), width=1.5, style=style)
                    nm = {"init": "Init", "first": "First", "compare": f"Compare #{scan}"}[kind]
                    p.plot(x, y, pen=pen, name=f"{nm} ch{c + 1}")
            for k, scan in enumerate(sel):
                x, y = self._curve(scan, c)
                width = 2 if k == len(sel) - 1 else 1.2
                name = f"{'Init' if scan < 0 else '#' + str(scan)} {s.labels[c]}" if len(sel) <= 6 else None
                p.plot(x, y, pen=pg.mkPen(col, width=width), name=name)
            # markers for last selected scan
            if sel and self.cb_markers.isChecked() and ymode in (0,) and xm == 0:
                scan = sel[-1]
                pr = self._params_for(scan, c)
                if pr:
                    for ka, ki, sym, nm in self.MARKERS:
                        a = pr.get(ka)
                        if a is None or not np.isfinite(a):
                            continue
                        if ki:
                            yy = pr.get(ki)
                        else:
                            xx, yv = self._curve(scan, c)
                            yy = float(np.interp(a, xx, yv))
                        p.plot([a], [yy], pen=None, symbol=sym, symbolBrush=col, symbolPen=T("plot_bg"), symbolSize=9)
                    info_lines.append(
                        f"<span style='color:{col}'><b>{s.labels[c]}</b></span> "
                        f"PeakMin {pr['PeakMinAngle']:.4f}° ({pr['PeakMinIntensity']:.4f}) · "
                        f"TIR {pr['TirAngle']:.4f}° ({pr['TirIntensity']:.4f}) · "
                        f"Peak−TIR {pr['PeakAngle-TirAngle']:.4f}° · SF {pr['SteepestFallAngle']:.4f}° · "
                        f"Centroid {pr['Centroid']:.4f}° · PW0.25 {pr['PW_0.25_Intensity']:.4f}°")
        self.lbl_params.setText("<br>".join(info_lines))
        if sel and sel[-1] < 0 and not self.cb_fullinit.isChecked() and s.n_scans and xm == 0:
            pass
        if self.cb_fullinit.isChecked():
            p.enableAutoRange()

    def _params_for(self, scan, c):
        s = self.s
        if scan >= 0 and c in s.params:
            return {k: float(v[scan]) for k, v in s.params[c].items()}
        if scan < 0 and s.m.init_raw is not None:
            from ..analysis import compute_parameters
            th, y = s.scan_curve(-1, c)
            pr = compute_parameters(th, y[None, :], s.settings)
            return {k: float(v[0]) for k, v in pr.items()}
        return None

    # ---------------------------------------------------------------- export
    def _scans_for_export(self):
        sc = list(self.selected_scans())
        if self.cb_compare.isChecked():
            sc.insert(0, self.sl_compare.value())
        return sc

    def export_dto(self):
        if self.s is None:
            return
        scans = self._scans_for_export()
        if not scans:
            return
        base, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export .dto files (enter base name)",
            os.path.splitext(self.s.m.path)[0] + "_", "Winspall DTO (*.dto)")
        if not base:
            return
        folder, name = os.path.split(base)
        name = os.path.splitext(name)[0]
        chans = self.chk_ch.selected()
        files = []
        for sc in scans:
            for c in chans:
                x, y = self._curve(sc, c)
                fn = os.path.join(folder, f"{name}scan{'init' if sc < 0 else sc}ch{c}.dto")
                with open(fn, "w", newline="") as f:
                    for a, r in zip(x, y):
                        if np.isfinite(r):
                            f.write(f"{a:.6f}\t{r:.6f}\n")
                files.append(fn)
        info(self, f"Wrote {len(files)} file(s) to\n{folder}")

    def _wide(self):
        cols, hdr = [], []
        xn = "angle (deg)" if self.cmb_x.currentIndex() == 0 else "stepper position (steps)"
        yn = ["reflectance", "raw file value", "calibration counts", "dR/dθ (1/deg)"][self.cmb_y.currentIndex()]
        for sc in self._scans_for_export():
            for c in self.chk_ch.selected():
                x, y = self._curve(sc, c)
                tag = "Init scan" if sc < 0 else f"Scan {sc} (t={self.s.time_s[sc] / 60:.2f} min)"
                hdr += [f"{tag} ch{c + 1} {xn}", f"{tag} ch{c + 1} {yn}"]
                cols += [np.asarray(x, float), np.asarray(y, float)]
        return hdr, cols

    def export_csv(self):
        if self.s is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export curves",
                                                      os.path.splitext(self.s.m.path)[0] + "_curves.csv",
                                                      "CSV (*.csv);;Tab-separated (*.txt);;Excel (*.xlsx)")
        if not fn:
            return
        hdr, cols = self._wide()
        if fn.lower().endswith(".xlsx"):
            exporters.write_workbook(fn, {"SPR curves": {"meta": self._meta(), "tables": [
                (None, hdr, exporters.cols_to_rows(cols))]}})
        else:
            exporters.write_tables_csv(fn, [(None, hdr, exporters.cols_to_rows(cols))], self._meta())
        info(self, f"Saved {fn}")

    def _meta(self):
        cal = self.s.calibration_source or "file's own calibration"
        return exporters.meta_header(self.s.m.path, ", ".join(self.s.labels[c] for c in self.chk_ch.selected()),
                                     f"calibration: {cal}; normalised: {self.s.normalize}")

    def copy_data(self):
        hdr, cols = self._wide()
        arrays_to_clipboard(hdr, cols)
