"""Events page: quick overview of every event, numbered and colour-coded."""
from __future__ import annotations

import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .. import exporters
from ..events import valve_state
from .common import ch_color, make_plot, info, table_to_clipboard, fmt_time
from .event_lane import CodeLegend, EventLane, EventList
from .timeplot import make_time_plot
from ..analysis import despike


class EventsTab(QtWidgets.QWidget):
    addNoteRequested = QtCore.Signal()
    editCodesRequested = QtCore.Signal()

    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.s = None

        self.lbl_summary = QtWidgets.QLabel("")
        self.lbl_summary.setWordWrap(True)
        self.legend = CodeLegend(hub, columns=4)
        self.legend.editRequested.connect(self.editCodesRequested)
        self.ed_filter = QtWidgets.QLineEdit()
        self.ed_filter.setPlaceholderText("Search comment, sample, code…")
        self.ed_filter.setClearButtonEnabled(True)
        self.btn_note = QtWidgets.QPushButton("Add note…")
        self.btn_csv = QtWidgets.QPushButton("Export events…")
        self.btn_copy = QtWidgets.QPushButton("Copy table")

        self.plot = make_time_plot("Time (min)", "PeakMinAngle (deg)", legend=False)
        self.plot.setMinimumHeight(140)
        self.lane = EventLane(hub, [self.plot], lambda t: t / 60.0)
        self.list = EventList(hub, full=True)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.ed_filter, 1)
        top.addWidget(self.btn_note)
        top.addWidget(self.btn_csv)
        top.addWidget(self.btn_copy)

        ov = QtWidgets.QWidget()
        ol = QtWidgets.QVBoxLayout(ov)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(0)
        ol.addWidget(self.lane)
        ol.addWidget(self.plot, 1)

        vs = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        vs.addWidget(ov)
        vs.addWidget(self.list)
        vs.setSizes([260, 600])

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.lbl_summary)
        lay.addWidget(self.legend)
        lay.addLayout(top)
        lay.addWidget(vs, 1)
        hint = QtWidgets.QLabel("Click a row or badge to highlight it · double-click / click a badge for details "
                                "and actions (show SPR curve, zoom sensorgram, t = 0, cut injection)")
        hint.setObjectName("Hint")
        lay.addWidget(hint)

        self.ed_filter.textChanged.connect(self.list.set_filter)
        self.btn_note.clicked.connect(self.addNoteRequested)
        self.btn_csv.clicked.connect(self.export)
        self.btn_copy.clicked.connect(lambda: table_to_clipboard(self.list))
        hub.changed.connect(self._summary)

    def set_session(self, s):
        self.s = s
        self.plot.clear()
        if s.has_sensorgram:
            t = s.time_s / 60
            name = "PeakMinAngle" if s.params else "FixedAngleIntensity"
            self.plot.setLabel("left", f"{name} ({'deg' if s.params else 'R'})")
            for c in range(s.n_channels):
                self.plot.plot(t, despike(s.series(name, c), s.bad_mask(c)), pen=pg.mkPen(ch_color(c), width=1))
            self.plot.enableAutoRange()
        self.lane.rebuild()
        self._summary()

    def _summary(self):
        items = self.hub.items
        if not items:
            self.lbl_summary.setText("<i>No events in this file.</i>")
            return
        inj = [it for it in items if it["code"].code == "INJ"]
        samples = sorted({it["ev"].sample.strip() for it in inj if it["ev"].sample.strip() not in ("", "-")})
        span = items[-1]["ev"].time_s - items[0]["ev"].time_s
        txt = (f"<b>{len(items)} events</b> over {fmt_time(span)} · <b>{len(inj)} injections</b>")
        if samples:
            txt += " · samples: " + ", ".join(samples[:12]) + ("…" if len(samples) > 12 else "")
        self.lbl_summary.setText(txt)

    def center(self, idx):
        x = self.hub.items[idx]["ev"].time_s / 60
        vb = self.plot.getPlotItem().vb
        a, b = vb.viewRange()[0]
        if not (a <= x <= b):
            w = b - a
            vb.setXRange(x - w / 2, x + w / 2, padding=0)

    def export(self):
        if self.s is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export events",
                                                      os.path.splitext(self.s.m.path)[0] + "_events.csv",
                                                      "CSV (*.csv);;Excel (*.xlsx)")
        if not fn:
            return
        its = self.hub.items
        vs = [valve_state(it["ev"]) for it in its]
        hdr = ["#", "Code", "Type", "Time (s)", "Time (min)", "Description", "Sample", "Conc", "Unit",
               "Flow (uL/min)", "Injection valve", "Inlet valve", "Outlet valve", "Comment"]
        cols = [[it["num"] for it in its], [it["code"].code for it in its], [it["code"].name for it in its],
                [it["ev"].time_s for it in its], [it["ev"].time_s / 60 for it in its],
                [it["summary"] for it in its], [it["ev"].sample for it in its],
                [it["ev"].concentration for it in its], [it["ev"].conc_unit for it in its],
                [it["ev"].flow_ul_min if it["ev"].flow_ul_min is not None else np.nan for it in its],
                [v.get("Injection Valve", "") for v in vs], [v.get("Inlet Valve", "") for v in vs],
                [v.get("Outlet Valve", "") for v in vs], [it["ev"].comment for it in its]]
        meta = exporters.meta_header(self.s.m.path, extra=[f"{len(its)} events"])
        tbl = [(None, hdr, exporters.cols_to_rows(cols))]
        if fn.lower().endswith(".xlsx"):
            exporters.write_workbook(fn, {"Events": {"meta": meta, "tables": tbl}})
        else:
            exporters.write_tables_csv(fn, tbl, meta)
        info(self, f"Saved {fn}")
