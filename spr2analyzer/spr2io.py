"""Reader for BioNavis MP-SPR Navi .spr2 files (XML, <spr_navi_data version="0.3">).

File layout (as written by SPR-Navi Control 4.x - 6.x):

    <header>        measurement metadata, temperature-controller constants
    <calibration>   instrument parameter sets (<prm_set>) and, per channel, the
                    dry-glass calibration spectrum (<data>, raw counts vs. stepper position)
    <init_scan>     the last initial (survey) scan
    <scan>*         one element per angular scan: <scan_meta> + one <ch> line per channel
                    holding ';'-separated reflectance values starting at start_pos
    <meta_data>     <event> log (injections, flow changes, user comments)

Positions are goniometer stepper positions; conversion to angle is done in
:mod:`spr2analyzer.angle`.  Intensities are converted to calibrated reflectance with
``R = value * 10000 / calibration_counts(position)`` (verified against the SPR Navi
Data Viewer cache to 1e-4).
"""
from __future__ import annotations

import hashlib
import os
import sys
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

_ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
_SIMPLE_RE = re.compile(r"<(\w+)>([^<]*)</\1>")


def _attrs(line: str) -> dict:
    return dict(_ATTR_RE.findall(line))


def _unescape(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            .replace("&apos;", "'").replace("&amp;", "&"))


@dataclass
class Event:
    time_s: float
    type: str = "user"
    timestamp: str = ""
    concentration: float = 0.0
    conc_unit: str = ""
    sample: str = ""
    comment: str = ""
    flow_ul_min: Optional[float] = None
    flow_channels: str = ""

    @property
    def is_injection_start(self) -> bool:
        c = self.comment.upper()
        return "INJECTION" in c and ("START" in c or "INJECT" in c) and "END" not in c

    @property
    def is_injection_end(self) -> bool:
        c = self.comment.upper()
        return "INJECTION" in c and "END" in c

    def label(self) -> str:
        parts = [self.comment.strip()]
        if self.sample.strip() and self.sample.strip() != "-":
            parts.append(self.sample.strip())
        if self.concentration:
            parts.append(f"{self.concentration:g} {self.conc_unit}".strip())
        return " | ".join(p for p in parts if p)


@dataclass
class Measurement:
    path: str
    header: dict = field(default_factory=dict)
    temp_ctrl_consts: dict = field(default_factory=dict)       # name -> {gain, offset, a, b, c}
    calib_attrs: dict = field(default_factory=dict)
    prm_sets: dict = field(default_factory=dict)               # 'P1000' -> list[str]
    calib_counts: Optional[np.ndarray] = None                  # (nch, ncal) raw counts
    calib_pos: Optional[np.ndarray] = None                     # (ncal,) stepper positions
    channel_info: list = field(default_factory=list)           # [{number, fc, wl, name}]
    init_pos: Optional[np.ndarray] = None
    init_raw: Optional[np.ndarray] = None                      # (nch, npts)
    pos: Optional[np.ndarray] = None                           # (npts,) stepper positions of scans
    raw: Optional[np.ndarray] = None                           # (nscan, nch, npts) float32 file values
    time_s: Optional[np.ndarray] = None                        # (nscan,) seconds from start
    scan_dir: Optional[np.ndarray] = None
    meta: dict = field(default_factory=dict)                   # per-scan arrays
    events: list = field(default_factory=list)
    fixed_angle: Optional[dict] = None

    # ------------------------------------------------------------------ helpers
    @property
    def n_channels(self) -> int:
        if self.raw is not None:
            return self.raw.shape[1]
        if self.init_raw is not None:
            return self.init_raw.shape[0]
        if isinstance(self.fixed_angle, dict) and "values" in self.fixed_angle:
            return int(np.asarray(self.fixed_angle["values"]).shape[0])
        return int(self.calib_attrs.get("channels", 0) or 0)

    @property
    def n_scans(self) -> int:
        return 0 if self.raw is None else self.raw.shape[0]

    def prm(self, name: str, idx: int, default=None, cast=float):
        try:
            return cast(self.prm_sets[name][idx])
        except (KeyError, IndexError, ValueError):
            return default

    def wavelengths(self) -> list:
        """Laser wavelength (nm) per channel, from P1500[19:23] (fallback 670)."""
        out = []
        for c in range(self.n_channels):
            wl = None
            if c < len(self.channel_info):
                try:
                    wl = float(self.channel_info[c].get("wl"))
                except (TypeError, ValueError):
                    wl = None
            if not wl:
                wl = self.prm("P1500", 19 + c, None)
            if not wl or wl < 200 or wl > 2000:
                wl = 670.0
            out.append(float(wl))
        return out

    def tir_calib_positions(self) -> list:
        """Air critical-angle stepper position per channel found at instrument calibration."""
        out = []
        for c in range(self.n_channels):
            v = self.prm("P1500", 26 + c, None)
            out.append(float(v) if v else 1930.0)
        return out

    def flow_cell_names(self) -> list:
        names = self.prm_sets.get("P2000", [])
        out = []
        for c in range(self.n_channels):
            nm = names[c].strip() if c < len(names) else ""
            out.append(_unescape(nm) if nm else f"Ch{c + 1}")
        return out

    def channel_labels(self) -> list:
        wls = self.wavelengths()
        fcs = self.flow_cell_names()
        return [f"Ch{c + 1} {fcs[c]} {wls[c]:.0f}nm" for c in range(self.n_channels)]

    def calibration_on(self, pos: np.ndarray) -> np.ndarray:
        """Calibration counts interpolated to the given positions, shape (nch, len(pos))."""
        if self.calib_counts is None:
            return np.full((self.n_channels, len(pos)), 10000.0)
        return np.vstack([np.interp(pos, self.calib_pos, self.calib_counts[c])
                          for c in range(self.calib_counts.shape[0])])


