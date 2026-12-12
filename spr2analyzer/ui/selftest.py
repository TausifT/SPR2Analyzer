"""Hidden smoke test: ``SPR2 Analyzer.exe --selftest <file.spr2> <outdir>`` (also ``python -m spr2analyzer``).

Loads the file, visits every page, exercises the main actions, writes Export all (workbook + CSVs),
graph images and a saved analysis to ``outdir``, checks the workbook with openpyxl and exits 0 when
everything passed. The log is printed and written to ``outdir/selftest.log`` (a windowed build has no
console)."""
from __future__ import annotations

import os
import sys
import time
import traceback

from PySide6 import QtCore, QtWidgets

from .. import __version__


class _Log:
    def __init__(self, fn):
        self.fn = fn
        self.lines = []
        self.failed = 0

    def __call__(self, msg):
        self.lines.append(msg)
        for stream in (sys.stdout,):
            if stream is not None:
                try:
                    print(msg, file=stream, flush=True)
                except Exception:  # noqa: BLE001
                    pass
        with open(self.fn, "a", encoding="utf-8") as f:
            f.write(msg + "\n")

    def check(self, name, fn):
        t = time.perf_counter()
        try:
            r = fn()
            self(f"PASS  {name}  ({time.perf_counter() - t:.2f} s){'  ' + str(r) if r not in (None, True) else ''}")
            return r
        except Exception as e:  # noqa: BLE001
            self.failed += 1
            self(f"FAIL  {name}: {e}\n{traceback.format_exc()}")
            return None


def _pump(app, sec=0.05):
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.005)


def _no_dialogs():
    """Message boxes and file dialogs must not block an unattended run."""
    mb = QtWidgets.QMessageBox
    mb.information = staticmethod(lambda *a, **k: mb.Ok)
    mb.warning = staticmethod(lambda *a, **k: mb.Ok)
    mb.critical = staticmethod(lambda *a, **k: mb.Ok)
    mb.question = staticmethod(lambda *a, **k: mb.No)
    mb.exec = lambda self, *a: 0
    QtWidgets.QDialog.exec = lambda self, *a: 0
    QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    QtWidgets.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))


