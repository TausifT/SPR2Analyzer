"""File exporters: Winspall .dto, CSV/Excel sensorgrams, Scrubber2 / TraceDrawer text."""
from __future__ import annotations

import csv
import os

import numpy as np


def export_dto(folder: str, base: str, scans: list, channels: list, theta_by_ch, R_by_scan_ch,
               scan_numbers: list) -> list:
    """Winspall/SPR Navi '.dto' export: one tab-separated file (angle, intensity) per scan/channel.

    File names follow the Data Viewer syntax [name]scan{n}ch{c}.dto
    """
    out = []
    for si, s in enumerate(scans):
        for c in channels:
            th = theta_by_ch[c]
            R = R_by_scan_ch(s, c)
            fn = os.path.join(folder, f"{base}scan{scan_numbers[si]}ch{c}.dto")
            with open(fn, "w", newline="") as f:
                for a, r in zip(th, R):
                    if np.isfinite(r):
                        f.write(f"{a:.6f}\t{r:.6f}\n")
            out.append(fn)
    return out


def export_curves_csv(fn: str, columns: list, header: list, meta_lines=None):
    """Generic column export. columns: list of 1-D arrays (may differ in length)."""
    n = max(len(c) for c in columns) if columns else 0
    delim = "\t" if fn.lower().endswith((".txt", ".tsv")) else ","
    with open(fn, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=delim)
        for ml in meta_lines or []:
            w.writerow([f"# {ml}"])
        w.writerow(header)
        for i in range(n):
            row = []
            for c in columns:
                if i < len(c) and c[i] is not None and not (isinstance(c[i], float) and np.isnan(c[i])):
                    v = c[i]
                    row.append(f"{v:.8g}" if isinstance(v, (float, np.floating)) else v)
                else:
                    row.append("")
            w.writerow(row)


def export_xlsx(fn: str, sheets: dict):
    """sheets: name -> (header list, list of column arrays, optional meta list)."""
    from openpyxl import Workbook
    wb = Workbook()
    first = True
    for name, spec in sheets.items():
        header, cols = spec[0], spec[1]
        meta = spec[2] if len(spec) > 2 else []
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name[:31]
        r = 1
        for ml in meta:
            ws.cell(row=r, column=1, value=ml)
            r += 1
        for j, h in enumerate(header):
            ws.cell(row=r, column=j + 1, value=h)
        n = max((len(c) for c in cols), default=0)
        for i in range(n):
            for j, c in enumerate(cols):
                if i < len(c):
                    v = c[i]
                    if isinstance(v, (np.floating, float)):
                        if np.isfinite(v):
                            ws.cell(row=r + 1 + i, column=j + 1, value=float(v))
                    elif isinstance(v, (np.integer, int)):
                        ws.cell(row=r + 1 + i, column=j + 1, value=int(v))
                    elif v is not None:
                        ws.cell(row=r + 1 + i, column=j + 1, value=str(v))
    wb.save(fn)


def export_scrubber(fn: str, curves: list, y_label="Response"):
    """Scrubber2-style ASCII: paired time/response columns with injection header fields.

    curves: list of dicts {name, t (s), y, conc, t_inj_start, t_inj_end}
    """
    with open(fn, "w", newline="") as f:
        f.write("\t".join(f"{c['name']}\t" for c in curves) + "\n")
        f.write("\t".join(f"Inj start\t{c.get('t_inj_start', 0):.3f}" for c in curves) + "\n")
        f.write("\t".join(f"Inj end\t{c.get('t_inj_end', 0):.3f}" for c in curves) + "\n")
        f.write("\t".join(f"Conc\t{c.get('conc', 0):.6g}" for c in curves) + "\n")
        f.write("\t".join(f"{c['name']} X\t{c['name']} Y" for c in curves) + "\n")
        n = max(len(c["t"]) for c in curves) if curves else 0
        for i in range(n):
            parts = []
            for c in curves:
                if i < len(c["t"]) and np.isfinite(c["y"][i]):
                    parts.append(f"{c['t'][i]:.3f}\t{c['y'][i]:.6g}")
                else:
                    parts.append("\t")
            f.write("\t".join(parts) + "\n")


def export_tracedrawer_txt(fn: str, curves: list, y_unit="deg"):
    """TraceDrawer-compatible generic text import: Time/Response column pairs, one curve per pair.

    Header rows give curve name and concentration (TraceDrawer 'Text file' import).
    """
    with open(fn, "w", newline="") as f:
        f.write("\t".join(f"{c['name']}\t{c['name']}" for c in curves) + "\n")
        f.write("\t".join(f"Concentration\t{c.get('conc', 0):.6g}" for c in curves) + "\n")
        f.write("\t".join(f"Time (s)\tResponse ({y_unit})" for c in curves) + "\n")
        n = max(len(c["t"]) for c in curves) if curves else 0
        for i in range(n):
            parts = []
            for c in curves:
                if i < len(c["t"]) and np.isfinite(c["y"][i]):
                    parts.append(f"{c['t'][i]:.3f}\t{c['y'][i]:.6g}")
                else:
                    parts.append("\t")
            f.write("\t".join(parts) + "\n")


# ===================================================================== generic tables
# A "table" is (title, header, rows): rows are lists of numbers/strings (None/NaN = empty cell).
# A "sheet" is {"meta": [str, ...], "tables": [table, ...]}: a short metadata header followed by
# one or more tables separated by a blank row. Used by every Copy / Save CSV / Save XLSX route and
# by File > Export > Export all.

