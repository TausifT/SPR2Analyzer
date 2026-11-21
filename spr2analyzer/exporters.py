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
