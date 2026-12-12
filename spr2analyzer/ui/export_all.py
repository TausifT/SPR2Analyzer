"""File ▸ Export ▸ Export all: one Excel workbook (and optionally a folder of CSVs) with everything
the open analysis shows: metadata, events, the full sensorgram (all parameters, all channels, with the
current Sensorgram processing), the selected SPR curves, kinetics and layer-fit results, and the
temperature / flow log."""
from __future__ import annotations

import os
import traceback

import numpy as np

from .. import exporters
from .export_helpers import view_table

SHEETS = ["Info", "Events", "Sensorgram", "SPR curves", "Kinetics", "Layer fit", "Temperature & Flow"]


def processing_text(sg) -> str:
    """One line describing the Sensorgram processing applied to exported data."""
    if sg is None or sg.s is None:
        return ""
    s = sg.s
    parts = [f"reference {sg.cmb_ref.currentText()}" + (f" (gain {sg.sp_gain.value():g})" if sg.cmb_ref.currentIndex() > 0 else ""),
             f"smoothing {sg.sp_smooth.value()} scan(s)",
             "spike removal on" if sg.cb_despike.isChecked() else "spike removal off",
             f"scaling {sg.cmb_scale.currentText()}"]
    offs = [f"ch{c + 1}={v:g}" for c, v in sg.offsets.items() if v]
    parts.append("offsets " + (", ".join(offs) if offs else "none"))
    if sg.t_zero:
        parts.append(f"t=0 at {sg.t_zero:.1f} s")
    if s.params:
        parts.append("PureKinetics G " + ", ".join(f"ch{c + 1}={s.pure_gain.get(c, 1.0):.4g}" for c in range(s.n_channels)))
    if s.calibration_source:
        parts.append(f"calibration from {os.path.basename(s.calibration_source)}")
    if not s.normalize:
        parts.append("not normalised with the calibration spectrum")
    return "; ".join(parts)


def _meta(win, what=""):
    s = win.s
    return exporters.meta_header(s.m.path, processing=processing_text(win.sg),
                                 extra=[what] if what else None)


# ------------------------------------------------------------------ sheets
def info_sheet(win):
    s = win.s
    rows = []
    t = win.info_tree
    root = t.invisibleRootItem()
    for i in range(root.childCount()):
        sec = root.child(i)
        for j in range(sec.childCount()):
            rows.append([sec.text(0), sec.child(j).text(0), sec.child(j).text(1)])
    rows.append(["Analysis", "Sensorgram processing", processing_text(win.sg)])
    rows.append(["Analysis", "Calibration", s.calibration_source or "file's own calibration"])
    rows.append(["Analysis", "Fixed-angle file", "yes" if s.fixed_only else "no"])
    for k, v in vars(s.settings).items():
        rows.append(["Analysis settings", k, v])
    return {"meta": _meta(win, "Measurement information and analysis settings"),
            "tables": [(None, ["Section", "Property", "Value"], rows)]}


def events_sheet(win):
    from ..events import valve_state
    its = win.hub.items
    rows = []
    for it in its:
        e = it["ev"]
        v = valve_state(e)
        rows.append([it["num"], it["code"].code, it["code"].name, e.time_s, e.time_s / 60, it["summary"], e.sample,
                     e.concentration, e.conc_unit, e.flow_ul_min, v.get("Injection Valve", ""),
                     v.get("Inlet Valve", ""), v.get("Outlet Valve", ""), e.comment, e.timestamp])
    hdr = ["#", "Code", "Type", "Time (s)", "Time (min)", "Description", "Sample", "Concentration", "Unit",
           "Flow (µL/min)", "Injection valve", "Inlet valve", "Outlet valve", "Comment", "Timestamp"]
    return {"meta": _meta(win, f"{len(rows)} events"), "tables": [(None, hdr, rows)]}


def sensorgram_sheet(win):
    sg = win.sg
    s = win.s
    if not s.has_sensorgram:
        return {"meta": _meta(win), "tables": [(None, ["Note"], [["No sensorgram data in this file"]])]}
    t_s = s.time_s
    tu = sg.cmb_time.currentText()
    hdr = ["Time (s)", "Time (min)", f"Time from t=0 ({tu})"]
    cols = [t_s, t_s / 60.0, (t_s - sg.t_zero) / sg.tu()]
    names = list(s.available_series())
    if s.params:
        names.append("PeakMinIntensity-TirIntensity")
    ref = sg.cmb_ref.currentIndex() - 1
    for name in names:
        unit = sg.scale_for(name)[1]
        for c in range(s.n_channels):
            try:
                _, y = sg.processed(name, c)
            except Exception:  # noqa: BLE001
                continue
            tag = " (reference)" if c == ref else ""
            hdr.append(f"{name} {s.labels[c]}{tag} ({unit})")
            cols.append(np.asarray(y, float))
    return {"meta": _meta(win, f"All parameters, all channels, {len(t_s)} time points"),
            "tables": [(None, hdr, exporters.cols_to_rows(cols))]}