# ---------------------------------------------------------------------- parsing
def _floats(s: str) -> np.ndarray:
    s = s.strip().strip(";")
    if not s:
        return np.zeros(0)
    try:
        return np.array(s.split(";"), dtype=np.float64)
    except ValueError:
        vals = []
        for t in s.split(";"):
            try:
                vals.append(float(t))
            except ValueError:
                vals.append(np.nan)
        return np.array(vals)


def read_spr2(path: str, progress: Optional[Callable[[float], None]] = None,
              cancelled: Optional[Callable[[], bool]] = None) -> Measurement:
    """Parse an .spr2 file. ``progress`` receives a fraction 0..1."""
    m = Measurement(path=path)
    size = max(os.path.getsize(path), 1)
    with open(path, "r", encoding="latin-1", newline="") as f:
        _parse(m, f, size, progress, cancelled)
    _finish_fixed_angle(m)
    if progress is not None:
        progress(1.0)
    return m


def _parse(m: Measurement, lines, size: int = 1, progress=None, cancelled=None) -> None:
    """Fill ``m`` from an iterable of text lines of an .spr2 file (the whole file or parts of it)."""
    section = None          # header / calibration / init / scan / meta
    sub = None              # current nested element name
    tctrl = None
    cur_ch = None
    cal_channels = []
    scan_meta = None
    scan_lines = []         # per scan: list of (ch, start_pos, values-string)
    scan_hdrs = []
    scan_metas = []
    init_lines = []
    ev = None
    ev_sub = None
    done_bytes = 0
    last_report = 0

    if True:
        for line in lines:
            done_bytes += len(line)
            if progress is not None and done_bytes - last_report > 4_000_000:
                last_report = done_bytes
                progress(0.9 * done_bytes / size)
                if cancelled is not None and cancelled():
                    raise InterruptedError("cancelled")
            s = line.strip()
            if not s:
                continue

            # --- scan data lines are by far the most common: test first
            if section == "fixed" and m.fixed_angle is not None:
                if s.startswith("</fixed_angle") or s.startswith("</fa_data"):
                    section = None
                else:
                    m.fixed_angle["lines"].append(s)
                continue
            if s.startswith("<ch number=") and "start_pos" in s and s.endswith("</ch>"):
                a = _attrs(s[: s.index(">")])
                vals = s[s.index(">") + 1: -5]
                tgt = scan_lines[-1] if section == "scan" else init_lines
                tgt.append((int(a.get("number", len(tgt))), float(a.get("start_pos", 0)), vals))
                continue

            if s.startswith("<scan ") or s == "<scan>":
                section = "scan"
                scan_hdrs.append(_attrs(s))
                scan_lines.append([])
                scan_meta = {}
                scan_metas.append(scan_meta)
                continue
            if s.startswith("<init_scan"):
                section = "init"
                m.header.setdefault("_init_attrs", _attrs(s))
                scan_meta = {}
                m.header["_init_meta"] = scan_meta
                continue
            if s.startswith("</scan>") or s.startswith("</init_scan>"):
                section = None
                scan_meta = None
                continue

            if section in ("scan", "init") and scan_meta is not None:
                if s.startswith("<t_ctrl"):
                    tctrl = _attrs(s).get("ch", "t").lower()
                    continue
                if s.startswith("</t_ctrl"):
                    tctrl = None
                    continue
                mm = _SIMPLE_RE.match(s)
                if mm:
                    key = mm.group(1) if tctrl is None else f"t_{tctrl}_{mm.group(1)}"
                    scan_meta[key] = mm.group(2)
                continue

            if s.startswith("<header"):
                section = "header"
                continue
            if s.startswith("</header"):
                section = None
                continue
            if s.startswith("<calibration"):
                section = "calibration"
                m.calib_attrs = _attrs(s)
                continue
            if s.startswith("</calibration"):
                section = None
                continue
            if s.startswith("<meta_data"):
                section = "meta"
                continue
            if s.startswith("</meta_data"):
                section = None
                continue
            if s.startswith("<fixed_angle") or s.startswith("<fa_data"):
                section = "fixed"
                m.fixed_angle = {"lines": []}
                continue

            if section == "header":
                if s.startswith("<t_ctrl"):
                    tctrl = _attrs(s).get("ch", "t")
                    m.temp_ctrl_consts[tctrl] = {}
                    continue
                if s.startswith("</t_ctrl"):
                    tctrl = None
                    continue
                mm = _SIMPLE_RE.match(s)
                if mm:
                    if tctrl:
                        m.temp_ctrl_consts[tctrl][mm.group(1)] = mm.group(2)
                    else:
                        m.header[mm.group(1)] = _unescape(mm.group(2))
                elif s.startswith("<") and s.endswith("/>"):
                    pass
                continue

            if section == "calibration":
                if s.startswith("<prm_set"):
                    a = _attrs(s[: s.index(">")])
                    body = s[s.index(">") + 1:]
                    if "</prm_set>" in body:
                        body = body[: body.index("</prm_set>")]
                    m.prm_sets[a.get("set", f"P{len(m.prm_sets)}")] = [_unescape(x) for x in body.split(";")]
                    continue
                if s.startswith("<ch "):
                    cur_ch = {"number": int(_attrs(s).get("number", len(cal_channels)))}
                    cal_channels.append(cur_ch)
                    sub = None
                    continue
                if cur_ch is not None:
                    if s.startswith("<fc>"):
                        sub = "fc"
                        continue
                    if s.startswith("<laser>"):
                        sub = "laser"
                        continue
                    if s.startswith("</fc") or s.startswith("</laser"):
                        sub = None
                        continue
                    if s.startswith("<data>"):
                        body = s[6:]
                        if body.endswith("</data>"):
                            body = body[:-7]
                        cur_ch["data"] = body
                        continue
                    if s.startswith("</ch"):
                        cur_ch = None
                        continue
                    mm = _SIMPLE_RE.match(s)
                    if mm:
                        key = mm.group(1)
                        if sub == "fc" and key == "number":
                            key = "fc"
                        elif sub == "laser":
                            key = {"wl": "wl", "name": "laser_name"}.get(key, key)
                        cur_ch[key] = mm.group(2)
                continue

            if section == "meta":
                if s.startswith("<event"):
                    a = _attrs(s)
                    try:
                        t = float(a.get("elapsed", "0"))
                    except ValueError:
                        t = 0.0
                    ev = Event(time_s=t, type=a.get("type", ""), timestamp=a.get("ts", ""))
                    ev_sub = None
                    continue
                if s.startswith("</event"):
                    if ev is not None:
                        m.events.append(ev)
                    ev = None
                    continue
                if ev is not None:
                    if s.startswith("<concentration"):
                        ev_sub = "conc"
                        continue
                    if s.startswith("</concentration"):
                        ev_sub = None
                        continue
                    mm = _SIMPLE_RE.match(s)
                    if mm:
                        k, v = mm.group(1), _unescape(mm.group(2))
                        if ev_sub == "conc" and k == "value":
                            try:
                                ev.concentration = float(v)
                            except ValueError:
                                pass
                        elif ev_sub == "conc" and k == "unit":
                            ev.conc_unit = "" if v.strip() == "-" else v.strip()
                        elif k == "sample":
                            ev.sample = v
                        elif k == "comment":
                            ev.comment = v
                        elif k == "flowulmin":
                            try:
                                ev.flow_ul_min = float(v)
                            except ValueError:
                                pass
                        elif k == "flowchannels":
                            ev.flow_channels = v
                continue


    # ----------------------------------------------------------- calibration
    if cal_channels:
        cal_channels.sort(key=lambda d: d["number"])
        arrs = [_floats(c.get("data", "")) for c in cal_channels]
        n = min(len(a) for a in arrs) if arrs else 0
        if n > 0:
            m.calib_counts = np.vstack([a[:n] for a in arrs])
            step = float(m.calib_attrs.get("step_len", 10) or 10)
            start = float(m.calib_attrs.get("start_pos", 0) or 0)
            m.calib_pos = start + step * np.arange(n)
        for c in cal_channels:
            m.channel_info.append({k: c.get(k) for k in ("number", "fc", "wl", "laser_name")})

    # ----------------------------------------------------------- initial scan
    ia = m.header.get("_init_attrs", {})
    if init_lines:
        init_lines.sort(key=lambda t: t[0])
        step = float(ia.get("step_len", 10) or 10)
        arrs = [_floats(t[2]) for t in init_lines]
        n = min(len(a) for a in arrs)
        m.init_raw = np.vstack([a[:n] for a in arrs]).astype(np.float64)
        m.init_pos = init_lines[0][1] + step * np.arange(n)
        if ia.get("dir", "Forward").lower().startswith("back"):
            m.init_pos = init_lines[0][1] - step * np.arange(n)

    # ----------------------------------------------------------- scans
    if scan_lines:
        nscan = len(scan_lines)
        nch = max(len(sl) for sl in scan_lines)
        # Keep only complete scans
        keep = [i for i, sl in enumerate(scan_lines) if len(sl) == nch]
        # Determine common grid
        geoms = set()
        for i in keep:
            h = scan_hdrs[i]
            geoms.add((scan_lines[i][0][1], float(h.get("step_len", 10) or 10),
                       h.get("dir", "Forward")[:1].upper()))
        if len(geoms) == 1:
            start, step, d = next(iter(geoms))
            lens = [len(scan_lines[i][0][2]) for i in keep]
            npts = None
            data = []
            for k, i in enumerate(keep):
                sl = sorted(scan_lines[i], key=lambda t: t[0])
                joined = ";".join(t[2] for t in sl)
                v = np.fromstring(joined, sep=";", dtype=np.float32) if hasattr(np, "fromstring") else _floats(joined).astype(np.float32)
                if v.size % nch:
                    v = np.concatenate([_floats(t[2]) for t in sl]).astype(np.float32)
                p = v.size // nch
                if npts is None:
                    npts = p
                if p != npts:
                    vv = np.full((nch, npts), np.nan, np.float32)
                    for c, t in enumerate(sl):
                        a = _floats(t[2])[:npts]
                        vv[c, : a.size] = a
                    data.append(vv)
                else:
                    data.append(v.reshape(nch, npts))
                if progress is not None and k % 500 == 0:
                    progress(0.9 + 0.1 * k / max(len(keep), 1))
                    if cancelled is not None and cancelled():
                        raise InterruptedError("cancelled")
            raw = np.stack(data)
            pos = start + (step if d != "B" else -step) * np.arange(npts)
        else:
            # Heterogeneous scans: put everything on a union grid
            allpos = []
            for i in keep:
                h = scan_hdrs[i]
                st = float(h.get("step_len", 10) or 10)
                sgn = -1 if h.get("dir", "F")[:1].upper() == "B" else 1
                for (_, sp, vals) in scan_lines[i]:
                    n = vals.count(";") + 1
                    allpos.append(sp + sgn * st * np.arange(n))
            st = min(float(scan_hdrs[i].get("step_len", 10) or 10) for i in keep)
            lo = min(a.min() for a in allpos)
            hi = max(a.max() for a in allpos)
            pos = np.arange(lo, hi + st / 2, st)
            raw = np.full((len(keep), nch, pos.size), np.nan, np.float32)
            for k, i in enumerate(keep):
                h = scan_hdrs[i]
                stp = float(h.get("step_len", 10) or 10)
                sgn = -1 if h.get("dir", "F")[:1].upper() == "B" else 1
                for (c, sp, vals) in scan_lines[i]:
                    a = _floats(vals)
                    pp = sp + sgn * stp * np.arange(a.size)
                    o = np.argsort(pp)
                    raw[k, c] = np.interp(pos, pp[o], a[o], left=np.nan, right=np.nan)
        if pos[0] > pos[-1]:
            pos = pos[::-1]
            raw = raw[:, :, ::-1]
        m.pos = pos.astype(np.float64)
        m.raw = np.ascontiguousarray(raw, dtype=np.float32)
        m.time_s = np.array([float(scan_hdrs[i].get("rtime", 0) or 0) / 1000.0 for i in keep])
        m.scan_dir = np.array([scan_hdrs[i].get("dir", "Forward") for i in keep])
        # scan meta -> arrays
        keys = set()
        for i in keep:
            keys.update(scan_metas[i].keys())
        for key in sorted(keys):
            vals = [scan_metas[i].get(key, "") for i in keep]
            try:
                m.meta[key] = np.array([float(v) if v not in ("", None) else np.nan for v in vals])
            except ValueError:
                m.meta[key] = np.array(vals, dtype=object)


