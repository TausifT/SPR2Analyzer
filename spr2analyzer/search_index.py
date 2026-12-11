"""Search index of a measurement folder (the Data Viewer 'Browser' page).

Only headers, calibration attributes and the event log are read (see spr2io.read_summary), so a
folder of multi-hundred-MB files indexes in well under a second per file. The index is cached as
JSON in the per-user data folder and refreshed incrementally: a file is only re-read when its size
or modification time changed. Files that disappeared drop out on the next refresh / rebuild.
"""
from __future__ import annotations

import json
import os
import time
from typing import Callable, Optional

from . import spr2io

INDEX_VERSION = 2

# Searchable fields shown on the Browser page: key -> label
FIELDS = [
    ("name", "File name"),
    ("user", "User"),
    ("liquid", "Liquid / buffer"),
    ("measurement_type", "Measurement type"),
    ("test_plan", "Test plan"),
    ("device_serial", "Instrument serial"),
    ("date", "Date (YYYY-MM-DD)"),
    ("sample", "Sample"),
    ("comment", "Comment / event text"),
    ("any", "Any field"),
]


def index_path() -> str:
    from .paths import data_dir
    return os.path.join(data_dir(), "search_index.json")


def find_spr2(folder: str, recursive: bool = True) -> list:
    out = []
    if not folder or not os.path.isdir(folder):
        return out
    if recursive:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            out += [os.path.join(root, f) for f in files if f.lower().endswith(".spr2")]
    else:
        out = [os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(".spr2")]
    return sorted(out)


def summarize(path: str) -> dict:
    """Index entry for one file."""
    st = os.stat(path)
    m = spr2io.read_summary(path)
    h = m.header
    ev = [{"t": round(e.time_s, 3), "type": e.type, "comment": e.comment, "sample": e.sample,
           "conc": e.concentration, "unit": e.conc_unit, "flow": e.flow_ul_min} for e in m.events]
    start = h.get("start_time", "")
    fa = m.fixed_angle if isinstance(m.fixed_angle, dict) else None
    mtype = h.get("measurement_type", "")
    if not mtype:
        mtype = "FIXED-ANGLE" if fa else "ANGULAR-SCAN"
    return {
        "path": os.path.abspath(path), "name": os.path.basename(path), "size": st.st_size,
        "mtime": st.st_mtime, "header": {k: v for k, v in h.items() if not k.startswith("_")},
        "start_time": start, "date": start[:10], "measurement_type": mtype,
        "user": h.get("user", ""), "liquid": h.get("liquid", ""), "test_plan": h.get("test_plan", ""),
        "device_serial": h.get("device_serial", ""), "channels": m.n_channels,
        "labels": m.channel_labels() if m.n_channels else [],
        "duration_s": h.get("_last_time_s") or (m.events[-1].time_s if m.events else 0.0),
        "n_scans_est": h.get("_n_scans_est", 0), "n_events": len(m.events),
        "n_injections": sum(1 for e in m.events if e.is_injection_start),
        "fixed_angle": bool(fa), "calibration": dict(m.calib_attrs), "events": ev,
    }


def load_index(fn: Optional[str] = None) -> dict:
    fn = fn or index_path()
    try:
        with open(fn, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") == INDEX_VERSION:
            return d
    except (OSError, ValueError):
        pass
    return {"version": INDEX_VERSION, "folders": {}, "entries": {}}


def save_index(idx: dict, fn: Optional[str] = None) -> None:
    fn = fn or index_path()
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f)
    os.replace(tmp, fn)


