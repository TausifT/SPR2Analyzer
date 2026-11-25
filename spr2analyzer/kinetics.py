"""Kinetic and affinity fitting of injection curves (TraceDrawer-style 1:1 Langmuir)."""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares, curve_fit


@dataclass
class Curve:
    name: str
    t: np.ndarray            # seconds, 0 = injection start
    y: np.ndarray
    conc: float = 0.0        # molar concentration (M)
    t_inj_end: float = 0.0   # seconds after injection start
    include: bool = True
    meta: dict = field(default_factory=dict)


UNIT_FACTORS = {"M": 1.0, "mM": 1e-3, "uM": 1e-6, "µM": 1e-6, "nM": 1e-9, "pM": 1e-12, "fM": 1e-15}


def conc_to_molar(value: float, unit: str) -> float:
    return float(value) * UNIT_FACTORS.get((unit or "nM").strip(), 1e-9)


def langmuir_11(t, C, ka, kd, Rmax, t_end, bulk=0.0, R0=0.0):
    """1:1 binding response. Association for 0<=t<=t_end, dissociation after."""
    t = np.asarray(t, float)
    kobs = ka * C + kd
    Req = ka * C * Rmax / kobs if kobs > 0 else 0.0
    y = np.zeros_like(t)
    a = (t >= 0) & (t <= t_end)
    y[a] = Req + (R0 - Req) * np.exp(-kobs * t[a]) + bulk
    Rend = Req + (R0 - Req) * np.exp(-kobs * t_end)
    d = t > t_end
    y[d] = Rend * np.exp(-kd * (t[d] - t_end))
    y[t < 0] = R0
    return y


def fit_global_11(curves, fit_bulk=True, local_rmax=False, ka0=1e5, kd0=1e-3, t_window=None):
    """Global 1:1 fit. Returns dict with ka, kd, KD, Rmax(s), bulks, chi2, fitted curves."""
    cs = [c for c in curves if c.include and c.conc > 0]
    if not cs:
        raise ValueError("Need at least one included curve with concentration > 0")
    ymax = max(np.nanmax(np.abs(c.y)) for c in cs) or 1.0
    # parameters: log10 ka, log10 kd, Rmax (global or per curve), bulk per curve
    nR = len(cs) if local_rmax else 1
    x0 = [np.log10(ka0), np.log10(kd0)] + [ymax * 1.5] * nR + ([0.0] * len(cs) if fit_bulk else [])
    lo = [0, -7] + [0] * nR + ([-np.inf] * len(cs) if fit_bulk else [])
    hi = [10, 1] + [np.inf] * nR + ([np.inf] * len(cs) if fit_bulk else [])

    def unpack(x):
        ka, kd = 10 ** x[0], 10 ** x[1]
        R = x[2:2 + nR]
        B = x[2 + nR:] if fit_bulk else np.zeros(len(cs))
        return ka, kd, R, B

    def sel(c):
        m = np.isfinite(c.y) & (c.t >= 0)
        if t_window is not None:
            m &= (c.t <= t_window)
        return m

    def resid(x):
        ka, kd, R, B = unpack(x)
        out = []
        for i, c in enumerate(cs):
            m = sel(c)
            yy = langmuir_11(c.t[m], c.conc, ka, kd, R[i if local_rmax else 0], c.t_inj_end, B[i])
            out.append(yy - c.y[m])
        return np.concatenate(out)

    best = None
    for kaa in (ka0, 1e3, 1e4, 1e6, 1e7):
        for kdd in (kd0, 1e-4, 1e-2):
            x = list(x0)
            x[0], x[1] = np.log10(kaa), np.log10(kdd)
            try:
                sol = least_squares(resid, x, bounds=(lo, hi), max_nfev=3000)
            except Exception:
                continue
            if best is None or sol.cost < best.cost:
                best = sol
    sol = best
    ka, kd, R, B = unpack(sol.x)
    n = sol.fun.size
    chi2 = float(sol.fun @ sol.fun) / max(1, n - sol.x.size)
    errs = {}
    try:
        cov = np.linalg.pinv(sol.jac.T @ sol.jac) * chi2
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
        errs["ka"] = ka * np.log(10) * se[0]
        errs["kd"] = kd * np.log(10) * se[1]
    except Exception:
        pass
    fits = []
    for i, c in enumerate(cs):
        tt = c.t
        fits.append((c, langmuir_11(tt, c.conc, ka, kd, R[i if local_rmax else 0], c.t_inj_end, B[i])))
    return {"ka": ka, "kd": kd, "KD": kd / ka, "Rmax": list(map(float, R)), "bulk": list(map(float, B)),
            "chi2": chi2, "errors": errs, "fits": fits}