# ------------------------------------------------------------------ fixed-angle data
FIXED_MAX_POINTS = 5        # "scans" with fewer points than this are fixed-angle samples


_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _parse_fixed_lines(lines: list):
    """Best-effort reader for a <fixed_angle>/<fa_data> block.

    Accepted shapes (one row per time point): records with a time attribute
    (rtime [ms] / elapsed / time / t [s]) followed by <ch number="c">value</ch> children, or plain
    numeric rows "time;v_ch0;v_ch1..." (';', ',' or tab separated). Returns (t_s, Y[nch, n]) or None.
    """
    rows, cur = [], None
    for s in lines:
        if s.startswith("<") and not s.startswith("<ch") and not s.startswith("</"):
            a = _attrs(s)
            tkey = next((k for k in ("rtime", "elapsed", "time", "t") if k in a), None)
            if tkey is not None:
                try:
                    t = float(a[tkey]) / (1000.0 if tkey == "rtime" else 1.0)
                except ValueError:
                    continue
                cur = [t, {}]
                rows.append(cur)
            continue
        if s.startswith("<ch") and cur is not None and ">" in s:
            a = _attrs(s[: s.index(">")])
            body = s[s.index(">") + 1:].replace("</ch>", "").strip().strip(";")
            try:
                cur[1][int(a.get("number", len(cur[1])))] = float(body.split(";")[0])
            except ValueError:
                pass
            continue
        if not s.startswith("<"):
            nums = _NUM_RE.findall(s)
            if len(nums) >= 2:
                rows.append([float(nums[0]), {i: float(v) for i, v in enumerate(nums[1:])}])
    rows = [r for r in rows if r[1]]
    if len(rows) < 2:
        return None
    nch = max(max(r[1]) for r in rows) + 1
    t = np.array([r[0] for r in rows], float)
    Y = np.full((nch, len(rows)), np.nan)
    for j, r in enumerate(rows):
        for c, v in r[1].items():
            Y[c, j] = v
    return t, Y


