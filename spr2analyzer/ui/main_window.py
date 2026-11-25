"""Main application window."""
from __future__ import annotations

import json
import os
import sys
import traceback

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, spr2io
from ..session import Session
from .common import error, info, fmt_time, table_to_clipboard
from .curves_tab import CurvesTab
from .theme import THEMES, MOD_KEY, Section, apply_theme, primary, T
from .event_lane import EventHub, CodeEditor
from .events_tab import EventsTab
from .export_tab import ExportTab
from .kinetics_tab import KineticsTab
from .layer_tab import LayerTab
from .misc_tabs import InstrumentTab, SettingsTab
from . import project
from .sensorgram_tab import SensorgramTab


class Loader(QtCore.QThread):
    progress = QtCore.Signal(float, str)
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, path=None, session=None, use_cache=True):
        super().__init__()
        self.path, self.session, self.use_cache = path, session, use_cache
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            s = self.session
            if s is None:
                m = spr2io.open_measurement(self.path, lambda f: self.progress.emit(0.85 * f, "Reading file…"),
                                            lambda: self._cancel, self.use_cache)
                s = Session(m)
            if s.n_scans:
                s.compute_all(lambda f: self.progress.emit(0.85 + 0.15 * f, "Calculating MP-SPR parameters…"))
            self.done.emit(s)
        except InterruptedError:
            self.failed.emit("")
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"SPR2 Analyzer {__version__}")
        self.resize(1450, 900)
        self.setAcceptDrops(True)
        self.s = None
        self.loader = None
        self.user_notes = []          # notes added in this app (saved with the analysis)
        self.project_fn = None        # .spra file of the current analysis
        self._pending_state = None    # state to restore after a (re)load
        self._opening = False
        self._mark_clean_after = False
        self._saved_sig = None
        self._dirty = False
        self.qs = QtCore.QSettings("SPR2Analyzer", "SPR2Analyzer")
        Section._settings = self.qs

        self.hub = EventHub(self.qs)
        self.tabs = QtWidgets.QTabWidget()
        self.curves = CurvesTab()
        self.sg = SensorgramTab(self.hub)
        self.events = EventsTab(self.hub)
        self.exp = ExportTab(self.sg, self.hub)
        self.kin = KineticsTab(self.sg, self.hub)
        self.layer = LayerTab(self.curves)
        self.instr = InstrumentTab(self.hub)
        self.settings = SettingsTab()
        self.tabs.addTab(self.curves, "SPR Curves")
        self.tabs.addTab(self.sg, "Sensorgram")
        self.tabs.addTab(self.events, "Events")
        self.tabs.addTab(self.exp, "Advanced Export")
        self.tabs.addTab(self.kin, "Kinetics")
        self.tabs.addTab(self.layer, "Layer Solver")
        self.tabs.addTab(self.instr, "Temperature && Flow")
        self.tabs.addTab(self.settings, "Settings")
        self.tabs.setEnabled(False)

        self.welcome = QtWidgets.QLabel(
            "<h2>Open a measurement to begin</h2><p>File ▸ Open (" + MOD_KEY + "+O), the Open button above, "
            "or drag &amp; drop a BioNavis MP-SPR Navi <b>.spr2</b> file here.</p>")
        self.welcome.setObjectName("Welcome")
        self.welcome.setAlignment(QtCore.Qt.AlignCenter)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.tabs)

        # --- header bar: title, file, quick facts, theme, open
        self.header = QtWidgets.QFrame()
        self.header.setObjectName("Header")
        hl = QtWidgets.QHBoxLayout(self.header)
        hl.setContentsMargins(14, 8, 10, 8)
        hl.setSpacing(10)
        title = QtWidgets.QLabel("SPR2 Analyzer")
        title.setObjectName("AppTitle")
        self.lbl_file = QtWidgets.QLabel("No file open")
        self.lbl_file.setObjectName("FileName")
        hl.addWidget(title)
        hl.addSpacing(6)
        hl.addWidget(self.lbl_file)
        self.chips = []
        for _ in range(5):
            c = QtWidgets.QLabel("")
            c.setObjectName("Chip")
            c.setVisible(False)
            hl.addWidget(c)
            self.chips.append(c)
        hl.addStretch(1)
        hl.addWidget(QtWidgets.QLabel("Theme"))
        self.cmb_theme = QtWidgets.QComboBox()
        self.cmb_theme.addItems(list(THEMES))
        self.cmb_theme.setCurrentText(T("name"))
        self.cmb_theme.currentTextChanged.connect(self.set_theme)
        hl.addWidget(self.cmb_theme)
        btn_open = primary(QtWidgets.QPushButton("Open…"))
        btn_open.clicked.connect(self.open_dialog)
        hl.addWidget(btn_open)

        central = QtWidgets.QWidget()
        central.setObjectName("Central")
        cl = QtWidgets.QVBoxLayout(central)
        cl.setContentsMargins(10, 8, 10, 4)
        cl.setSpacing(8)
        cl.addWidget(self.header)
        cl.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # --- docks
        self.info_tree = QtWidgets.QTreeWidget()
        self.info_tree.setHeaderLabels(["Property", "Value"])
        self.info_tree.setColumnWidth(0, 150)
        self.info_tree.setMinimumWidth(300)
        d1 = QtWidgets.QDockWidget("Experiment", self)
        d1.setObjectName("dock_info")
        d1.setWidget(self.info_tree)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, d1)

        self.docks = [d1]

        # --- status
        self.prog = QtWidgets.QProgressBar()
        self.prog.setMaximumWidth(260)
        self.prog.setVisible(False)
        self.status_lbl = QtWidgets.QLabel("")
        self.statusBar().addWidget(self.status_lbl, 1)
        self.statusBar().addPermanentWidget(self.prog)

        # --- menus
        mb = self.menuBar()
        fm = mb.addMenu("&File")
        a = fm.addAction("&Open…", self.open_dialog)
        a.setShortcut(QtGui.QKeySequence.Open)
        self.recent_menu = fm.addMenu("Open &recent")
        fm.addAction("Reload (ignore cache)", self.reload_nocache)
        fm.addSeparator()
        a = fm.addAction("&Save analysis", self.save_project)
        a.setShortcut(QtGui.QKeySequence.Save)
        a.setToolTip("Save every setting, cut, injection table and fit input next to the .spr2 file")
        a = fm.addAction("Save analysis &as…", lambda: self.save_project(ask=True))
        a.setShortcut(QtGui.QKeySequence("Ctrl+Shift+S"))
        fm.addAction("&Load analysis…", self.load_project_dialog)
        fm.addSeparator()
        fm.addAction("Export sensorgram…", lambda: (self.tabs.setCurrentWidget(self.sg), self.sg.export_data()))
        fm.addAction("Export SPR curves (.dto)…", lambda: (self.tabs.setCurrentWidget(self.curves), self.curves.export_dto()))
        fm.addAction("Export experiment summary…", self.export_summary)
        fm.addSeparator()
        fm.addAction("Clear file cache", self.clear_cache)
        fm.addSeparator()
        a = fm.addAction("E&xit", self.close)
        a.setShortcut(QtGui.QKeySequence.Quit)
        vm = mb.addMenu("&View")
        for d in self.docks:
            vm.addAction(d.toggleViewAction())
        vm.addSeparator()
        tm = vm.addMenu("&Theme")
        self.theme_group = QtGui.QActionGroup(self)
        self.theme_actions = {}
        for k, name in enumerate(THEMES):
            act = tm.addAction(("🌙  " if THEMES[name]["dark"] else "☀  ") + name)
            act.setCheckable(True)
            act.setChecked(name == T("name"))
            act.setShortcut(QtGui.QKeySequence(f"Ctrl+Alt+{k + 1}"))
            act.triggered.connect(lambda _=False, n=name: self.set_theme(n))
            self.theme_group.addAction(act)
            self.theme_actions[name] = act
        nxt = tm.addAction("Next theme")
        nxt.setShortcut(QtGui.QKeySequence("Ctrl+T"))
        nxt.triggered.connect(self._next_theme)
        hm = mb.addMenu("&Help")
        hm.addAction("About / file format…", self.about)

        self.curves.scanSelected.connect(self._scan_selected)
        self.sg.sendToExport.connect(lambda: (self.exp.reload(), self.tabs.setCurrentWidget(self.exp)))
        self.exp.sendToKinetics.connect(self._to_kin)
        self.settings.apply.connect(self.recompute)
        self.hub.request.connect(self._event_action)
        self.events.addNoteRequested.connect(self._add_event)
        self.events.editCodesRequested.connect(self._edit_codes)
        self.sg.legend.editRequested.connect(self._edit_codes)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._update_recent()
        self._dirty_timer = QtCore.QTimer(self)
        self._dirty_timer.timeout.connect(self._update_dirty)
        self._dirty_timer.start(1500)
        st = self.qs.value("geometry")
        if st:
            self.restoreGeometry(st)

    # -------------------------------------------------------------- files
    def open_dialog(self):
        d = self.qs.value("lastdir", os.path.expanduser("~"))
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open SPR Navi measurement", d,
                                                      "SPR Navi files (*.spr2 *.SPR2);;All files (*)")
        if fn:
            self.open_file(fn)

    def open_file(self, fn, use_cache=True):
        if self.loader is not None and self.loader.isRunning():
            return
        if not self._maybe_save():
            return
        self._opening = True
        self.qs.setValue("lastdir", os.path.dirname(fn))
        self._add_recent(fn)
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.status_lbl.setText(f"Opening {fn} …")
        self.loader = Loader(fn, use_cache=use_cache)
        self.loader.progress.connect(self._progress)
        self.loader.done.connect(self._loaded)
        self.loader.failed.connect(self._failed)
        self.loader.start()

    def reload_nocache(self):
        if self.s:
            self.open_file(self.s.m.path, use_cache=False)

    def recompute(self):
        if self.s is None:
            return
        if self._pending_state is None:          # keep the analysis through a reprocess
            try:
                self._pending_state = project.capture(self)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.prog.setVisible(True)
        self.loader = Loader(session=self.s)
        self.loader.progress.connect(self._progress)
        self.loader.done.connect(self._loaded)
        self.loader.failed.connect(self._failed)
        self.loader.start()

    def _progress(self, f, msg):
        self.prog.setValue(int(100 * f))
        self.status_lbl.setText(msg)

    def _failed(self, msg):
        self._opening = False
        self._pending_state = None
        self.prog.setVisible(False)
        self.status_lbl.setText("")
        if msg:
            error(self, f"Could not open the file:\n{msg}")

    def _loaded(self, s):
        self.prog.setVisible(False)
        self.s = s
        m = s.m
        self.setWindowTitle(f"SPR2 Analyzer {__version__} — {os.path.basename(m.path)}")
        if m.n_scans == 0:
            msg = "This file contains no angular scans."
            if m.fixed_angle is not None:
                msg += " Fixed-angle data was found but is not yet supported."
            if m.init_raw is not None:
                msg += " The initial scan and calibration are shown."
            info(self, msg)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setEnabled(True)
        self.hub.set_events(m.events)
        self._fill_header()
        for t in (self.curves, self.sg, self.events, self.exp, self.kin, self.layer, self.instr, self.settings):
            try:
                t.set_session(s)
            except Exception:
                traceback.print_exc()
        self._fill_info()
        st, self._pending_state = self._pending_state, None
        if self._opening:
            self._opening = False
            self.user_notes = []
            self.project_fn = None
            self._mark_clean_after = True
            pf = project.project_path(m.path)
            if st is None and os.path.isfile(pf):
                try:
                    st = project.load(pf)
                    self.project_fn = pf
                except Exception as e:  # noqa: BLE001
                    error(self, f"Could not read the saved analysis {pf}:\n{e}")
        QtCore.QTimer.singleShot(0, lambda: self._after_load(st))
        dur = s.time_s[-1] if s.n_scans else 0
        self.status_lbl.setText(f"{os.path.basename(m.path)}: {m.n_scans} scans × {m.n_channels} channels, "
                                f"{len(m.pos) if m.pos is not None else 0} points/scan, duration {fmt_time(dur)}, "
                                f"{len(m.events)} events")

    # ----------------------------------------------------------- docks
    def _fill_info(self):
        m = self.s.m
        s = self.s
        t = self.info_tree
        t.clear()

        def sec(name, items):
            it = QtWidgets.QTreeWidgetItem([name])
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
            for k, v in items:
                QtWidgets.QTreeWidgetItem(it, [str(k), str(v)])
            t.addTopLevelItem(it)
            it.setExpanded(True)
            return it

        h = m.header
        sec("Measurement", [(k, v) for k, v in h.items() if not k.startswith("_")] +
            [("file", os.path.basename(m.path)), ("scans", m.n_scans),
             ("duration", fmt_time(s.time_s[-1]) if m.n_scans else "-"),
             ("mean scan interval (s)", f"{np.mean(np.diff(s.time_s)):.2f}" if m.n_scans > 1 else "-")])
        if m.pos is not None:
            a0 = [s.theta[c][0] for c in range(s.n_channels)]
            a1 = [s.theta[c][-1] for c in range(s.n_channels)]
            sec("Scan geometry", [("stepper range", f"{m.pos[0]:.0f} – {m.pos[-1]:.0f}"),
                                  ("step", f"{m.pos[1] - m.pos[0]:.0f}"), ("points", len(m.pos)),
                                  ("angle range", f"{min(a0):.3f} – {max(a1):.3f}°"),
                                  ("resolution", f"{np.median(np.diff(s.theta[0])):.5f}°/pt")])
        chs = []
        for c in range(s.n_channels):
            chs.append((s.labels[c], f"λ={s.angle_model.wavelengths[c]:.0f} nm, n_prism={s.angle_model.n(c):.5f}, "
                                     f"TIR calib pos={s.angle_model.tir_pos[c]:.0f}"))
        sec("Channels", chs)
        sec("Calibration", [(k, v) for k, v in m.calib_attrs.items()])
        hw = m.prm_sets.get("P2000", [])
        sec("Hardware info (P2000)", [(f"[{i}]", v) for i, v in enumerate(hw) if v.strip()])
        sec("Temperature controllers", [(k, ", ".join(f"{a}={b}" for a, b in v.items()))
                                        for k, v in m.temp_ctrl_consts.items()])
        it = sec("Parameter sets", [(k, ";".join(v[:24]) + ("…" if len(v) > 24 else "")) for k, v in m.prm_sets.items()])
        it.setExpanded(False)

    def _fill_header(self):
        s = self.s
        m = s.m
        self.lbl_file.setText(os.path.basename(m.path))
        self.lbl_file.setToolTip(m.path)
        dur = s.time_s[-1] if s.n_scans else 0
        n_inj = sum(1 for it in self.hub.items if it["code"].code == "INJ")
        wl = sorted({f"{w:.0f} nm" for w in s.angle_model.wavelengths})
        facts = [f"{m.n_scans:,} scans", f"{m.n_channels} ch · {', '.join(wl)}", f"⏱ {fmt_time(dur)}",
                 f"{len(m.events)} events · {n_inj} inj", m.header.get("liquid", "")]
        for c, txt in zip(self.chips, facts):
            c.setText(txt)
            c.setVisible(bool(txt))

    # ----------------------------------------------------------- themes
    def set_theme(self, name):
        if name not in THEMES:
            return
        app = QtWidgets.QApplication.instance()
        apply_theme(app, name)
        self.qs.setValue("theme", name)
        self.cmb_theme.blockSignals(True)
        self.cmb_theme.setCurrentText(name)
        self.cmb_theme.blockSignals(False)
        if name in self.theme_actions:
            self.theme_actions[name].setChecked(True)
        self.sg.apply_theme()
        self.curves.chk_ch.recolor()
        self.hub.changed.emit()            # re-colours lanes / lists
        if self.s is not None and self.s.params:
            for fn_ in (self.curves.redraw, lambda: self.events.set_session(self.s),
                        lambda: self.instr.set_session(self.s), self.exp.reload, self.exp.redraw_bottom,
                        self.kin.redraw, self.layer.redraw):
                try:
                    fn_()
                except Exception:
                    traceback.print_exc()
        self.curves.model.layoutChanged.emit()

    def _next_theme(self):
        names = list(THEMES)
        self.set_theme(names[(names.index(T("name")) + 1) % len(names)])

    def _event_action(self, act, idx):
        if self.s is None or not (0 <= idx < len(self.hub.items)):
            return
        e = self.hub.items[idx]["ev"]
        if act == "center":
            self.sg.center_event(idx)
            self.events.center(idx)
        elif act == "zoom":
            self.tabs.setCurrentWidget(self.sg)
            self.sg.zoom_event(idx)
        elif act == "tzero":
            self.tabs.setCurrentWidget(self.sg)
            self.sg.tzero_event(idx)
        elif act == "curve":
            sc = self.s.nearest_scan(e.time_s)
            if sc >= 0:
                self.curves.select_scan(sc, compare=True)
                self.tabs.setCurrentWidget(self.curves)
        elif act == "cut":
            self.tabs.setCurrentWidget(self.exp)
            self.exp.cut_event(e)

    def _edit_codes(self):
        dlg = CodeEditor(self.hub.codes, self)
        if dlg.exec():
            self.hub.set_codes(dlg.codes())

    def _add_event(self):
        if self.s is None:
            return
        t, ok = QtWidgets.QInputDialog.getDouble(self, "Add note", "Time (min):", self.sg.cursor.value() *
                                                 self.sg.tu() / 60 + self.sg.t_zero / 60, 0, 1e7, 3)
        if not ok:
            return
        txt, ok = QtWidgets.QInputDialog.getText(self, "Add note", "Comment:")
        if not ok:
            return
        ev = spr2io.Event(time_s=t * 60, type="note", comment=txt)
        self.s.m.events.append(ev)
        self.user_notes.append(ev)
        self.hub.rebuild()

    def _scan_selected(self, sc):
        pass

    def _to_kin(self, curves):
        self.kin.set_curves(curves)
        self.tabs.setCurrentWidget(self.kin)

    def _tab_changed(self, i):
        w = self.tabs.widget(i)
        if w is self.exp and self.s is not None:
            self.exp.reload()

    # ------------------------------------------------------- saved analysis
    def _after_load(self, st):
        if self.loader is not None and self.loader.isRunning():
            QtCore.QTimer.singleShot(50, lambda: self._after_load(st))
            return
        if st:
            try:
                if not project.restore(self, st):
                    return                       # reprocessing with the saved settings; comes back here
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                error(self, f"The saved analysis could only be partly restored:\n{e}")
            if self.project_fn:
                self.statusBar().showMessage(f"Restored saved analysis {os.path.basename(self.project_fn)}", 8000)
        if self._mark_clean_after:
            self._mark_clean_after = False
            self._mark_clean()
        self._update_dirty()

    def _sig(self):
        st = project.capture(self, light=True)
        st.pop("tab", None)
        return json.dumps(st, sort_keys=True, default=str)

    def _mark_clean(self):
        try:
            self._saved_sig = self._sig() if self.s is not None else None
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._saved_sig = None
        self._update_dirty()

    def _update_dirty(self):
        if self.s is None or (self.loader is not None and self.loader.isRunning()) or self._mark_clean_after:
            return
        try:
            self._dirty = self._saved_sig is not None and self._sig() != self._saved_sig
        except Exception:  # noqa: BLE001
            self._dirty = False
        name = os.path.basename(self.s.m.path)
        self.setWindowTitle(f"SPR2 Analyzer {__version__} — {name}" + ("  *" if self._dirty else ""))

    def save_project(self, ask=False):
        if self.s is None:
            return False
        fn = self.project_fn or project.project_path(self.s.m.path)
        if ask or not os.access(os.path.dirname(fn) or ".", os.W_OK):
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save analysis", fn,
                                                          f"SPR2 Analyzer analysis (*{project.EXT})")
            if not fn:
                return False
            if not fn.lower().endswith(project.EXT):
                fn += project.EXT
        try:
            project.save(self, fn)
        except Exception as e:  # noqa: BLE001
            error(self, f"Could not save the analysis:\n{e}")
            return False
        self.project_fn = fn
        self._mark_clean()
        self.statusBar().showMessage(f"Analysis saved to {fn}", 8000)
        return True

    def load_project_dialog(self):
        if self.s is None:
            info(self, "Open the measurement (.spr2) first, then load an analysis onto it.")
            return
        d = os.path.dirname(self.project_fn or self.s.m.path)
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load analysis", d,
                                                      f"SPR2 Analyzer analysis (*{project.EXT});;All files (*)")
        if not fn:
            return
        try:
            st = project.load(fn)
        except Exception as e:  # noqa: BLE001
            error(self, f"Could not read {fn}:\n{e}")
            return
        if st.get("spr2") and st["spr2"] != os.path.basename(self.s.m.path):
            self.statusBar().showMessage(f"Applied the analysis saved for {st['spr2']} to this file", 8000)
        same = os.path.normcase(os.path.abspath(fn)) == os.path.normcase(project.project_path(self.s.m.path))
        if same:
            self.project_fn = fn
            self._mark_clean_after = True
        self._after_load(st)

    def _maybe_save(self):
        """Ask to save unsaved changes. False = cancel the action."""
        self._update_dirty()
        if self.s is None or not self._dirty:
            return True
        b = QtWidgets.QMessageBox.question(
            self, "SPR2 Analyzer", f"Save the analysis of {os.path.basename(self.s.m.path)} before closing it?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Save)
        if b == QtWidgets.QMessageBox.Cancel:
            return False
        if b == QtWidgets.QMessageBox.Save:
            return self.save_project()
        return True

    # ------------------------------------------------------------- misc
    def export_summary(self):
        if self.s is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Experiment summary",
                                                      os.path.splitext(self.s.m.path)[0] + "_summary.txt",
                                                      "Text (*.txt)")
        if not fn:
            return
        lines = []
        it = self.info_tree.invisibleRootItem()
        for i in range(it.childCount()):
            sec = it.child(i)
            lines.append(f"[{sec.text(0)}]")
            for j in range(sec.childCount()):
                lines.append(f"{sec.child(j).text(0)} = {sec.child(j).text(1)}")
            lines.append("")
        lines.append("[Events]")
        for e in self.s.m.events:
            lines.append(f"{e.time_s:10.2f} s\t{e.comment}\t{e.sample}\t{e.concentration:g} {e.conc_unit}\t{e.flow_channels}")
        open(fn, "w", encoding="utf-8").write("\n".join(lines))
        info(self, f"Saved {fn}")

    def clear_cache(self):
        d = os.path.dirname(spr2io.cache_key(__file__))
        n = 0
        for f in os.listdir(d):
            if f.endswith(".npz"):
                try:
                    os.remove(os.path.join(d, f))
                    n += 1
                except OSError:
                    pass
        info(self, f"Removed {n} cached file(s) from {d}")

    def _add_recent(self, fn):
        r = [x for x in (self.qs.value("recent", []) or []) if x != fn]
        r.insert(0, fn)
        self.qs.setValue("recent", r[:10])
        self._update_recent()

    def _update_recent(self):
        self.recent_menu.clear()
        for fn in self.qs.value("recent", []) or []:
            self.recent_menu.addAction(fn, lambda f=fn: self.open_file(f))

    def about(self):
        info(self, f"""<b>SPR2 Analyzer {__version__}</b><br><br>
Opens BioNavis MP-SPR Navi <i>.spr2</i> angular-scan files and reproduces the SPR Navi Data Viewer
analysis: SPR curves, MP-SPR sensorgram parameters (PeakMinAngle, TIR, Peak−TIR, PureKinetics,
amplitudes, peak widths, steepest fall, centroids, fixed-angle intensity), referencing, offsets,
scaling, events, advanced export (Scrubber2/TraceDrawer text), plus 1:1 kinetics, steady-state
affinity and a Fresnel multilayer layer solver.<br><br>
<b>Conversions</b> (validated against the Data Viewer cache):<br>
R = value × 10000 / calibration(pos)<br>
θ = 60° + asin(sin(k·(pos−TIR<sub>c</sub>)+ext₀)/n<sub>prism</sub>(λ)), k = 2.2277·10⁻³ °/step<br>
T = gain·(act−offset)/10⁶ °C""")

    # ---------------------------------------------------------- drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            fn = u.toLocalFile()
            if fn:
                self.open_file(fn)
                break

    def closeEvent(self, e):
        if not self._maybe_save():
            e.ignore()
            return
        self.qs.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)


class _App(QtWidgets.QApplication):
    """Receives macOS file-open events (Finder double-click, drop on the Dock icon)."""

    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self.pending = []

    def event(self, e):
        if e.type() == QtCore.QEvent.FileOpen:
            fn = e.file()
            if fn:
                if self.window is None:
                    self.pending.append(fn)
                else:
                    self.window.open_file(fn)
            return True
        return super().event(e)


def main(argv=None):
    argv = sys.argv if argv is None else argv
    app = _App(argv)
    app.setApplicationName("SPR2 Analyzer")
    app.setApplicationDisplayName("SPR2 Analyzer")
    qs = QtCore.QSettings("SPR2Analyzer", "SPR2Analyzer")
    apply_theme(app, qs.value("theme", "Daylight"))
    w = MainWindow()
    app.window = w
    w.show()
    # macOS adds "-psn_..." when launched from Finder on old systems; only real files count.
    files = [a for a in argv[1:] if os.path.isfile(a)]

    def open_first():
        todo = files or app.pending
        if todo:
            w.open_file(todo[-1])
    QtCore.QTimer.singleShot(100, open_first)
    return app.exec()
