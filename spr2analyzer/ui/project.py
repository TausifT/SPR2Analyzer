"""Save / restore a whole analysis (.spra, JSON) next to the .spr2 measurement.

Each tab contributes the values of its input widgets (found by attribute name) plus the data
that is not held in widgets: Sensorgram offsets / time origin / PureKinetics gains, the injections
cut in Advanced Export, the curves and injection table on the Kinetics page, the layer model.
Fits are not stored; they are re-run on restore from the same inputs."""
from __future__ import annotations

import json
import os
import time

import numpy as np
from PySide6 import QtCore, QtWidgets

from .. import spr2io
from .common import ChannelChecks

FORMAT = "SPR2Analyzer analysis"
VERSION = 2          # 2: Browser page added as first tab, calibration source stored
EXT = ".spra"


def project_path(spr2_path):
    return os.path.splitext(spr2_path)[0] + EXT


# ------------------------------------------------------------------ widgets
def _jsonable(v):
    if isinstance(v, np.ndarray):
        return [None if not np.isfinite(x) else float(x) for x in v.astype(float)]
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def widgets_state(obj, skip=()):
    out = {}
    for name, w in vars(obj).items():
        if name.startswith("_") or name in skip:
            continue
        try:
            if isinstance(w, QtWidgets.QComboBox):
                out[name] = {"text": w.currentText(), "index": w.currentIndex()}
            elif isinstance(w, QtWidgets.QCheckBox):
                out[name] = bool(w.isChecked())
            elif isinstance(w, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox, QtWidgets.QSlider)):
                out[name] = w.value()
            elif isinstance(w, QtWidgets.QLineEdit):
                out[name] = w.text()
            elif isinstance(w, ChannelChecks):
                out[name] = {"checked": w.selected()}
            elif isinstance(w, QtWidgets.QListWidget):
                out[name] = {"checks": [w.item(i).checkState() == QtCore.Qt.Checked for i in range(w.count())]}
        except RuntimeError:          # deleted C++ object
            continue
    return out


def apply_widgets(obj, st):
    for name, v in (st or {}).items():
        w = getattr(obj, name, None)
        if w is None:
            continue
        try:
            if isinstance(w, QtWidgets.QComboBox) and isinstance(v, dict):
                i = w.findText(v.get("text", ""))
                if i < 0 and 0 <= v.get("index", -1) < w.count():
                    i = v["index"]
                if i >= 0 and i != w.currentIndex():
                    w.setCurrentIndex(i)
            elif isinstance(w, QtWidgets.QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QtWidgets.QSpinBox) or isinstance(w, QtWidgets.QSlider):
                w.setValue(int(v))
            elif isinstance(w, QtWidgets.QDoubleSpinBox):
                w.setValue(float(v))
            elif isinstance(w, QtWidgets.QLineEdit):
                w.setText(str(v))
            elif isinstance(w, ChannelChecks) and isinstance(v, dict):
                on = set(v.get("checked", []))
                for i, b in enumerate(w.boxes):
                    b.setChecked(i in on)
            elif isinstance(w, QtWidgets.QListWidget) and isinstance(v, dict):
                for i, c in enumerate(v.get("checks", [])):
                    if i < w.count():
                        w.item(i).setCheckState(QtCore.Qt.Checked if c else QtCore.Qt.Unchecked)
        except (RuntimeError, TypeError, ValueError):
            continue


# --------------------------------------------------------------- per tab
def _sg_state(sg):
    tu = sg.tu()
    (x0, x1), (y0, y1) = sg.plot1.getPlotItem().vb.viewRange()
    return {"widgets": widgets_state(sg),
            "offsets": {str(c): float(v) for c, v in sg.offsets.items()},
            "t_zero": float(sg.t_zero),
            "pure_gain": [float(sp.value()) for sp in sg.pk_spins],
            "cursor_s": float(sg.cursor.value() * tu + sg.t_zero),
            "region_s": [float(r * tu + sg.t_zero) for r in sg.region.getRegion()],
            "view_s": [float(x0 * tu + sg.t_zero), float(x1 * tu + sg.t_zero)], "view_y": [float(y0), float(y1)]}