def _finish_fixed_angle(m: Measurement) -> None:
    """Turn fixed-angle data into m.fixed_angle = {time_s, values (nch, n), pos, source}.

    SPR Navi stores fixed-angle samples either as very short "scans" (one stepper position per
    sample) or in a separate block; both end up in the same structure.  The angular-scan arrays are
    cleared when the file holds only fixed-angle samples."""
    fa = m.fixed_angle
    if m.raw is not None and m.pos is not None and m.pos.size < FIXED_MAX_POINTS:
        vals = np.nanmean(m.raw, axis=2).T.astype(float)            # (nch, nscan)
        pos = float(np.nanmean(m.pos))
        m.fixed_angle = {"time_s": m.time_s.copy(), "values": vals, "pos": pos, "source": "scans"}
        m.raw = None
        m.pos = None
        m.time_s = None
        m.scan_dir = None
        return
    if isinstance(fa, dict) and "lines" in fa and "values" not in fa:
        r = _parse_fixed_lines(fa["lines"])
        if r is None:
            m.fixed_angle = {"lines_count": len(fa["lines"]), "source": "unparsed"}
        else:
            pos = None
            for k in ("pos", "position", "angle_pos", "start_pos"):
                try:
                    pos = float(m.header.get(k)) if m.header.get(k) else pos
                except ValueError:
                    pass
            m.fixed_angle = {"time_s": r[0], "values": r[1], "pos": pos, "source": "block"}


