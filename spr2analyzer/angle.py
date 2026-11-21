"""Stepper position -> internal angle of incidence for MP-SPR Navi goniometers.

The goniometer rotates the beam linearly in stepper steps outside the prism.  The beam
enters a 60 deg prism face and is refracted, so the internal (reported) angle is

    theta_int = 60 + asin( sin(ext) / n_prism(lambda) )
    ext       = k * (pos - T_c) + ext0

``T_c`` is the stepper position of the air critical angle found for channel c at
instrument calibration (prm_set P1500[26..29]) and ``ext0`` is the external angle that
maps to the air critical angle asin(n_air / n_prism).  ``k`` = 2.22772e-3 deg/step.

Constants were recovered from BioNavis LayerSolver sessions (670 nm and 785 nm angle
axes reproduced to < 0.001 deg) and checked against the SPR Navi Data Viewer cache.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

D = np.pi / 180.0

# Prism dispersion: Cauchy fit through n(670 nm)=1.520117, n(785 nm)=1.516091
CAUCHY_A = 1.505281
CAUCHY_B = 0.0066605   # um^2


def prism_index(wl_nm: float) -> float:
    lam = wl_nm / 1000.0
    return CAUCHY_A + CAUCHY_B / lam ** 2


@dataclass
class AngleModel:
    tir_pos: list                         # per channel
    wavelengths: list                     # per channel, nm
    k_deg_per_step: float = 22.27720403e-4
    prism_apex: float = 60.0
    n_air: float = 1.000273
    n_override: list = field(default_factory=list)   # optional per-channel prism index
    offset_deg: float = 0.0               # global user offset

    def n(self, ch: int) -> float:
        if self.n_override and ch < len(self.n_override) and self.n_override[ch]:
            return float(self.n_override[ch])
        return prism_index(self.wavelengths[ch])

    def angle(self, pos, ch: int):
        n = self.n(ch)
        a = self.prism_apex * D
        thc = np.arcsin(self.n_air / n)
        ext0 = np.arcsin(n * np.sin(thc - a))
        ext = self.k_deg_per_step * D * (np.asarray(pos, float) - self.tir_pos[ch]) + ext0
        return (a + np.arcsin(np.clip(np.sin(ext) / n, -1, 1))) / D + self.offset_deg

    def angles(self, pos) -> np.ndarray:
        return np.vstack([self.angle(pos, c) for c in range(len(self.tir_pos))])

    @classmethod
    def from_measurement(cls, m) -> "AngleModel":
        return cls(tir_pos=m.tir_calib_positions(), wavelengths=m.wavelengths())