def _sg_apply(sg, st):
    sg._busy = True
    try:
        apply_widgets(sg, st.get("widgets"))
        for sp, g in zip(sg.pk_spins, st.get("pure_gain", [])):
            sp.setValue(g)
        for c, v in st.get("offsets", {}).items():
            if int(c) in sg.offsets:
                sg.offsets[int(c)] = float(v)
    finally:
        sg._busy = False
    sg._fill_offsets()
    sg.t_zero = float(st.get("t_zero", 0.0))
    tu = sg.tu()
    sg.redraw()
    sg.lane.rebuild()
    if "cursor_s" in st:
        sg.cursor.setPos((st["cursor_s"] - sg.t_zero) / tu)
    if "region_s" in st:
        sg.region.setRegion([(r - sg.t_zero) / tu for r in st["region_s"]])
    if "view_s" in st:
        vb = sg.plot1.getPlotItem().vb
        vb.setXRange(*[(v - sg.t_zero) / tu for v in st["view_s"]], padding=0)
        if "view_y" in st:
            vb.setYRange(*st["view_y"], padding=0)


def _exp_state(exp):
    coll = []
    for d in exp.collected:
        coll.append({k: _jsonable(v) for k, v in d.items()})
    return {"widgets": widgets_state(exp), "cursors": [float(c.value()) for c in exp.cursors], "collected": coll}


def _exp_apply(exp, st):
    apply_widgets(exp, st.get("widgets"))
    for c, v in zip(exp.cursors, st.get("cursors", [])):
        c.blockSignals(True)
        c.setPos(v)
        c.blockSignals(False)
    exp._sync_spins()
    exp.collected = []
    for d in st.get("collected", []):
        d = dict(d)
        for k in ("t", "y"):
            d[k] = np.array([np.nan if x is None else x for x in d.get(k, [])], float)
        exp.collected.append(d)
    exp._fill_table()
    exp.reload()
    exp.redraw_bottom()


def _kin_state(kin):
    rows = []
    for r in range(kin.kt_tbl.rowCount()):
        txt = [kin.kt_tbl.item(r, c).text() if kin.kt_tbl.item(r, c) else "" for c in range(3)]
        cmb = kin.kt_tbl.cellWidget(r, 3)
        rows.append(txt + [cmb.currentText() if cmb else "nM"])
    curves = [{"name": c.name, "t": _jsonable(c.t), "y": _jsonable(c.y), "conc": float(c.conc),
               "t_inj_end": float(c.t_inj_end), "include": bool(c.include)} for c in kin.curves]
    return {"widgets": widgets_state(kin), "injections": rows, "curves": curves,
            "fit_multi": kin.result is not None, "affinity": bool(getattr(kin, "_aff_done", False)),
            "fit_titration": kin.kt_result is not None}


def _kin_apply(kin, st):
    from ..kinetics import Curve
    kin.curves = [Curve(c["name"], np.array([np.nan if x is None else x for x in c["t"]], float),
                        np.array([np.nan if x is None else x for x in c["y"]], float), c["conc"], c["t_inj_end"],
                        c.get("include", True)) for c in st.get("curves", [])]
    kin.result = None
    kin.kt_result = None
    apply_widgets(kin, st.get("widgets"))
    kin.kt_tbl.setRowCount(0)
    for a, b, c, u in st.get("injections", []):
        try:
            kin._add_inj_row(float(a), float(b), float(c), u)
        except ValueError:
            continue
    kin._fill()
    kin._method_changed()
    if st.get("fit_multi") and kin.curves:
        kin.fit()
        if st.get("affinity"):
            kin.affinity()
    if st.get("fit_titration") and kin.schedule():
        kin.fit_titration()


def _layer_state(layer):
    st = {"widgets": widgets_state(layer, skip=("cmb_preset", "cmb_mat")),
          "region": [float(v) for v in layer.region.getRegion()]}
    try:
        st["model"] = layer._table_to_model().to_dict()
    except Exception:  # noqa: BLE001
        pass
    return st


def _layer_apply(layer, st):
    from ..fresnel import LayerModel
    apply_widgets(layer, st.get("widgets"))
    if st.get("model"):
        try:
            layer.model = LayerModel.from_dict(st["model"])
            layer._model_to_table()
        except Exception:  # noqa: BLE001
            pass
    layer.redraw()
    if st.get("region"):
        layer.region.setRegion(st["region"])


def _settings_state(stt):
    rows = []
    for r in range(stt.tbl.rowCount()):
        rows.append([stt.tbl.item(r, c).text() if stt.tbl.item(r, c) else "" for c in (1, 2, 3)])
    return {"widgets": widgets_state(stt), "channels": rows}


