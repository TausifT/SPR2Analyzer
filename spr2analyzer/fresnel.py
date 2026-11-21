"""Multilayer Fresnel (transfer-matrix) model of Kretschmann SPR reflectance and fitting,
similar in spirit to BioNavis LayerSolver / Winspall.

Angles are internal angles of incidence in the prism (degrees), p-polarised light.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
from scipy.optimize import least_squares

D = np.pi / 180.0

# Typical optical constants (n, k) at common MP-SPR wavelengths
MATERIALS = {
    "Au": {670: (0.165, 3.65), 785: (0.150, 4.80), 635: (0.185, 3.35), 532: (0.54, 2.23), 850: (0.16, 5.35)},
    "Cr": {670: (3.20, 3.30), 785: (3.40, 3.40), 635: (3.10, 3.30), 532: (2.70, 3.30), 850: (3.50, 3.50)},
    "Ti": {670: (2.40, 3.30), 785: (2.70, 3.40), 635: (2.30, 3.20), 532: (2.10, 2.95), 850: (2.85, 3.45)},
    "Water": {670: (1.3311, 0), 785: (1.3289, 0), 635: (1.3317, 0), 532: (1.3337, 0), 850: (1.3280, 0)},
    "PBS": {670: (1.3345, 0), 785: (1.3323, 0), 635: (1.3351, 0), 532: (1.3371, 0), 850: (1.3314, 0)},
    "Air": {670: (1.000273, 0), 785: (1.000273, 0), 635: (1.000273, 0), 532: (1.000273, 0), 850: (1.000273, 0)},
    "Protein": {670: (1.45, 0), 785: (1.45, 0), 635: (1.45, 0), 532: (1.45, 0), 850: (1.45, 0)},
    "SiO2": {670: (1.456, 0), 785: (1.454, 0), 635: (1.457, 0), 532: (1.461, 0), 850: (1.453, 0)},
    "Polymer": {670: (1.50, 0), 785: (1.50, 0), 635: (1.50, 0), 532: (1.50, 0), 850: (1.50, 0)},
}


def material_nk(name: str, wl: float):
    tab = MATERIALS.get(name)
    if not tab:
        return None
    keys = np.array(sorted(tab))
    n = np.interp(wl, keys, [tab[k][0] for k in keys])
    k = np.interp(wl, keys, [tab[k][1] for k in keys])
    return float(n), float(k)


@dataclass
class Layer:
    name: str
    n: float
    k: float = 0.0
    d_nm: float = 0.0              # 0 for semi-infinite (first/last)
    fit_n: bool = False
    fit_k: bool = False
    fit_d: bool = False


@dataclass
class LayerModel:
    layers: list = field(default_factory=list)   # [prism, ..., medium]
    wavelength_nm: float = 670.0
    angle_offset: float = 0.0
    scale: float = 1.0
    background: float = 0.0
    fit_offset: bool = True
    fit_scale: bool = True
    fit_background: bool = False

    def to_dict(self):
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d["layers"] = [Layer(**x) for x in d.get("layers", [])]
        return cls(**d)


def reflectance_p(theta_deg, nk, d_nm, wl_nm):
    """p-polarised reflectance for a stack.

    nk: complex refractive indices [n0 (prism), n1, ..., nN (medium)]
    d_nm: thicknesses of the inner layers [d1, ..., d(N-1)]
    """
    th = np.asarray(theta_deg, float) * D
    nk = np.asarray(nk, complex)
    eps = nk ** 2
    kx2 = (nk[0] * np.sin(th)) ** 2
    kz = np.sqrt(eps[:, None] - kx2[None, :] + 0j)
    kz = np.where(kz.imag < 0, -kz, kz)
    q = kz / eps[:, None]
    k0 = 2 * np.pi / wl_nm
    M11 = np.ones_like(th, complex)
    M12 = np.zeros_like(th, complex)
    M21 = np.zeros_like(th, complex)
    M22 = np.ones_like(th, complex)
    for j in range(1, len(nk) - 1):
        beta = k0 * kz[j] * d_nm[j - 1]
        c, s = np.cos(beta), np.sin(beta)
        a11, a12, a21, a22 = c, -1j * s / q[j], -1j * q[j] * s, c
        M11, M12, M21, M22 = (M11 * a11 + M12 * a21, M11 * a12 + M12 * a22,
                              M21 * a11 + M22 * a21, M21 * a12 + M22 * a22)
    q0, qN = q[0], q[-1]
    num = (M11 + M12 * qN) * q0 - (M21 + M22 * qN)
    den = (M11 + M12 * qN) * q0 + (M21 + M22 * qN)
    r = num / den
    return np.abs(r) ** 2


def model_curve(model: LayerModel, theta):
    nk = [complex(L.n, L.k) for L in model.layers]
    ds = [L.d_nm for L in model.layers[1:-1]]
    R = reflectance_p(np.asarray(theta) - model.angle_offset, nk, ds, model.wavelength_nm)
    return model.background + model.scale * R


def _pack(model: LayerModel):
    x, names, lo, hi = [], [], [], []
    for i, L in enumerate(model.layers):
        if L.fit_n:
            x.append(L.n); names.append((i, "n")); lo.append(0.01); hi.append(5.0)
        if L.fit_k:
            x.append(L.k); names.append((i, "k")); lo.append(0.0); hi.append(10.0)
        if L.fit_d and 0 < i < len(model.layers) - 1:
            x.append(L.d_nm); names.append((i, "d_nm")); lo.append(0.0); hi.append(5000.0)
    if model.fit_offset:
        x.append(model.angle_offset); names.append((-1, "angle_offset")); lo.append(-5); hi.append(5)
    if model.fit_scale:
        x.append(model.scale); names.append((-1, "scale")); lo.append(0.3); hi.append(2.0)
    if model.fit_background:
        x.append(model.background); names.append((-1, "background")); lo.append(-0.5); hi.append(0.5)
    return np.array(x, float), names, np.array(lo), np.array(hi)


def _unpack(model: LayerModel, x, names):
    for v, (i, attr) in zip(x, names):
        if i < 0:
            setattr(model, attr, float(v))
        else:
            setattr(model.layers[i], attr, float(v))


def fit_model(model: LayerModel, theta, R, weights=None):
    """Least-squares fit of the free parameters. Returns (model, info dict)."""
    import copy
    mdl = copy.deepcopy(model)
    x0, names, lo, hi = _pack(mdl)
    theta = np.asarray(theta, float)
    R = np.asarray(R, float)
    ok = np.isfinite(R)
    theta, R = theta[ok], R[ok]
    w = np.ones_like(R) if weights is None else np.asarray(weights, float)[ok]
    if x0.size == 0:
        res = model_curve(mdl, theta) - R
        return mdl, {"rms": float(np.sqrt(np.mean(res ** 2))), "params": {}, "errors": {}}
    x0 = np.clip(x0, lo + 1e-9, hi - 1e-9)

    def resid(x):
        _unpack(mdl, x, names)
        return (model_curve(mdl, theta) - R) * w

    sol = least_squares(resid, x0, bounds=(lo, hi), x_scale="jac", max_nfev=4000)
    _unpack(mdl, sol.x, names)
    res = sol.fun
    dof = max(1, res.size - sol.x.size)
    s2 = float(res @ res) / dof
    errs = {}
    try:
        J = sol.jac
        cov = np.linalg.pinv(J.T @ J) * s2
        for (i, a), e in zip(names, np.sqrt(np.clip(np.diag(cov), 0, None))):
            errs[(i, a)] = float(e)
    except Exception:
        pass
    params = {(i, a): float(v) for (i, a), v in zip(names, sol.x)}
    return mdl, {"rms": float(np.sqrt(np.mean(res ** 2))), "params": params, "errors": errs,
                 "success": bool(sol.success), "message": sol.message}


def default_gold_model(wl: float, prism_n: float, medium: str = "Water") -> LayerModel:
    cr = material_nk("Cr", wl)
    au = material_nk("Au", wl)
    med = material_nk(medium, wl)
    return LayerModel(
        layers=[Layer("Prism/glass", prism_n, 0.0, 0.0),
                Layer("Cr", cr[0], cr[1], 2.0),
                Layer("Au", au[0], au[1], 50.0, fit_n=True, fit_k=True, fit_d=True),
                Layer("Bulk: " + medium, med[0], med[1], 0.0, fit_n=True)],
        wavelength_nm=wl)


def de_feijter_mass(dn_layer_d_nm: float, dn: float, dndc: float = 0.185) -> float:
    """Surface mass (ng/cm^2) from layer thickness d (nm) and Δn: Γ = d*Δn/(dn/dc) [d in nm, dn/dc mL/g]."""
    return dn_layer_d_nm * dn / dndc * 100.0  # nm * (1) / (cm3/g) -> 1e-7 cm * g/cm3 = 1e-7 g/cm2 = 100 ng/cm2