def update_index(folder: str, idx: Optional[dict] = None, rebuild: bool = False,
                 progress: Optional[Callable[[int, int, str], None]] = None,
                 cancelled: Optional[Callable[[], bool]] = None, recursive: bool = True) -> dict:
    """Index every .spr2 below ``folder``; unchanged files are taken from ``idx``.

    Returns the updated index dict (entries keyed by normalised path). Entries of this folder whose
    file no longer exists are removed. rebuild=True re-reads every file."""
    idx = idx if idx is not None else load_index()
    entries = idx.setdefault("entries", {})
    folder_key = os.path.normcase(os.path.abspath(folder))
    files = find_spr2(folder, recursive)
    keys = set()
    errors = []
    for k, p in enumerate(files):
        if cancelled is not None and cancelled():
            break
        key = os.path.normcase(os.path.abspath(p))
        keys.add(key)
        if progress is not None:
            progress(k, len(files), os.path.basename(p))
        try:
            st = os.stat(p)
        except OSError:
            continue
        old = entries.get(key)
        if not rebuild and old and old.get("size") == st.st_size and abs(old.get("mtime", 0) - st.st_mtime) < 1e-3:
            continue
        try:
            entries[key] = summarize(p)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{p}: {e}")
            entries[key] = {"path": os.path.abspath(p), "name": os.path.basename(p), "size": st.st_size,
                            "mtime": st.st_mtime, "error": str(e), "events": [], "header": {}}
    else:
        # finished without cancel: forget files of this folder that are gone
        for key in [k for k in entries if k.startswith(folder_key + os.sep) or os.path.dirname(k) == folder_key]:
            if key not in keys:
                del entries[key]
    idx.setdefault("folders", {})[folder_key] = {"path": os.path.abspath(folder), "indexed": time.time(),
                                                 "files": len(files)}
    idx["errors"] = errors
    if progress is not None:
        progress(len(files), len(files), "")
    return idx


def entries_in(idx: dict, folder: str) -> list:
    fk = os.path.normcase(os.path.abspath(folder))
    out = [e for k, e in idx.get("entries", {}).items()
           if k.startswith(fk + os.sep) or os.path.dirname(k) == fk]
    return sorted(out, key=lambda e: e.get("start_time") or e.get("name", ""), reverse=True)


def _field_text(e: dict, key: str) -> str:
    if key == "name":
        return e.get("name", "")
    if key == "comment":
        return " \n".join(ev.get("comment", "") for ev in e.get("events", []))
    if key == "sample":
        return " \n".join(ev.get("sample", "") for ev in e.get("events", []))
    if key == "any":
        parts = [e.get("name", "")] + [str(v) for v in e.get("header", {}).values()]
        for ev in e.get("events", []):
            parts += [ev.get("comment", ""), ev.get("sample", ""), str(ev.get("unit", ""))]
        return " \n".join(parts)
    v = e.get(key)
    if v is None:
        v = e.get("header", {}).get(key, "")
    return str(v)


def matches(e: dict, criteria: dict, mode: str = "all") -> bool:
    """criteria: field -> text (blank = ignored). Case-insensitive substring match; several words in
    one field must all occur. mode 'all' = every filled field matches, 'any' = at least one."""
    crit = {k: v.strip().lower() for k, v in criteria.items() if v and v.strip()}
    if not crit:
        return True
    res = []
    for k, v in crit.items():
        txt = _field_text(e, k).lower()
        res.append(all(w in txt for w in v.split()))
    return all(res) if mode == "all" else any(res)


def search(entries: list, criteria: dict, mode: str = "all") -> list:
    return [e for e in entries if matches(e, criteria, mode)]


def tooltip(e: dict) -> str:
    """Experiment properties shown when hovering a result row."""
    h = e.get("header", {})
    rows = [("File", e.get("name", "")), ("Folder", os.path.dirname(e.get("path", "")))]
    rows += [(k.replace("_", " ").capitalize(), v) for k, v in h.items() if v not in ("", None)]
    dur = e.get("duration_s") or 0
    rows += [("Channels", e.get("channels", "")), ("Scans (approx.)", e.get("n_scans_est", "")),
             ("Duration", f"{dur / 60:.1f} min"), ("Events", e.get("n_events", 0)),
             ("Injections", e.get("n_injections", 0)), ("Size", f"{e.get('size', 0) / 1e6:.1f} MB")]
    if e.get("error"):
        rows.append(("Error", e["error"]))
    import html
    return "<table>" + "".join(f"<tr><td><b>{html.escape(str(k))}</b>&nbsp;</td><td>{html.escape(str(v))}</td></tr>"
                               for k, v in rows) + "</table>"