def fixed_angle_series(m: Measurement, normalize: bool = True):
    """(t_s, Y[nch, n]) of fixed-angle intensity, calibrated like the scans when possible."""
    fa = m.fixed_angle
    if not isinstance(fa, dict) or "values" not in fa:
        return None
    Y = np.asarray(fa["values"], float)
    if normalize and m.calib_counts is not None and fa.get("pos") is not None:
        cal = m.calibration_on(np.array([fa["pos"]], float))[:, 0]
        if Y.shape[0] == cal.shape[0] and np.all(cal > 0):
            Y = Y * (10000.0 / cal)[:, None]
    return np.asarray(fa["time_s"], float), Y


# ------------------------------------------------------------ fast header / summary read
_HEAD_STOP = ("<scan ", "<scan>", "<fixed_angle", "<fa_data")


def _head_lines(f, limit=64_000_000):
    n = 0
    for line in f:
        n += len(line)
        s = line.lstrip()
        if s.startswith(_HEAD_STOP) or n > limit:
            return
        yield line


def read_summary(path: str, tail_bytes: int = 4_000_000) -> Measurement:
    """Header, calibration, initial scan and events of an .spr2 file without reading the scans.

    Reads the beginning of the file up to the first scan and the end of the file from <meta_data>.
    Also fills header['_last_time_s'] (time of the last scan, from the tail) and
    header['_scan_bytes'] (size of the first scan block, used to estimate the number of scans)."""
    m = Measurement(path=path)
    size = os.path.getsize(path)
    with open(path, "r", encoding="latin-1", newline="") as f:
        _parse(m, _head_lines(f))
    with open(path, "rb") as fb:
        span = min(size, tail_bytes)
        while True:
            fb.seek(size - span)
            tail = fb.read(span).decode("latin-1")
            k = tail.find("<meta_data")
            if k >= 0 or span >= size or span >= 64_000_000:
                break
            span = min(size, span * 4)
        last_rt = [mm for mm in re.finditer(r'<scan [^>]*rtime="([0-9.eE+-]+)"', tail)]
        if last_rt:
            try:
                m.header["_last_time_s"] = float(last_rt[-1].group(1)) / 1000.0
            except ValueError:
                pass
        if k >= 0:
            _parse(m, tail[k:].splitlines(True))
        # size of one scan, to estimate the number of scans
        fb.seek(0)
        blk = fb.read(min(size, 8_000_000)).decode("latin-1")
        a = blk.find("<scan ")
        b = blk.find("<scan ", a + 6) if a >= 0 else -1
        if a >= 0 and b > a:
            m.header["_scan_bytes"] = b - a
            body = size - a - (len(tail) - k if k >= 0 else 0)
            m.header["_n_scans_est"] = max(0, int(round(body / (b - a))))
    _finish_fixed_angle(m)
    return m