def _settings_apply(stt, st):
    apply_widgets(stt, st.get("widgets"))
    for r, vals in enumerate(st.get("channels", [])):
        if r < stt.tbl.rowCount():
            for c, v in zip((1, 2, 3), vals):
                stt.tbl.setItem(r, c, QtWidgets.QTableWidgetItem(v))


# --------------------------------------------------------------- whole app
def capture(w, light=False):
    """Analysis state of the main window. light=True leaves out the big arrays (for change tracking)."""
    st = {"format": FORMAT, "version": VERSION,
          "spr2": os.path.basename(w.s.m.path) if w.s else "",
          "tab": w.tabs.currentIndex(),
          "calibration": w.s.calibration_source if w.s else None,
          "settings": _settings_state(w.settings),
          "curves": {"widgets": widgets_state(w.curves, skip=("cb_cal",))},
          "sensorgram": _sg_state(w.sg),
          "notes": [{"time_s": e.time_s, "comment": e.comment} for e in w.user_notes],
          "export": _exp_state(w.exp),
          "kinetics": _kin_state(w.kin),
          "layer": _layer_state(w.layer),
          "instrument": {"widgets": widgets_state(w.instr)}}
    if light:
        st["sensorgram"].pop("view_s"), st["sensorgram"].pop("view_y")
        for d in st["export"]["collected"]:
            d["t"] = len(d["t"])
            d["y"] = None
        for c in st["kinetics"]["curves"]:
            c["t"] = len(c["t"])
            c["y"] = None
    return st


def settings_differ(w, st):
    return st.get("settings") and json.dumps(st["settings"], sort_keys=True) != \
        json.dumps(_settings_state(w.settings), sort_keys=True)


def restore(w, st):
    """Apply a captured state. Returns False if a reprocess with other settings was started first
    (restore is then called again when it finishes)."""
    cal = st.get("calibration")
    cal_differs = (cal or None) != (w.s.calibration_source or None) and (not cal or os.path.isfile(cal))
    if (settings_differ(w, st) or cal_differs) and not getattr(w, "_settings_restored", False):
        if cal_differs:
            try:
                w.s.set_calibration(spr2io.read_calibration(cal, w.s.n_channels) if cal else None)
            except Exception:  # noqa: BLE001
                pass
        if st.get("settings"):
            _settings_apply(w.settings, st["settings"])
        w._settings_restored = True
        w._pending_state = st
        w.settings._apply()           # -> recompute -> _loaded -> restore again
        return False
    w._settings_restored = False
    apply_widgets(w.curves, st.get("curves", {}).get("widgets"))
    if "sensorgram" in st:
        _sg_apply(w.sg, st["sensorgram"])
    have = {(round(e.time_s, 3), e.comment) for e in w.s.m.events}
    for n in st.get("notes", []):
        if (round(n["time_s"], 3), n["comment"]) not in have:
            ev = spr2io.Event(time_s=n["time_s"], type="note", comment=n["comment"])
            w.s.m.events.append(ev)
            w.user_notes.append(ev)
    if st.get("notes"):
        w.hub.rebuild()
    if "export" in st:
        _exp_apply(w.exp, st["export"])
    if "layer" in st:
        _layer_apply(w.layer, st["layer"])
    apply_widgets(w.instr, st.get("instrument", {}).get("widgets"))
    if "kinetics" in st:
        _kin_apply(w.kin, st["kinetics"])
    if "sensorgram" in st and "view_s" in st["sensorgram"]:
        _sg_apply_view(w.sg, st["sensorgram"])
    tab = st.get("tab", -1)
    if st.get("version", 1) < 2 and tab >= 0:
        tab += 1                                  # 1.x files had no Browser page
    if 0 <= tab < w.tabs.count():
        w.tabs.setCurrentIndex(tab)
    return True


def _sg_apply_view(sg, st):
    tu = sg.tu()
    vb = sg.plot1.getPlotItem().vb
    vb.setXRange(*[(v - sg.t_zero) / tu for v in st["view_s"]], padding=0)
    if "view_y" in st:
        vb.setYRange(*st["view_y"], padding=0)


def save(w, fn):
    st = capture(w)
    st["saved"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, fn)


def load(fn):
    with open(fn, encoding="utf-8") as f:
        st = json.load(f)
    if st.get("format") != FORMAT:
        raise ValueError("Not an SPR2 Analyzer analysis file")
    return st
