"""Offscreen tests of the main window: load, every page, Export all, saved analysis, fixed-angle files."""
import os
import time

import numpy as np
import pytest
from openpyxl import load_workbook

from synth import write_spr2


def _wait(app, cond, timeout=60):
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        app.processEvents()
        time.sleep(0.01)
    for _ in range(30):
        app.processEvents()
    assert cond()


@pytest.fixture
def window(qapp):
    from PySide6 import QtWidgets
    from spr2analyzer.ui.main_window import MainWindow
    from spr2analyzer.ui.selftest import _no_dialogs
    _no_dialogs()
    w = MainWindow()
    w._selftest = True
    w.resize(1300, 850)
    w.show()
    yield w
    w._dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _open(qapp, w, fn):
    w.open_file(fn)
    _wait(qapp, lambda: w.s is not None and os.path.samefile(w.s.m.path, fn)
          and not (w.loader and w.loader.isRunning()) and not w._mark_clean_after)


def test_load_pages_and_export_all(qapp, window, spr2_file, tmp_path):
    from spr2analyzer.ui import export_all as xa
    w = window
    _open(qapp, w, spr2_file)
    assert w.s.n_scans == 40 and w.tabs.currentWidget() is w.curves
    for i in range(w.tabs.count()):
        assert w.tabs.isTabEnabled(i)
        w.tabs.setCurrentIndex(i)
        qapp.processEvents()
    w.exp.add_all_events()
    assert len(w.exp.collected) == 2
    w.exp._to_kin()
    res = xa.export_all(w, str(tmp_path / "all.xlsx"), str(tmp_path / "csv"))
    assert len(res["csv"]) == len(xa.SHEETS)
    wb = load_workbook(str(tmp_path / "all.xlsx"), read_only=True)
    assert wb.sheetnames == xa.SHEETS
    sg = list(wb["Sensorgram"].iter_rows(values_only=True))
    meta = [r[0] for r in sg[:8] if r]
    assert any(str(m).startswith("File: synthetic.spr2") for m in meta)
    assert any(str(m).startswith("Processing: reference None") for m in meta)
    hdr = next(r for r in sg if r and r[0] == "Time (s)")
    assert "PeakMinAngle Ch1 FC1 670nm (deg)" in hdr and any("FixedAngleIntensity" in str(h) for h in hdr)
    assert sum(1 for r in sg if r and isinstance(r[0], (int, float))) == 40
    ev = list(wb["Events"].iter_rows(values_only=True))
    assert sum(1 for r in ev if r and isinstance(r[0], int)) == 4
    for name in xa.SHEETS:
        assert sum(1 for _ in wb[name].iter_rows()) >= 3, name


def test_context_menus_everywhere(qapp, window, spr2_file):
    import pyqtgraph as pg
    from PySide6 import QtWidgets
    from spr2analyzer.ui import export_helpers as eh
    w = window
    _open(qapp, w, spr2_file)
    tables = [v for v in w.findChildren(QtWidgets.QAbstractItemView)
              if isinstance(v, (QtWidgets.QTableView, QtWidgets.QTreeView)) and not eh._inside_combo(v)]
    assert tables and all(getattr(v, "_export_menu", False) for v in tables)
    plots = [p for p in w.findChildren(pg.PlotWidget) if type(p).__name__ != "EventLane"]
    assert len(plots) >= 10 and all(getattr(p, "_export_menu", False) for p in plots)
    t = eh.plot_tables(w.sg.plot1)
    assert t and t[0][1][0].startswith("Time") and len(t[0][2]) == 40
    _, hdr, rows = eh.view_table(w.curves.table)
    assert hdr[0] == "Scan" and len(rows) == 41
    eh.copy_tables([eh.view_table(w.info_tree)], w.info_tree)
    assert "Measurement" in QtWidgets.QApplication.clipboard().text()


def test_image_exports(qapp, window, spr2_file, tmp_path):
    from spr2analyzer.ui import export_helpers as eh
    w = window
    _open(qapp, w, spr2_file)
    w.tabs.setCurrentWidget(w.sg)
    qapp.processEvents()
    for ext in ("png", "svg", "pdf"):
        fn = str(tmp_path / f"g.{ext}")
        eh.save_image(w.sg.plot1, fn)
        assert os.path.getsize(fn) > 500
    eh.save_image(w.sg.plot_area, str(tmp_path / "area.pdf"))
    assert os.path.getsize(tmp_path / "area.pdf") > 500


def test_project_roundtrip(qapp, window, spr2_file, tmp_path):
    from spr2analyzer.ui import project
    w = window
    _open(qapp, w, spr2_file)
    w.sg.cmb_p1.setCurrentText("TirAngle")
    w.sg.offsets[1] = 0.25
    w.sg._fill_offsets()
    w.sg.sp_smooth.setValue(3)
    w.exp.add_all_events()
    fn = str(tmp_path / "a.spra")
    project.save(w, fn)
    st = project.load(fn)
    assert st["version"] == project.VERSION and st["spr2"] == "synthetic.spr2"
    # change everything, then restore
    w.sg.cmb_p1.setCurrentText("PeakMinAngle")
    w.sg.clear_offsets()
    w.sg.sp_smooth.setValue(1)
    w.exp.clear()
    assert project.restore(w, st)
    assert w.sg.cmb_p1.currentText() == "TirAngle"
    assert w.sg.offsets[1] == pytest.approx(0.25) and w.sg.sp_smooth.value() == 3
    assert len(w.exp.collected) == 2
    assert np.allclose(w.exp.collected[0]["y"], st["export"]["collected"][0]["y"], equal_nan=True)