def read_calibration(path: str, n_channels: Optional[int] = None):
    """Calibration spectrum from another file, for 'Select calibration'.

    * .spr2: the <calibration> block (instrument calibration at the time of that measurement).
    * text/CSV: first column stepper position, then one column of counts per channel.
    Returns dict(counts (nch, n), pos (n,), attrs, prm_sets, source)."""
    if path.lower().endswith(".spr2"):
        m = Measurement(path=path)
        with open(path, "r", encoding="latin-1", newline="") as f:
            _parse(m, _head_lines(f))
        if m.calib_counts is None:
            raise ValueError("No calibration spectrum found in " + os.path.basename(path))
        return {"counts": m.calib_counts, "pos": m.calib_pos, "attrs": dict(m.calib_attrs),
                "prm_sets": dict(m.prm_sets), "source": path}
    rows = []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            nums = _NUM_RE.findall(line) if not line.lstrip().startswith("#") else []
            if len(nums) >= 2 and not re.search(r"[A-Za-df-z]", line):
                rows.append([float(x) for x in nums])
    if len(rows) < 10:
        raise ValueError("Expected columns: stepper position, counts ch1, counts ch2 …")
    w = min(len(r) for r in rows)
    a = np.array([r[:w] for r in rows], float)
    counts = a[:, 1:].T
    if n_channels and counts.shape[0] == 1 and n_channels > 1:
        counts = np.repeat(counts, n_channels, axis=0)
    return {"counts": counts, "pos": a[:, 0], "attrs": {}, "prm_sets": {}, "source": path}


