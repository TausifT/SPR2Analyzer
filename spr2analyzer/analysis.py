"""MP-SPR curve parameters (the 'Operation' list of the SPR Navi Data Viewer).

All functions are vectorised over many scans of one channel: ``theta`` is (npts,) and
``R`` is (nscan, npts) calibrated reflectance.

Parameters (definitions follow the SPR Navi software manual, section 3.2.1):
    PeakMinAngle / PeakMinIntensity   parabolic fit around the reflectance minimum
    TirAngle / TirIntensity           angle of steepest rise at the critical-angle edge;
                                      intensity read a fixed angular offset above it
    PeakAngle-TirAngle                PeakMinAngle - TirAngle
    PureKinetics                      PeakMinAngle - G * TirAngle (bulk-corrected)
    PeakAmplitude                     TirIntensity - PeakMinIntensity
    PW_0.25_Intensity                 peak width at R = 0.25
    PW_0.25_Height                    peak width at R = min + 0.25 * amplitude
    SteepestFallAngle / Intensity     steepest descent before the minimum
    Centroid                          first moment of the dip below R=0.4, weights (0.4-R)
    WeightedCentroid                  same with weights (0.4-R)^2
    FixedAngleIntensity               reflectance at a user angle
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import savgol_filter

PARAMS = [
    ("PeakMinAngle", "deg"),
    ("PeakMinIntensity", "R"),
    ("TirAngle", "deg"),
    ("TirIntensity", "R"),
    ("PeakAngle-TirAngle", "deg"),
    ("PeakAmplitude", "R"),
    ("PW_0.25_Intensity", "deg"),
    ("PW_0.25_Height", "deg"),
    ("SteepestFallAngle", "deg"),
    ("SteepestFallIntensity", "R"),
    ("Centroid", "deg"),
    ("WeightedCentroid", "deg"),
]
PARAM_NAMES = [p[0] for p in PARAMS]
ANGLE_PARAMS = {n for n, u in PARAMS if u == "deg"}


@dataclass
class AnalysisSettings:
    peak_fit_halfwidth_deg: float = 0.30    # parabola window around minimum (each side)
    smooth_points: int = 9                  # Savitzky-Golay window (points) for curve/derivative
    tir_smooth_points: int = 11             # Savitzky-Golay window for the TIR edge derivative
    tir_fit_halfwidth: int = 4              # points each side for locating the steepest rise
    sf_fit_halfwidth: int = 3               # points each side for locating the steepest fall
    tir_level_offset_deg: float = 0.22      # TirIntensity is read this far above the TIR angle
    centroid_level: float = 0.40
    width_level: float = 0.25
    weighted_power: float = 2.0
    min_search_from_tir: bool = True        # search SPR minimum only above the TIR angle


def _parabola_vertex(x, y):
    """Least-squares parabola per row. x,y: (n, w). Returns (xv, yv)."""
    xm = np.nanmean(x, axis=1, keepdims=True)
    X = x - xm
    ok = np.isfinite(y)
    X = np.where(ok, X, 0.0)
    Y = np.where(ok, y, 0.0)
    n = ok.sum(1)
    s1, s2, s3, s4 = X.sum(1), (X ** 2).sum(1), (X ** 3).sum(1), (X ** 4).sum(1)
    t0, t1, t2 = Y.sum(1), (X * Y).sum(1), (X ** 2 * Y).sum(1)
    A = np.stack([np.stack([s4, s3, s2], -1), np.stack([s3, s2, s1], -1),
                  np.stack([s2, s1, n.astype(float)], -1)], -2)
    b = np.stack([t2, t1, t0], -1)
    try:
        c = np.linalg.solve(A, b[..., None])[..., 0]
    except np.linalg.LinAlgError:
        c = np.array([np.linalg.lstsq(A[i], b[i], rcond=None)[0] for i in range(len(A))])
    a2, a1, a0 = c[:, 0], c[:, 1], c[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        xv = -a1 / (2 * a2)
    yv = a0 + a1 * xv + a2 * xv ** 2
    bad = ~(a2 > 0)
    xv = np.where(bad, np.nan, xv)
    return xv + xm[:, 0], np.where(bad, np.nan, yv)


def _gather(A, idx):
    """A (n, m), idx (n, w) -> values with clipping."""
    idx = np.clip(idx, 0, A.shape[1] - 1)
    return np.take_along_axis(A, idx, axis=1)


def _interp_sub(d, i):
    """Sub-sample vertex of 3-point parabola around integer index i of rows of d."""
    n = d.shape[1]
    i = np.clip(i, 1, n - 2)
    a = _gather(d, (i - 1)[:, None])[:, 0]
    b = _gather(d, i[:, None])[:, 0]
    c = _gather(d, (i + 1)[:, None])[:, 0]
    den = a - 2 * b + c
    with np.errstate(divide="ignore", invalid="ignore"):
        off = np.where(den != 0, 0.5 * (a - c) / den, 0.0)
    off = np.clip(np.nan_to_num(off), -1, 1)
    return i + off


def _value_at(theta, R, fidx):
    """Linear interpolation of rows of R at fractional indices."""
    i0 = np.clip(np.floor(fidx).astype(int), 0, R.shape[1] - 2)
    f = fidx - i0
    y0 = _gather(R, i0[:, None])[:, 0]
    y1 = _gather(R, (i0 + 1)[:, None])[:, 0]
    return y0 + f * (y1 - y0), theta[i0] + f * (theta[i0 + 1] - theta[i0])


def _crossing(theta, R, level, start, direction):
    """Find where row crosses `level`, walking from index `start` in `direction` (-1/+1).

    Returns interpolated angle (nan if not found)."""
    n, m = R.shape
    j = np.arange(m)[None, :]
    above = R >= level[:, None]
    if direction < 0:
        mask = above & (j < start[:, None])
        k = np.where(mask.any(1), m - 1 - np.argmax(mask[:, ::-1], axis=1), -1)
        k2 = k + 1
    else:
        mask = above & (j > start[:, None])
        k = np.where(mask.any(1), np.argmax(mask, axis=1), -1)
        k2 = k - 1
    ok = k >= 0
    k = np.clip(k, 0, m - 1)
    k2 = np.clip(k2, 0, m - 1)
    y1 = _gather(R, k[:, None])[:, 0]
    y2 = _gather(R, k2[:, None])[:, 0]
    x1, x2 = theta[k], theta[k2]
    with np.errstate(divide="ignore", invalid="ignore"):
        x = x1 + (level - y1) * (x2 - x1) / (y2 - y1)
    x = np.where(np.isfinite(x), x, x1)
    return np.where(ok, x, np.nan)


def compute_parameters(theta: np.ndarray, R: np.ndarray, s: AnalysisSettings = AnalysisSettings(),
                       chunk: int = 2000) -> dict:
    """Compute all MP-SPR parameters. Returns dict name -> (nscan,) arrays."""
    R = np.asarray(R, dtype=np.float64)
    if R.ndim == 1:
        R = R[None, :]
    out = {k: [] for k in PARAM_NAMES}
    for a in range(0, R.shape[0], chunk):
        part = _compute(theta, R[a:a + chunk], s)
        for k in PARAM_NAMES:
            out[k].append(part[k])
    return {k: np.concatenate(v) for k, v in out.items()}


def _deriv_vertex(theta, d, i, hw, sign):
    """Sub-sample location of an extremum of derivative rows ``d`` near index ``i``
    by least-squares parabola over +-hw points.  sign=+1 for maxima, -1 for minima."""
    m = d.shape[1]
    idx = i[:, None] + np.arange(-hw, hw + 1)[None, :]
    x = theta[np.clip(idx, 0, m - 1)]
    y = -sign * _gather(d, idx)
    y = np.where((idx >= 0) & (idx < m), y, np.nan)
    xv, _ = _parabola_vertex(x, y)
    ok = np.isfinite(xv) & (xv >= x[:, 0]) & (xv <= x[:, -1])
    return np.where(ok, xv, theta[np.clip(i, 0, m - 1)])


def _interp_rows(theta, R, x):
    """Row-wise linear interpolation of R at angles x."""
    m = R.shape[1]
    k = np.clip(np.searchsorted(theta, x) , 1, m - 1)
    x0, x1 = theta[k - 1], theta[k]
    y0 = _gather(R, (k - 1)[:, None])[:, 0]
    y1 = _gather(R, k[:, None])[:, 0]
    f = (x - x0) / (x1 - x0)
    return y0 + f * (y1 - y0)


def _compute(theta, R, s: AnalysisSettings):
    n, m = R.shape
    good = np.isfinite(R)
    Rf = np.where(good, R, np.nanmean(R, axis=1, keepdims=True))
    Rf = np.nan_to_num(Rf, nan=1.0)
    dth = float(np.median(np.diff(theta)))
    rows = np.arange(n)
    j = np.arange(m)[None, :]

    def odd(w):
        w = max(5, int(w) | 1)
        return min(w, (m // 2) * 2 - 1)

    Rs = savgol_filter(Rf, odd(s.smooth_points), 2, axis=1)
    dR = savgol_filter(Rf, odd(s.smooth_points), 2, deriv=1, axis=1) / dth
    dR_t = savgol_filter(Rf, odd(s.tir_smooth_points), 2, deriv=1, axis=1) / dth

    # coarse minimum and steepest fall before it
    imin0 = np.argmin(Rs, axis=1)
    before = j < imin0[:, None]
    isf0 = np.argmin(np.where(before, dR, np.inf), axis=1)

    # --- TIR: steepest rise before the steepest fall
    dpos = np.where(j < isf0[:, None], dR_t, -np.inf)
    irise = np.argmax(dpos, axis=1)
    has_rise = _gather(dR_t, irise[:, None])[:, 0] > 0
    has_rise &= irise > 0
    tir_ang = _deriv_vertex(theta, dR_t, irise, s.tir_fit_halfwidth, +1)
    tir_int = _interp_rows(theta, Rs, np.minimum(tir_ang + s.tir_level_offset_deg, theta[-1]))
    tir_ang = np.where(has_rise, tir_ang, np.nan)
    tir_int = np.where(has_rise, tir_int, np.nan)

    # --- SPR minimum (searched above the TIR edge)
    if s.min_search_from_tir:
        lo = np.where(has_rise, irise + int(round(s.tir_level_offset_deg / dth)), 0)
        imin = np.argmin(np.where(j >= lo[:, None], Rs, np.inf), axis=1)
    else:
        imin = imin0
    hw = max(2, int(round(s.peak_fit_halfwidth_deg / dth)))
    idx = imin[:, None] + np.arange(-hw, hw + 1)[None, :]
    xs = theta[np.clip(idx, 0, m - 1)]
    ys = np.where((idx >= 0) & (idx < m), _gather(Rf, idx), np.nan)
    pk_ang, pk_int = _parabola_vertex(xs, ys)
    inside = (pk_ang >= xs[:, 0]) & (pk_ang <= xs[:, -1])
    pk_ang = np.where(inside, pk_ang, theta[imin])
    pk_int = np.where(inside, pk_int, Rs[rows, imin])

    # --- steepest fall between TIR edge and minimum
    fall = (j < imin[:, None]) & (j > irise[:, None])
    dneg = np.where(fall, dR, np.inf)
    isf = np.argmin(dneg, axis=1)
    sf_ok = np.isfinite(_gather(dneg, isf[:, None])[:, 0])
    sf_ang = _deriv_vertex(theta, dR, isf, s.sf_fit_halfwidth, -1)
    sf_int = _interp_rows(theta, Rs, sf_ang)
    sf_ang = np.where(sf_ok, sf_ang, np.nan)
    sf_int = np.where(sf_ok, sf_int, np.nan)

    # --- widths
    lvl1 = np.full(n, s.width_level)
    pw_int = _crossing(theta, Rs, lvl1, imin, +1) - _crossing(theta, Rs, lvl1, imin, -1)
    pw_int = np.where(pk_int < s.width_level, pw_int, np.nan)
    amp = tir_int - pk_int
    lvl2 = pk_int + s.width_level * amp
    pw_h = _crossing(theta, Rs, lvl2, imin, +1) - _crossing(theta, Rs, lvl2, imin, -1)

    # --- centroids: first moment of the dip below centroid_level
    L = s.centroid_level
    depth = np.clip(L - Rf, 0, None)
    w1 = depth
    w2 = depth ** s.weighted_power
    with np.errstate(divide="ignore", invalid="ignore"):
        cen = (w1 * theta[None, :]).sum(1) / w1.sum(1)
        wcen = (w2 * theta[None, :]).sum(1) / w2.sum(1)
    no_dip = ~(w1.sum(1) > 0)
    cen = np.where(no_dip, np.nan, cen)
    wcen = np.where(no_dip, np.nan, wcen)

    return {
        "PeakMinAngle": pk_ang,
        "PeakMinIntensity": pk_int,
        "TirAngle": tir_ang,
        "TirIntensity": tir_int,
        "PeakAngle-TirAngle": pk_ang - tir_ang,
        "PeakAmplitude": amp,
        "PW_0.25_Intensity": pw_int,
        "PW_0.25_Height": pw_h,
        "SteepestFallAngle": sf_ang,
        "SteepestFallIntensity": sf_int,
        "Centroid": cen,
        "WeightedCentroid": wcen,
    }


def _half_area(theta, wts):
    tot = wts.sum(1)
    cs = np.cumsum(wts, axis=1) - 0.5 * wts
    half = 0.5 * tot
    k = np.argmax(cs >= half[:, None], axis=1)
    k = np.clip(k, 1, len(theta) - 1)
    c0 = np.take_along_axis(cs, (k - 1)[:, None], 1)[:, 0]
    c1 = np.take_along_axis(cs, k[:, None], 1)[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        f = np.where(c1 > c0, (half - c0) / (c1 - c0), 0.0)
    out = theta[k - 1] + f * (theta[k] - theta[k - 1])
    return np.where(tot > 0, out, np.nan)


def fixed_angle_intensity(theta, R, angle):
    """Reflectance at a fixed angle for every scan (linear interpolation)."""
    R = np.atleast_2d(R)
    i = np.searchsorted(theta, angle)
    i = int(np.clip(i, 1, len(theta) - 1))
    f = (angle - theta[i - 1]) / (theta[i] - theta[i - 1])
    return R[:, i - 1] + f * (R[:, i] - R[:, i - 1])


def steepest_fall_cursor(theta, R):
    """Angle of the steepest descent of a single curve (Init Scan cursor)."""
    p = compute_parameters(theta, np.atleast_2d(R))
    return float(p["SteepestFallAngle"][0])


# --------------------------------------------------------------- signal tools
def baseline_correct(t, y, t0, t1, mode="level"):
    """Return y corrected using the window [t0, t1]: 'level', 'slope', 'slope+level'."""
    sel = (t >= min(t0, t1)) & (t <= max(t0, t1)) & np.isfinite(y)
    if sel.sum() < 2:
        return y.copy()
    out = y.astype(float).copy()
    if "slope" in mode:
        c = np.polyfit(t[sel], y[sel], 1)
        out = out - c[0] * (t - t[sel][0])
    if "level" in mode:
        out = out - np.nanmean(out[sel])
    return out


def moving_average(y, n):
    if n <= 1:
        return y
    k = np.ones(n) / n
    yp = np.pad(y, (n // 2, n - 1 - n // 2), mode="edge")
    return np.convolve(yp, k, mode="valid")


def noise_rms(y, n=20):
    """RMS noise estimate from residual of a moving average."""
    y = np.asarray(y, float)
    y = y[np.isfinite(y)]
    if y.size < n + 2:
        return np.nan
    return float(np.std(y - moving_average(y, n)))


# ------------------------------------------------------------- glitch removal
def _robust_outliers(y, w, k, min_abs=0.0):
    """Points deviating from a running median (window w) by > max(k*robust SD, min_abs)."""
    from scipy.ndimage import median_filter
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    if ok.sum() < max(5, w // 2):
        return ~ok, y
    yi = np.interp(np.arange(y.size), np.flatnonzero(ok), y[ok])
    med = median_filter(yi, size=w, mode="nearest")
    r = yi - med
    sd = 1.4826 * np.median(np.abs(r - np.median(r)))
    thr = max(k * sd, min_abs)
    if thr <= 0:
        thr = np.inf
    return (np.abs(r) > thr) | ~ok, med


def bad_scan_mask(p: dict, k: float = 8.0, w: int = 81, min_abs: float = 0.02) -> np.ndarray:
    """Flag scans of one channel that are disturbed (air bubbles, light drops, failed fits).

    Uses the reflectance levels, which collapse during bubbles even when some angle
    parameters still look plausible.  A wide running median keeps real binding steps."""
    n = len(p["PeakMinAngle"])
    mask = np.zeros(n, bool)
    for name in ("TirIntensity", "PeakMinIntensity", "PeakAmplitude"):
        m, _ = _robust_outliers(p[name], w, k, min_abs)
        mask |= m
    mask |= ~np.isfinite(p["PeakMinAngle"])
    # bubbles fade in/out over neighbouring scans: widen each flagged run by `pad` scans
    pad = 2
    grown = mask.copy()
    for s in range(1, pad + 1):
        grown[s:] |= mask[:-s]
        grown[:-s] |= mask[s:]
    return grown


def despike(y, mask=None, w: int = 7, k: float = 6.0):
    """Remove glitches: scans in ``mask`` (e.g. from :func:`bad_scan_mask`) plus short
    single-trace outliers (Hampel filter, window w).  Removed points are interpolated."""
    y = np.asarray(y, float).copy()
    if mask is not None:
        y[np.asarray(mask, bool)] = np.nan
    ok = np.isfinite(y)
    if ok.sum() < w:
        return y
    y = np.interp(np.arange(y.size), np.flatnonzero(ok), y[ok])
    bad, med = _robust_outliers(y, w, k)
    y[bad] = med[bad]
    return y