def steady_state_affinity(conc, req, sigma=None, full=False):
    """Fit Req = Rmax*C/(KD + C). Returns (KD, Rmax, fitted function); with full=True also
    a dict with standard errors and R²."""
    conc = np.asarray(conc, float)
    req = np.asarray(req, float)
    ok = np.isfinite(conc) & np.isfinite(req) & (conc > 0)
    if sigma is not None:
        sigma = np.asarray(sigma, float)
        ok &= np.isfinite(sigma) & (sigma > 0)
    conc, req = conc[ok], req[ok]
    sg = sigma[ok] if sigma is not None else None
    if conc.size < 2:
        raise ValueError("Need >= 2 concentrations")
    f = lambda c, KD, Rmax: Rmax * c / (KD + c)
    best = None
    for kd0 in (np.median(conc), conc.min(), conc.max(), 10 * conc.max()):
        p0 = [kd0, max(req.max(), 1e-12) * (1 + kd0 / conc.max())]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                p, cov = curve_fit(f, conc, req, p0=p0, sigma=sg, absolute_sigma=False,
                                   bounds=([0, -np.inf], [np.inf, np.inf]), maxfev=20000)
        except Exception:  # noqa: BLE001
            continue
        r = req - f(conc, *p)
        if best is None or r @ r < best[2]:
            best = (p, cov, float(r @ r))
    if best is None:
        raise ValueError("Langmuir fit did not converge")
    p, cov, ss = best
    fn = (lambda c: f(np.asarray(c, float), *p))
    if not full:
        return float(p[0]), float(p[1]), fn
    se = np.sqrt(np.clip(np.diag(cov), 0, None)) if np.all(np.isfinite(cov)) else [np.nan, np.nan]
    tot = float(((req - req.mean()) ** 2).sum())
    return float(p[0]), float(p[1]), fn, {"KD_se": float(se[0]), "Rmax_se": float(se[1]),
                                         "r2": 1 - ss / tot if tot > 0 else np.nan, "n": int(conc.size)}


# ------------------------------------------------------------ kinetic titration
# Single-cycle kinetics: increasing concentrations injected one after another without
# regeneration, followed by one long dissociation.  Each segment has a constant analyte
# concentration (0 between injections), so the 1:1 model is solved piecewise exactly:
#     R(t) = Req + (R0 - Req) * exp(-(ka*C + kd) * (t - t0)),   Req = ka*C*Rmax / (ka*C + kd)

def titration_model(t, schedule, ka, kd, Rmax, bulks=None, R0=0.0):
    """schedule: list of (t_start, t_end, conc_M) sorted by time; t in seconds."""
    t = np.asarray(t, float)
    out = np.full_like(t, R0)
    bounds = []
    last = -np.inf
    for k, (a, b, c) in enumerate(schedule):
        bounds.append((last, a, 0.0, None))              # buffer before injection k
        bounds.append((a, b, c, k))                      # injection k
        last = b
    bounds.append((last, np.inf, 0.0, None))
    R = R0
    t_prev = None
    for (a, b, c, k) in bounds:
        if not np.isfinite(a):
            a = t.min() if t.size else 0.0
        if b <= a:
            continue
        kobs = ka * c + kd
        Req = ka * c * Rmax / kobs if (c > 0 and kobs > 0) else 0.0
        m = (t >= a) & (t < b)
        y = Req + (R - Req) * np.exp(-kobs * (t[m] - a))
        if k is not None and bulks is not None:
            y = y + bulks[k]
        out[m] = y
        if np.isfinite(b):
            R = Req + (R - Req) * np.exp(-kobs * (b - a))
    out[t < (schedule[0][0] if schedule else 0)] = R0
    return out