def test_old_project_tab_index(qapp, window, spr2_file):
    from spr2analyzer.ui import project
    w = window
    _open(qapp, w, spr2_file)
    st = project.capture(w)
    st["version"] = 1
    st["tab"] = 1                          # "Sensorgram" in 1.x (no Browser page)
    project.restore(w, st)
    assert w.tabs.currentWidget() is w.sg


def test_select_calibration_recomputes(qapp, window, spr2_file, tmp_path):
    w = window
    _open(qapp, w, spr2_file)
    other = write_spr2(str(tmp_path / "other.spr2"), n_scans=2, calib_level=20000.0)
    before = w.s.series("PeakMinIntensity", 0).copy()
    w.select_calibration(other)
    _wait(qapp, lambda: not (w.loader and w.loader.isRunning()) and w._pending_state is None)
    assert w.s.calibration_source == other
    assert np.allclose(w.s.series("PeakMinIntensity", 0), before / 2, rtol=1e-3)
    assert "other.spr2" in w.curves.lbl_cal.text()


def test_fixed_angle_file(qapp, window, tmp_path):
    w = window
    fn = write_spr2(str(tmp_path / "fixed.spr2"), n_scans=60, fixed=True)
    _open(qapp, w, fn)
    s = w.s
    assert s.fixed_only and w.tabs.currentWidget() is w.sg
    sg = w.sg
    assert sg.cmb_p1.currentText() == "FixedAngleIntensity"
    assert sg.cmb_p1.isHidden() and sg.cmb_p2.isHidden()          # no Operations list for fixed angle
    items = sg.plot1.getPlotItem().listDataItems()
    assert len(items) == 2
    sg.offsets[1] = 0.5                                           # "Ch2 offset"
    sg.redraw()
    _, y1 = sg.processed("FixedAngleIntensity", 1)
    _, y1r = sg.processed("FixedAngleIntensity", 1, apply_offset=False)
    assert np.allclose(y1 - y1r, 0.5)
    sg.cmb_ref.setCurrentIndex(1)                                 # reference = Ch1
    _, d = sg.processed("FixedAngleIntensity", 1, apply_offset=False)
    assert np.allclose(d, s.series("FixedAngleIntensity", 1) - s.series("FixedAngleIntensity", 0))
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i)
        qapp.processEvents()
    from spr2analyzer.ui import export_all as xa
    res = xa.export_all(w, str(tmp_path / "fa.xlsx"))
    assert res["sheets"]["Sensorgram"] == 60


def test_browser_page(qapp, window, tmp_path):
    w = window
    d = tmp_path / "data"
    d.mkdir()
    write_spr2(str(d / "one.spr2"), n_scans=3, user="Zed")
    write_spr2(str(d / "two.spr2"), n_scans=3, user="Amy", fixed=True)
    b = w.browser
    b.set_folder(str(d), refresh=False)
    b.refresh(wait=True)
    _wait(qapp, lambda: len(b.entries) == 2)
    b.fields["user"].setText("zed")
    b.search()
    assert b.tbl.rowCount() == 1 and "Zed" in b.tbl.item(0, 0).toolTip()
    b.cmb_mode.setCurrentIndex(1)
    b.fields["liquid"].setText("PBS")
    b.search()
    assert b.tbl.rowCount() == 2
    b.clear_search()
    row = next(r for r in range(b.tbl.rowCount()) if b.tbl.item(r, 0).text() == "two.spr2")
    b.tbl.selectRow(row)
    qapp.processEvents()
    assert b.ev_tbl.rowCount() == 4 and b.p_sg.isVisibleTo(b)
    got = []
    b.openRequested.connect(got.append)
    b.open_selected()
    assert got and got[0].endswith("two.spr2")
    w.populate_cache(b.known_files(), wait=True)
    from spr2analyzer import spr2io
    assert all(spr2io.is_cached(f) for f in b.known_files())


def test_selftest_cli(qapp, spr2_file, tmp_path):
    """The hidden --selftest flag used for the frozen exe smoke test."""
    from spr2analyzer.ui.main_window import MainWindow
    from spr2analyzer.ui.selftest import run_selftest
    w = MainWindow()
    rc = run_selftest(qapp, w, spr2_file, str(tmp_path / "st"))
    log = open(tmp_path / "st" / "selftest.log", encoding="utf-8").read()
    assert rc == 0, log
    assert "RESULT: OK" in log


def test_selftest_fixed_angle(qapp, tmp_path):
    """Whole self test on a fixed-angle file (no angular scans)."""
    from spr2analyzer.ui.main_window import MainWindow
    from spr2analyzer.ui.selftest import run_selftest
    fn = write_spr2(str(tmp_path / "fixed.spr2"), n_scans=80, nch=4, fixed=True)
    w = MainWindow()
    rc = run_selftest(qapp, w, fn, str(tmp_path / "st"))
    log = open(tmp_path / "st" / "selftest.log", encoding="utf-8").read()
    assert rc == 0, log
    assert w.sg.cmb_p1.count() == 1 and w.sg.cmb_p1.currentText() == "FixedAngleIntensity"