def curves_sheet(win):
    ct = win.curves
    s = win.s
    try:
        hdr, cols = ct._wide()
    except Exception:  # noqa: BLE001
        hdr, cols = [], []
    if not cols and s.m.init_raw is not None:
        hdr, cols = [], []
        for c in range(s.n_channels):
            th, y = s.scan_curve(-1, c)
            hdr += [f"Init scan {s.labels[c]} angle (deg)", f"Init scan {s.labels[c]} reflectance"]
            cols += [th, y]
    tables = [(None, hdr or ["Note"], exporters.cols_to_rows(cols) if cols else [["No scan selected"]])]
    # MP-SPR parameters of the selected scans
    prow = []
    pr_hdr = None
    for sc in ct._scans_for_export() if s.n_scans else []:
        for c in ct.chk_ch.selected():
            pr = ct._params_for(sc, c)
            if not pr:
                continue
            if pr_hdr is None:
                pr_hdr = ["Scan", "Time (min)", "Channel"] + list(pr)
            prow.append(["init" if sc < 0 else sc, "" if sc < 0 else s.time_s[sc] / 60, s.labels[c]] + list(pr.values()))
    if prow:
        tables.append(("MP-SPR parameters of these scans", pr_hdr, prow))
    return {"meta": _meta(win, "Selected scans on the SPR Curves page (x = angle in deg, y = reflectance)"),
            "tables": tables}


def kinetics_sheet(win):
    kin = win.kin
    tables = []
    rep = kin.txt.toPlainText().strip() if hasattr(kin, "txt") else ""
    if rep:
        tables.append(("Fit report", ["Line"], [[ln] for ln in rep.splitlines()]))
    r = kin.result
    if r is not None:
        rows = [["ka (1/(M·s))", r["ka"], r["errors"].get("ka")], ["kd (1/s)", r["kd"], r["errors"].get("kd")],
                ["KD (M)", r["KD"], None], ["Chi² (reduced)", r["chi2"], None]]
        for i, v in enumerate(r["Rmax"]):
            rows.append([f"Rmax {i + 1}", v, None])
        for i, v in enumerate(r["bulk"]):
            rows.append([f"bulk {i + 1}", v, None])
        tables.append(("Multi-cycle 1:1 global fit", ["Parameter", "Value", "± SE"], rows))
    if kin.kt_result is not None:
        try:
            tables += kin._titration_tables()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    try:
        tables.append(("Curves table", *view_table(kin.tbl)[1:]))
    except Exception:  # noqa: BLE001
        pass
    if kin.curves:
        hdr, cols = [], []
        for c in kin.curves:
            hdr += [f"{c.name} time (s)", f"{c.name} response (C = {c.conc:.4g} M)"]
            cols += [c.t, c.y]
        tables.append(("Kinetics curves", hdr, exporters.cols_to_rows(cols)))
    if not tables:
        tables = [(None, ["Note"], [["No kinetic analysis has been run"]])]
    return {"meta": _meta(win, "Kinetics page results"), "tables": tables}


def layer_sheet(win):
    ly = win.layer
    tables = []
    try:
        tables.append(("Layer model", *view_table(ly.tbl)[1:]))
    except Exception:  # noqa: BLE001
        pass
    if ly.model is not None:
        m = ly.model
        tables.append(("Global parameters", ["Parameter", "Value"],
                       [["wavelength (nm)", m.wavelength_nm], ["angle offset (deg)", m.angle_offset],
                        ["scale", m.scale], ["background", m.background]]))
    rep = ly.txt.toPlainText().strip()
    if rep:
        tables.append(("Fit report", ["Line"], [[ln] for ln in rep.splitlines()]))
    if ly.track is not None:
        t, res = ly.track
        hdr = ["Time (min)"] + list(res)
        tables.append(("Fit over time", hdr, exporters.cols_to_rows([t] + [res[k] for k in res])))
    if not tables:
        tables = [(None, ["Note"], [["No layer fit"]])]
    return {"meta": _meta(win, "Layer Solver page (Fresnel multilayer model)"), "tables": tables}


def instrument_sheet(win):
    s = win.s
    t = s.time_s
    hdr = ["Time (s)", "Time (min)"]
    cols = [t, t / 60.0]
    try:
        for k, v in s.temperatures().items():
            hdr.append(f"Temperature {k} (°C)")
            cols.append(v)
    except Exception:  # noqa: BLE001
        pass
    for k, v in s.m.meta.items():
        if getattr(v, "dtype", None) is not None and v.dtype != object and len(v) == len(t):
            hdr.append("Pump speed (µL/min)" if k == "pump_v" else k)
            cols.append(v)
    return {"meta": _meta(win, "Temperatures and per-scan instrument log"),
            "tables": [(None, hdr, exporters.cols_to_rows(cols))]}


BUILDERS = {"Info": info_sheet, "Events": events_sheet, "Sensorgram": sensorgram_sheet,
            "SPR curves": curves_sheet, "Kinetics": kinetics_sheet, "Layer fit": layer_sheet,
            "Temperature & Flow": instrument_sheet}


def build_sheets(win, names=None) -> dict:
    out = {}
    for name in names or SHEETS:
        try:
            out[name] = BUILDERS[name](win)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            out[name] = {"meta": [f"Could not export {name}: {e}"], "tables": []}
    return out


def export_all(win, xlsx_fn: str, csv_folder: str = None, names=None) -> dict:
    """Write the workbook (and CSVs). Returns {"xlsx": fn, "csv": [files], "sheets": {name: rows}}."""
    sheets = build_sheets(win, names)
    exporters.write_workbook(xlsx_fn, sheets)
    out = {"xlsx": xlsx_fn, "csv": [], "sheets": {k: sum(len(t[2]) for t in v.get("tables", []))
                                                  for k, v in sheets.items()}}
    if csv_folder:
        stem = os.path.splitext(os.path.basename(win.s.m.path))[0] + "_"
        out["csv"] = exporters.write_sheets_csv_folder(csv_folder, sheets, stem)
    return out