def fit_titration(t, y, schedule, fit_bulk=True, fit_drift=False, ka0=1e5, kd0=1e-3):
    """Fit ka, kd, Rmax (+ a bulk jump per injection, + optional linear drift).

    t (s) and y should be baseline-corrected so the response before the first injection is ~0."""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    if not schedule:
        raise ValueError("No injections defined")
    if not any(c > 0 for _, _, c in schedule):
        raise ValueError("At least one injection needs a concentration > 0")
    n = len(schedule)
    ymax = float(np.nanmax(np.abs(y))) or 1.0

    def unpack(x):
        ka, kd, Rm = 10 ** x[0], 10 ** x[1], x[2]
        i = 3
        B = x[i:i + n] if fit_bulk else None
        i += n if fit_bulk else 0
        d = x[i] if fit_drift else 0.0
        return ka, kd, Rm, B, d

    def model(x, tt):
        ka, kd, Rm, B, d = unpack(x)
        return titration_model(tt, schedule, ka, kd, Rm, B) + d * (tt - t[0])

    lo = [0, -7, 0] + ([-np.inf] * n if fit_bulk else []) + ([-np.inf] if fit_drift else [])
    hi = [10, 1, np.inf] + ([np.inf] * n if fit_bulk else []) + ([np.inf] if fit_drift else [])
    best = None
    for kaa in (ka0, 1e3, 1e4, 1e5, 1e6, 1e7):
        for kdd in (kd0, 1e-4, 1e-3, 1e-2):
            x0 = [np.log10(kaa), np.log10(kdd), 1.5 * ymax] + ([0.0] * n if fit_bulk else []) + ([0.0] if fit_drift else [])
            try:
                sol = least_squares(lambda x: model(x, t) - y, x0, bounds=(lo, hi), max_nfev=3000)
            except Exception:
                continue
            if best is None or sol.cost < best.cost:
                best = sol
    sol = best
    ka, kd, Rm, B, d = unpack(sol.x)
    chi2 = float(sol.fun @ sol.fun) / max(1, sol.fun.size - sol.x.size)
    errs = {}
    try:
        cov = np.linalg.pinv(sol.jac.T @ sol.jac) * chi2
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
        errs = {"ka": ka * np.log(10) * se[0], "kd": kd * np.log(10) * se[1], "Rmax": se[2]}
    except Exception:
        pass
    return {"ka": ka, "kd": kd, "KD": kd / ka, "Rmax": float(Rm),
            "bulk": [float(b) for b in B] if B is not None else [], "drift": float(d),
            "chi2": chi2, "errors": errs, "t": t, "y": y, "fit": model(sol.x, t),
            "rms": float(np.sqrt(np.mean(sol.fun ** 2)))}


def titration_isotherm(t, y, schedule, report_s=10.0, result=None):
    """Response vs concentration for a kinetic titration, one point per injection.

    observed : mean response in the last `report_s` seconds of the injection (minus the fitted
               bulk jump of that injection when a fit result is given)
    start    : mean response in the `report_s` seconds before the injection started
    frac     : fraction of the way to equilibrium reached at the end of the injection,
               1 - exp(-(ka*C + kd)*length), from the kinetic fit
    Req      : equilibrium response extrapolated from start → observed with the fitted
               kobs:  Req = (R_end - R_start*E) / (1 - E),  E = exp(-kobs*length).
               Its error grows as 1/frac, so short injections give uncertain Req."""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    rows = []
    for k, (a, b, c) in enumerate(schedule):
        me = (t >= b - report_s) & (t <= b) & np.isfinite(y)
        ms = (t >= a - report_s) & (t < a) & np.isfinite(y)
        if not me.any():
            continue
        r_end = float(np.mean(y[me]))
        se_end = float(np.std(y[me], ddof=1) / np.sqrt(me.sum())) if me.sum() > 2 else np.nan
        r_start = float(np.mean(y[ms])) if ms.any() else 0.0
        row = {"k": k, "conc": c, "start": r_start, "observed": r_end, "observed_se": se_end,
               "frac": np.nan, "Req": np.nan, "Req_se": np.nan}
        if result is not None:
            if result.get("bulk"):
                row["observed"] = r_end - result["bulk"][k]
                # back-to-back injections: the window before this one lies inside the previous injection
                mid = a - report_s / 2
                for j, (aj, bj, _) in enumerate(schedule):
                    if j != k and aj <= mid < bj:
                        r_start -= result["bulk"][j]
                        row["start"] = r_start
            kobs = result["ka"] * c + result["kd"]
            E = float(np.exp(-kobs * (b - a)))
            row["frac"] = 1.0 - E
            if 1.0 - E > 1e-6:
                row["Req"] = (row["observed"] - r_start * E) / (1.0 - E)
                noise = result.get("rms", se_end)
                row["Req_se"] = float(np.hypot(noise / np.sqrt(max(me.sum(), 1)), noise * E / np.sqrt(max(ms.sum(), 1)))
                                      / (1.0 - E))
            row["Req_model"] = result["ka"] * c * result["Rmax"] / kobs if kobs > 0 else np.nan
        rows.append(row)
    return rows