def run_selftest(app, w, spr2, outdir) -> int:
    os.makedirs(outdir, exist_ok=True)
    logf = os.path.join(outdir, "selftest.log")
    if os.path.exists(logf):
        os.remove(logf)
    log = _Log(logf)
    log(f"SPR2 Analyzer {__version__} self test - frozen={bool(getattr(sys, 'frozen', False))} "
        f"python={sys.version.split()[0]} platform={sys.platform}")
    log(f"file: {spr2}")
    log(f"output: {outdir}")
    _no_dialogs()
    w._selftest = True
    w.resize(1400, 900)
    w.show()
    _pump(app, 0.2)

    def load():
        if not os.path.isfile(spr2):
            raise FileNotFoundError(spr2)
        w.open_file(spr2)
        t0 = time.perf_counter()
        while (w.s is None or (w.loader is not None and w.loader.isRunning())) and time.perf_counter() - t0 < 600:
            _pump(app, 0.05)
        _pump(app, 0.5)
        if w.s is None:
            raise RuntimeError("file did not load")
        s = w.s
        return f"{s.n_scans} scans, {s.n_channels} channels, {len(s.m.events)} events, fixed_only={s.fixed_only}"
    if log.check("load measurement", load) is None:
        return _finish(log, app, w)

    def pages():
        names = []
        for i in range(w.tabs.count()):
            w.tabs.setCurrentIndex(i)
            _pump(app, 0.15)
            names.append(w.tabs.tabText(i).replace("&&", "&"))
        return ", ".join(names)
    log.check("visit every page", pages)

    def sensorgram():
        sg = w.sg
        w.tabs.setCurrentWidget(sg)
        for name in w.s.available_series()[:16]:
            sg.cmb_p1.setCurrentText(name)
            _pump(app, 0.01)
        sg.cmb_p1.setCurrentIndex(0)
        if not w.s.fixed_only:
            sg.cb_double.setChecked(True)
            _pump(app, 0.05)
            sg.cb_double.setChecked(False)
        if w.s.n_channels > 1:
            sg.cmb_ref.setCurrentIndex(1)
            _pump(app, 0.05)
            sg.cmb_ref.setCurrentIndex(0)
        sg.auto_offset()
        sg.clear_offsets()
        sg.cb_region.setChecked(True)
        _pump(app, 0.05)
        return f"{len(w.s.available_series())} series"
    log.check("sensorgram operations", sensorgram)

    def curves():
        ct = w.curves
        w.tabs.setCurrentWidget(ct)
        if w.s.n_scans > 2:
            ct.select_scan(w.s.n_scans // 2)
            ct.cb_compare.setChecked(True)
        for i in range(ct.cmb_y.count()):
            ct.cmb_y.setCurrentIndex(i)
            _pump(app, 0.02)
        ct.cmb_y.setCurrentIndex(0)
        return f"{len(ct._scans_for_export())} scan(s) selected"
    log.check("SPR curves page", curves)

    def adv_export():
        ex = w.exp
        w.tabs.setCurrentWidget(ex)
        ex.add_all_events()
        n = len(ex.collected)
        if n:
            ex.btn_edit.setChecked(True)
            ex.btn_edit.setChecked(False)
            ex._zoom()
            ex._zoom()
            ex._to_kin()
        return f"{n} injections collected"
    log.check("advanced export / send to kinetics", adv_export)

    def kinetics():
        k = w.kin
        w.tabs.setCurrentWidget(k)
        if len(k.curves) >= 2:
            k.fit()
        _pump(app, 0.05)
        return "multi-cycle fit done" if k.result is not None else "no fit (fewer than 2 curves)"
    log.check("kinetics", kinetics)

    def layer():
        w.tabs.setCurrentWidget(w.layer)
        w.layer.simulate()
        return True
    log.check("layer solver simulate", layer)

    def browser():
        b = w.browser
        b.set_folder(os.path.dirname(spr2), refresh=False)
        b.refresh(wait=True)
        _pump(app, 0.2)
        b.search()
        if b.tbl.rowCount():
            b.tbl.selectRow(0)
            _pump(app, 0.1)
        return f"{len(b.entries)} file(s) indexed, {len(b.shown)} shown"
    log.check("browser index + search + preview", browser)

    def export_all():
        from .export_all import export_all as xa
        stem = os.path.splitext(os.path.basename(spr2))[0]
        fn = os.path.join(outdir, stem + "_export_all.xlsx")
        res = xa(w, fn, os.path.join(outdir, stem + "_csv"))
        return f"{os.path.getsize(fn) / 1e6:.1f} MB, {len(res['csv'])} CSV, rows {res['sheets']}"
    log.check("Export all (xlsx + csv)", export_all)

    def verify():
        from openpyxl import load_workbook
        from .export_all import SHEETS
        stem = os.path.splitext(os.path.basename(spr2))[0]
        wb = load_workbook(os.path.join(outdir, stem + "_export_all.xlsx"), read_only=True)
        missing = [s for s in SHEETS if s not in wb.sheetnames]
        if missing:
            raise AssertionError(f"missing sheets {missing}")
        empty = []
        sizes = []
        for name in SHEETS:
            ws = wb[name]
            n = 0
            for row in ws.iter_rows(values_only=True):
                if any(v not in (None, "") for v in row):
                    n += 1
            sizes.append(f"{name}={n}")
            if n < 3:
                empty.append(name)
        wb.close()
        if empty:
            raise AssertionError(f"empty sheets {empty}")
        return ", ".join(sizes)
    log.check("workbook opens with openpyxl, all sheets non-empty", verify)

    def images():
        from . import export_helpers as eh
        out = []
        for ext in ("png", "svg", "pdf"):
            fn = os.path.join(outdir, f"sensorgram.{ext}")
            eh.save_image(w.sg.plot1, fn)
            if not os.path.isfile(fn) or os.path.getsize(fn) < 200:
                raise AssertionError(f"{fn} not written")
            out.append(ext)
        t = eh.plot_tables(w.sg.plot1)
        eh.save_tables(t, w.sg.plot1, fn=os.path.join(outdir, "sensorgram_graph.csv"))
        eh.save_tables(t, w.sg.plot1, fn=os.path.join(outdir, "sensorgram_graph.xlsx"))
        tt = eh.view_table(w.events.list)
        eh.save_tables([tt], w.events.list, fn=os.path.join(outdir, "events_table.csv"))
        eh.copy_tables([tt], w.events.list)
        if not QtWidgets.QApplication.clipboard().text():
            raise AssertionError("clipboard empty")
        return "images " + "/".join(out) + ", graph and table CSV/XLSX, clipboard"
    log.check("graph/table export helpers", images)

    def project_roundtrip():
        from . import project
        fn = os.path.join(outdir, "selftest.spra")
        project.save(w, fn)
        st = project.load(fn)
        if st.get("spr2") != os.path.basename(spr2):
            raise AssertionError("wrong file in saved analysis")
        return f"{os.path.getsize(fn) / 1e3:.0f} kB"
    log.check("save / load analysis", project_roundtrip)

    return _finish(log, app, w)


def _finish(log, app, w):
    log(f"RESULT: {'OK' if log.failed == 0 else 'FAILED'} ({log.failed} failure(s))")
    try:
        w.close()
        app.processEvents()
    except Exception:  # noqa: BLE001
        pass
    return 0 if log.failed == 0 else 1
