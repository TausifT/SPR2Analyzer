"""Kinetic and affinity fitting of injection curves (TraceDrawer-style 1:1 Langmuir, and for kinetic
titrations also mass transport, cooperative (Hill) and heterogeneous-ligand models)."""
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


TITRATION_MODELS = {
    "1:1": "1:1 Langmuir",
    "mt": "1:1 + mass transport",
    "hill": "Cooperative (Hill)",
    "het": "Heterogeneous ligand (2 sites)",
}


def _segments(schedule):
    """[(start, end, conc, k)] for buffer gaps (k=None) and injections, in time order."""
    out, last = [], -np.inf
    for k, (a, b, c) in enumerate(schedule):
        out.append((last, a, 0.0, None))
        out.append((a, b, c, k))
        last = b
    out.append((last, np.inf, 0.0, None))
    return out


def _mt_model(t, schedule, ka, kd, Rmax, km, bulks=None):
    """1:1 binding limited by transport to the surface (two-compartment model):
    dR/dt = (ka·C·(Rmax−R) − kd·R) / (1 + ka·(Rmax−R)/km)."""
    from scipy.integrate import solve_ivp
    t = np.asarray(t, float)
    out = np.zeros_like(t)
    R = 0.0
    t_first = schedule[0][0] if schedule else 0.0
    for a, b, c, k in _segments(schedule):
        a = max(a, t_first)
        b = min(b, t[-1]) if t.size else b
        if b <= a:
            continue
        m = (t >= a) & (t < b)

        def rhs(_, r, c=c):
            free = max(Rmax - r[0], 0.0)
            return [(ka * c * free - kd * r[0]) / (1.0 + ka * free / km)]
        te = t[m]
        sol = solve_ivp(rhs, (a, b), [R], t_eval=np.r_[te, b] if te.size else [b], method="LSODA",
                        rtol=1e-6, atol=1e-9 * max(abs(Rmax), 1e-9))
        if te.size:
            out[m] = sol.y[0][:-1] + (bulks[k] if (k is not None and bulks is not None) else 0.0)
        R = float(sol.y[0][-1])
    if t.size:
        last = t >= t[-1]
        out[last] = R if not (t[-1] < t_first) else 0.0
    return out


def _model_spec(model, ymax, ka0, kd0):
    """names, start points, bounds, unpack(x)->params, simulate(params, t, sch, bulks), eq(params, C)."""
    if model == "1:1":
        def unpack(x):
            return {"ka": 10 ** x[0], "kd": 10 ** x[1], "Rmax": x[2]}

        def sim(p, t, sch, B):
            return titration_model(t, sch, p["ka"], p["kd"], p["Rmax"], B)

        def eq(p, C):
            C = np.asarray(C, float)
            return p["Rmax"] * C / (C + p["kd"] / p["ka"])
        starts = [[np.log10(a), np.log10(d), 1.5 * ymax] for a in (ka0, 1e3, 1e4, 1e5, 1e6, 1e7)
                  for d in (kd0, 1e-4, 1e-3, 1e-2)]
        return starts, [0, -7, 0], [10, 1, np.inf], unpack, sim, eq
    if model == "hill":
        # rate = ka·C^n·(Rmax−R) − kd·R, with C in nM inside the fit to keep ka in a sane range
        def unpack(x):
            n = x[3]
            ka_nm = 10 ** x[0]
            return {"ka": ka_nm * 1e9 ** n, "ka_nM": ka_nm, "kd": 10 ** x[1], "Rmax": x[2], "n": n,
                    "K_half": (10 ** x[1] / ka_nm) ** (1 / n) * 1e-9}

        def sim(p, t, sch, B):
            return titration_model(t, [(a, b, (c * 1e9) ** p["n"]) for a, b, c in sch], p["ka_nM"], p["kd"],
                                   p["Rmax"], B)

        def eq(p, C):
            Cn = (np.asarray(C, float) * 1e9) ** p["n"]
            return p["Rmax"] * Cn / (Cn + p["kd"] / p["ka_nM"])
        starts = [[np.log10(a), np.log10(d), 1.5 * ymax, n] for a in (1e-6, 1e-4, 1e-2) for d in (1e-4, 1e-3, 1e-2)
                  for n in (1.0, 1.5, 2.5)]
        return starts, [-14, -7, 0, 0.3], [6, 1, np.inf, 6], unpack, sim, eq
    if model == "het":
        def unpack(x):
            return {"ka": 10 ** x[0], "kd": 10 ** x[1], "Rmax1": x[2], "ka2": 10 ** x[3], "kd2": 10 ** x[4],
                    "Rmax2": x[5], "Rmax": x[2] + x[5]}

        def sim(p, t, sch, B):
            return (titration_model(t, sch, p["ka"], p["kd"], p["Rmax1"], B)
                    + titration_model(t, sch, p["ka2"], p["kd2"], p["Rmax2"]))

        def eq(p, C):
            C = np.asarray(C, float)
            return (p["Rmax1"] * C / (C + p["kd"] / p["ka"]) + p["Rmax2"] * C / (C + p["kd2"] / p["ka2"]))
        starts = [[np.log10(a), np.log10(d), 0.8 * ymax, np.log10(a2), np.log10(d2), 0.4 * ymax]
                  for a, d in ((ka0, kd0), (1e4, 1e-4)) for a2, d2 in ((1e6, 1e-2), (1e5, 1e-3), (1e3, 1e-5))]
        return starts, [0, -7, 0, 0, -7, 0], [10, 1, np.inf, 10, 1, np.inf], unpack, sim, eq
    if model == "mt":
        def unpack(x):
            return {"ka": 10 ** x[0], "kd": 10 ** x[1], "Rmax": x[2], "km": 10 ** x[3]}

        def sim(p, t, sch, B):
            return _mt_model(t, sch, p["ka"], p["kd"], p["Rmax"], p["km"], B)

        def eq(p, C):
            C = np.asarray(C, float)
            return p["Rmax"] * C / (C + p["kd"] / p["ka"])
        starts = [[np.log10(a), np.log10(d), 1.2 * ymax, lk] for a in (1e4, 1e5, 1e6) for d in (1e-4, 1e-3)
                  for lk in (-1, 1, 3)]
        return starts, [0, -7, 0, -4], [10, 1, np.inf, 9], unpack, sim, eq
    raise ValueError(f"Unknown model {model!r}")