def _cell(v):
    """Value for a spreadsheet cell: numbers stay numbers, NaN/inf/None become empty."""
    if v is None:
        return None
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        v = float(v)
        return v if np.isfinite(v) else None
    return v if isinstance(v, (int, str)) else str(v)


def _text(v):
    v = _cell(v)
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


def cols_to_rows(cols) -> list:
    """Column arrays (may differ in length) -> list of rows."""
    n = max((len(c) for c in cols), default=0)
    return [[(c[i] if i < len(c) else None) for c in cols] for i in range(n)]


def meta_header(source: str = "", channel: str = "", processing: str = "", extra=None) -> list:
    """Short metadata block written above exported data."""
    import time as _time
    out = []
    if source:
        out.append(f"File: {os.path.basename(source)}")
        out.append(f"Path: {source}")
    out.append(f"Exported: {_time.strftime('%Y-%m-%d %H:%M:%S')}")
    try:
        from . import __version__
        out.append(f"Software: SPR2 Analyzer {__version__}")
    except Exception:  # noqa: BLE001
        pass
    if channel:
        out.append(f"Channel: {channel}")
    if processing:
        out.append(f"Processing: {processing}")
    out += [str(x) for x in (extra or [])]
    return out


def as_sheet(table_or_sheet, meta=None) -> dict:
    if isinstance(table_or_sheet, dict):
        sh = dict(table_or_sheet)
        sh.setdefault("meta", meta or [])
        return sh
    if isinstance(table_or_sheet, tuple) and len(table_or_sheet) == 3:
        return {"meta": meta or [], "tables": [table_or_sheet]}
    return {"meta": meta or [], "tables": list(table_or_sheet)}


def tables_to_tsv(tables, meta=None) -> str:
    """Tab-separated text that pastes straight into Excel."""
    lines = [f"# {m}" for m in (meta or [])]
    for i, (title, header, rows) in enumerate(tables):
        if i or lines:
            lines.append("")
        if title:
            lines.append(str(title))
        lines.append("\t".join(str(h) for h in header))
        for r in rows:
            lines.append("\t".join(_text(v) for v in r))
    return "\n".join(lines)


def write_tables_csv(fn: str, tables, meta=None, sep: str = None) -> str:
    """CSV (or .txt/.tsv tab-separated). Metadata lines start with '#'."""
    if sep is None:
        sep = "\t" if fn.lower().endswith((".txt", ".tsv")) else ","
    with open(fn, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=sep)
        for m in meta or []:
            w.writerow([f"# {m}"])
        for i, (title, header, rows) in enumerate(tables):
            if i or meta:
                w.writerow([])
            if title:
                w.writerow([title])
            w.writerow(list(header))
            for r in rows:
                w.writerow([_text(v) for v in r])
    return fn


def _safe_sheet_name(name: str, used: set) -> str:
    bad = '[]:*?/\\'
    nm = "".join("_" if ch in bad else ch for ch in str(name))[:31] or "Sheet"
    base, k = nm, 2
    while nm.lower() in used:
        suffix = f" ({k})"
        nm = base[: 31 - len(suffix)] + suffix
        k += 1
    used.add(nm.lower())
    return nm


def write_workbook(fn: str, sheets: dict) -> str:
    """sheets: name -> sheet dict / table / list of tables. Fast write-only openpyxl workbook with a
    bold header row, frozen panes on single-table sheets and numbers stored as numbers."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    wb = Workbook(write_only=True)
    bold = Font(bold=True)
    grey = Font(italic=True, color="666666")
    used = set()
    for name, spec in sheets.items():
        sh = as_sheet(spec)
        ws = wb.create_sheet(_safe_sheet_name(name, used))
        tables = sh.get("tables", [])
        r = 0
        if len(tables) == 1 and tables[0][1]:
            ws.freeze_panes = f"A{len(sh.get('meta', [])) + (2 if sh.get('meta') else 1) + (1 if tables[0][0] else 0)}"
        for m in sh.get("meta", []):
            c = WriteOnlyCell(ws, value=str(m))
            c.font = grey
            ws.append([c])
            r += 1
        if sh.get("meta"):
            ws.append([])
        for i, (title, header, rows) in enumerate(tables):
            if i:
                ws.append([])
            if title:
                c = WriteOnlyCell(ws, value=str(title))
                c.font = bold
                ws.append([c])
            hdr = []
            for h in header:
                c = WriteOnlyCell(ws, value=str(h))
                c.font = bold
                hdr.append(c)
            ws.append(hdr)
            for row in rows:
                ws.append([_cell(v) for v in row])
    if not sheets:
        wb.create_sheet("Empty")
    wb.save(fn)
    return fn


def write_sheets_csv_folder(folder: str, sheets: dict, prefix: str = "") -> list:
    """One CSV per sheet in ``folder``. Returns the file names."""
    os.makedirs(folder, exist_ok=True)
    out = []
    for name, spec in sheets.items():
        sh = as_sheet(spec)
        safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in name).strip().replace(" ", "_")
        fn = os.path.join(folder, f"{prefix}{safe}.csv")
        write_tables_csv(fn, sh.get("tables", []), sh.get("meta"))
        out.append(fn)
    return out