# ------------------------------------------------------------------ disk cache
def _cache_dir() -> str:
    from .paths import cache_dir
    return cache_dir()


def clear_cache() -> int:
    """Delete every cached file. Returns the number removed."""
    d = _cache_dir()
    n = 0
    for f in os.listdir(d):
        if f.endswith(".npz"):
            try:
                os.remove(os.path.join(d, f))
                n += 1
            except OSError:
                pass
    return n


def is_cached(path: str) -> bool:
    try:
        return os.path.exists(cache_key(path))
    except OSError:
        return False


def cache_key(path: str) -> str:
    st = os.stat(path)
    h = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|v3".encode()).hexdigest()
    return os.path.join(_cache_dir(), h + ".npz")


def save_cache(m: Measurement) -> None:
    import pickle
    try:
        fn = cache_key(m.path)
        small = {k: getattr(m, k) for k in ("header", "temp_ctrl_consts", "calib_attrs", "prm_sets",
                                             "channel_info", "events", "fixed_angle")}
        meta_obj = {k: v for k, v in m.meta.items() if v.dtype == object}
        meta_num = {f"meta__{k}": v for k, v in m.meta.items() if v.dtype != object}
        arrs = {k: getattr(m, k) for k in ("calib_counts", "calib_pos", "init_pos", "init_raw",
                                            "pos", "raw", "time_s") if getattr(m, k) is not None}
        blob = np.frombuffer(pickle.dumps((small, meta_obj)), dtype=np.uint8)
        np.savez(fn + ".tmp.npz", _blob=blob, **arrs, **meta_num)
        os.replace(fn + ".tmp.npz", fn)
    except Exception:
        pass


def load_cache(path: str) -> Optional[Measurement]:
    import pickle
    try:
        fn = cache_key(path)
        if not os.path.exists(fn):
            return None
        z = np.load(fn, allow_pickle=False)
        small, meta_obj = pickle.loads(z["_blob"].tobytes())
        m = Measurement(path=path)
        for k, v in small.items():
            setattr(m, k, v)
        for k in ("calib_counts", "calib_pos", "init_pos", "init_raw", "pos", "raw", "time_s"):
            if k in z.files:
                setattr(m, k, z[k])
        m.meta = dict(meta_obj)
        for k in z.files:
            if k.startswith("meta__"):
                m.meta[k[6:]] = z[k]
        return m
    except Exception:
        return None


def open_measurement(path: str, progress=None, cancelled=None, use_cache=True) -> Measurement:
    if use_cache:
        m = load_cache(path)
        if m is not None:
            _finish_fixed_angle(m)
            if progress:
                progress(1.0)
            return m
    m = read_spr2(path, progress, cancelled)
    if use_cache:
        save_cache(m)
    return m


# ------------------------------------------------------------ Data Viewer cache
CACHE_PARAM_NAMES = ["PeakMinAngle", "PeakMinIntensity", "TirAngle", "TirIntensity",
                     "PeakAngle-TirAngle", "PeakAmplitude", "PW_0.25_Intensity", "PW_0.25_Height",
                     "SteepestFallAngle", "SteepestFallIntensity", "Centroid", "WeightedCentroid"]


def read_viewer_cache(path: str):
    """Read an 'SPR Navi Data Viewer' parameter cache (*.spr2.<serial>-<date>.bin).

    Returns (time_min[nscan], params[nscan, nch, 12], extra[nscan, nch, 5]).
    """
    b = open(path, "rb").read()
    n = int.from_bytes(b[:4], "big")
    nch = int.from_bytes(b[12:16], "big")
    rec = np.dtype([("p", ">f4", 12), ("scan", ">u4"), ("ch", ">u2"), ("q", ">f4", 5)])
    blk = np.dtype([("t", ">f8"), ("nch", ">u4"), ("r", rec, nch)])
    a = np.frombuffer(b, dtype=blk, count=n, offset=4)
    return a["t"].astype(float), a["r"]["p"].astype(float), a["r"]["q"].astype(float)