def fit_titration(t, y, schedule, fit_bulk=True, fit_drift=False, ka0=1e5, kd0=1e-3, model="1:1"):
    """Fit a kinetic titration with the chosen binding model (see TITRATION_MODELS), plus an
    optional bulk jump per injection and linear drift.

    t (s) and y should be baseline-corrected so the response before the first injection is ~0.
    Returns ka, kd, KD (for 'hill': K½, the concentration of half saturation), Rmax and the
    model's own parameters, with standard errors."""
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
    starts, lo0, hi0, unpack, sim, eq = _model_spec(model, ymax, ka0, kd0)
    hi0 = [10 * ymax if not np.isfinite(h) else h for h in hi0]     # keep Rmax physical
    npar = len(lo0)
    # the ODE model is slow: fit it on at most ~1500 points
    step = max(1, t.size // 1500) if model == "mt" else 1
    tf, yf = t[::step], y[::step]

    def split(x):
        p = unpack(x)
        B = x[npar:npar + n] if fit_bulk else None
        d = x[npar + (n if fit_bulk else 0)] if fit_drift else 0.0
        return p, B, d

    def full(x, tt):
        p, B, d = split(x)
        return sim(p, tt, schedule, B) + d * (tt - t[0])

    lo = list(lo0) + ([-np.inf] * n if fit_bulk else []) + ([-np.inf] if fit_drift else [])
    hi = list(hi0) + ([np.inf] * n if fit_bulk else []) + ([np.inf] if fit_drift else [])
    best = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for s0 in starts:
            x0 = list(np.clip(s0, np.array(lo0) + 1e-9, np.array(hi0) - 1e-9)) + \
                ([0.0] * n if fit_bulk else []) + ([0.0] if fit_drift else [])
            try:
                sol = least_squares(lambda x: full(x, tf) - yf, x0, bounds=(lo, hi),
                                    max_nfev=600 if model == "mt" else 3000)
            except Exception:  # noqa: BLE001
                continue
            if best is None or sol.cost < best.cost:
                best = sol
    if best is None:
        raise RuntimeError("The fit did not converge")
    sol = best
    p, B, d = split(sol.x)
    fit = full(sol.x, t)
    resid = y - fit
    chi2 = float(resid @ resid) / max(1, resid.size - sol.x.size)
    errs = {}
    try:
        cov = np.linalg.pinv(sol.jac.T @ sol.jac) * float(sol.fun @ sol.fun) / max(1, sol.fun.size - sol.x.size)
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
        logp = {"1:1": ("ka", "kd", None), "hill": ("ka", "kd", None, None), "mt": ("ka", "kd", None, "km"),
                "het": ("ka", "kd", None, "ka2", "kd2", None)}[model]
        linp = {"1:1": (None, None, "Rmax"), "hill": (None, None, "Rmax", "n"), "mt": (None, None, "Rmax", None),
                "het": (None, None, "Rmax1", None, None, "Rmax2")}[model]
        for i in range(npar):
            if logp[i]:
                errs[logp[i]] = p[logp[i]] * np.log(10) * se[i]
            if linp[i]:
                errs[linp[i]] = se[i]
        if model == "hill":
            # K½ = (kd/ka_nM)^(1/n) nM: propagate through log10 ka, log10 kd and n
            g = np.zeros(sol.x.size)
            lk = np.log(p["K_half"] * 1e9)
            g[0], g[1], g[3] = -np.log(10) / p["n"], np.log(10) / p["n"], -lk / p["n"]
            errs["KD"] = float(p["K_half"] * np.sqrt(max(g @ cov @ g, 0.0)))
        if model == "het":
            errs["Rmax"] = float(np.hypot(se[2], se[5]))
        if model != "hill":
            # KD = kd/ka: log10 KD = x[1] - x[0]
            v = cov[1, 1] + cov[0, 0] - 2 * cov[0, 1]
            errs["KD"] = float(p["kd"] / p["ka"] * np.log(10) * np.sqrt(max(v, 0.0)))
    except Exception:  # noqa: BLE001
        pass
    KD = p["K_half"] if model == "hill" else p["kd"] / p["ka"]
    # how far each injection got towards its own equilibrium, from the model without bulk/drift
    inj_E, inj_Req = [], []
    for a, b, c in schedule:
        r0, r1 = sim(p, np.array([a - 1e-6, b - 1e-6]), schedule, None)
        req = float(eq(p, c))
        inj_Req.append(req)
        inj_E.append(float((req - r1) / (req - r0)) if abs(req - r0) > 1e-12 * max(1.0, abs(req)) else np.nan)
    out = {"model": model, "model_label": TITRATION_MODELS[model], "ka": p["ka"], "kd": p["kd"], "KD": KD,
           "Rmax": float(p["Rmax"]), "params": {k: float(v) for k, v in p.items()},
           "bulk": [float(b) for b in B] if B is not None else [], "drift": float(d),
           "chi2": chi2, "errors": errs, "t": t, "y": y, "fit": fit,
           "rms": float(np.sqrt(np.mean(resid ** 2))), "inj_E": inj_E, "inj_Req": inj_Req,
           "eq": (lambda C, p=p: eq(p, C))}
    # parameters stuck on a bound are not determined by the data
    out["at_limit"] = [nm for nm, i, edge in (("kd", 1, lo0[1]), ("ka", 0, lo0[0]), ("ka", 0, hi0[0]))
                       if abs(sol.x[i] - edge) < 0.02]       # within 5 % of the bound
    for k in ("n", "km", "ka2", "kd2", "Rmax1", "Rmax2"):
        if k in p:
            out[k] = float(p[k])
    if model == "het":
        out["KD2"] = p["kd2"] / p["ka2"]
        if out["KD2"] < out["KD"]:          # site 1 is always the tighter-binding site
            for a_, b_ in (("ka", "ka2"), ("kd", "kd2"), ("KD", "KD2"), ("Rmax1", "Rmax2")):
                out[a_], out[b_] = out[b_], out[a_]
                if a_ in errs or b_ in errs:
                    errs[a_], errs[b_] = errs.get(b_, np.nan), errs.get(a_, np.nan)
            errs.pop("KD", None)
            out["params"].update({k: out[k] for k in ("ka", "kd", "ka2", "kd2", "Rmax1", "Rmax2")})
    return out


def titration_isotherm(t, y, schedule, report_s=10.0, result=None):
    """Response vs concentration for a kinetic titration, one point per injection.

    observed : mean response in the last `report_s` seconds of the injection (minus the fitted
               bulk jump of that injection when a fit result is given)
    start    : mean response in the `report_s` seconds before the injection started
    frac     : fraction of the way to equilibrium reached at the end of the injection, from the
               fitted model (1 - exp(-(ka*C + kd)*length) for 1:1)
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
            if result.get("inj_E") and k < len(result["inj_E"]):
                E = float(result["inj_E"][k])          # from the fitted model, any binding model
            else:
                E = float(np.exp(-(result["ka"] * c + result["kd"]) * (b - a)))
            row["frac"] = 1.0 - E
            if 1.0 - E > 1e-6:
                row["Req"] = (row["observed"] - r_start * E) / (1.0 - E)
                noise = result.get("rms", se_end)
                row["Req_se"] = float(np.hypot(noise / np.sqrt(max(me.sum(), 1)), noise * E / np.sqrt(max(ms.sum(), 1)))
                                      / (1.0 - E))
            if result.get("inj_Req") and k < len(result["inj_Req"]):
                row["Req_model"] = float(result["inj_Req"][k])
            else:
                kobs = result["ka"] * c + result["kd"]
                row["Req_model"] = result["ka"] * c * result["Rmax"] / kobs if kobs > 0 else np.nan
        rows.append(row)
    return rows
