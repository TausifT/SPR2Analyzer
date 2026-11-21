"""Session: a loaded measurement plus derived, cached quantities shared by the UI."""
from __future__ import annotations

import numpy as np

from .angle import AngleModel
from .analysis import AnalysisSettings, compute_parameters, fixed_angle_intensity, PARAM_NAMES, bad_scan_mask
from .spr2io import Measurement

EXTRA_SERIES = ["PureKinetics", "FixedAngleIntensity"]


class Session:
    def __init__(self, m: Measurement):
        self.m = m
        self.angle_model = AngleModel.from_measurement(m)
        self.settings = AnalysisSettings()
        self.normalize = True                  # divide by calibration spectrum
        self._R = {}
        self.params = {}                       # ch -> {name: array}
        self.labels = m.channel_labels()
        self.fixed_angle = None                # deg, for FixedAngleIntensity
        self.pure_gain = {}                    # ch -> G for PureKinetics (default 1)
        self._bad = {}
        self.refresh_axes()

    # ---------------------------------------------------------------- axes
    def refresh_axes(self):
        m = self.m
        n = m.n_channels
        self.theta = [self.angle_model.angle(m.pos, c) for c in range(n)] if m.pos is not None else []
        self.init_theta = ([self.angle_model.angle(m.init_pos, c) for c in range(n)]
                           if m.init_pos is not None else [])
        self.cal = m.calibration_on(m.pos) if m.pos is not None else None
        self.init_cal = m.calibration_on(m.init_pos) if m.init_pos is not None else None
        self._R = {}

    @property
    def n_channels(self):
        return self.m.n_channels

    @property
    def n_scans(self):
        return self.m.n_scans

    @property
    def time_s(self):
        return self.m.time_s if self.m.time_s is not None else np.zeros(0)

    def R(self, ch: int) -> np.ndarray:
        """Calibrated reflectance for all scans of channel ch, (nscan, npts) float32."""
        if ch not in self._R:
            raw = self.m.raw[:, ch, :]
            if self.normalize and self.cal is not None:
                self._R[ch] = (raw * (10000.0 / self.cal[ch])[None, :]).astype(np.float32)
            else:
                self._R[ch] = raw
        return self._R[ch]

    def scan_curve(self, scan: int, ch: int):
        """scan = -1 -> initial scan."""
        if scan < 0:
            raw = self.m.init_raw[ch]
            y = raw * 10000.0 / self.init_cal[ch] if (self.normalize and self.init_cal is not None) else raw
            return self.init_theta[ch], y
        return self.theta[ch], self.R(ch)[scan].astype(float)

    def bad_mask(self, ch: int) -> np.ndarray:
        """Disturbed scans (bubbles, light drops, failed fits) for channel ch."""
        if ch not in self._bad:
            self._bad[ch] = bad_scan_mask(self.params[ch])
        return self._bad[ch]

    def compute_all(self, progress=None):
        self.params = {}
        self._bad = {}
        n = self.n_channels
        for c in range(n):
            self.params[c] = compute_parameters(self.theta[c], self.R(c), self.settings)
            if progress:
                progress((c + 1) / n)
        return self.params

    def series(self, name: str, ch: int) -> np.ndarray:
        """Time series of a parameter or instrument signal for channel ch."""
        if name in PARAM_NAMES:
            return self.params[ch][name]
        if name == "PureKinetics":
            p = self.params[ch]
            return p["PeakMinAngle"] - self.pure_gain.get(ch, 1.0) * p["TirAngle"]
        if name == "FixedAngleIntensity":
            a = self.fixed_angle
            if a is None:
                a = float(np.nanmedian(self.params[ch]["SteepestFallAngle"][:5]))
                self.fixed_angle = a
            return fixed_angle_intensity(self.theta[ch], self.R(ch), a)
        raise KeyError(name)

    # ------------------------------------------------------------ instrument
    def temperatures(self) -> dict:
        """Actual and set temperatures (degC) from scan metadata.

        T = gain * (act - offset) / 1e6, with header controller constants matched by order
        (verified against SPR Navi Data Viewer cache to 1e-6 degC)."""
        m = self.m
        consts = list(m.temp_ctrl_consts.values())
        out = {}
        names = []
        for k in m.meta:
            if k.startswith("t_") and k.endswith("_act"):
                nm = k[2:-4]
                if nm not in names:
                    names.append(nm)
        order = ["laser", "flow", "prism"]
        names.sort(key=lambda x: order.index(x) if x in order else 99)
        for i, nm in enumerate(names):
            act = m.meta.get(f"t_{nm}_act")
            st = m.meta.get(f"t_{nm}_set")
            if act is None:
                continue
            if i < len(consts):
                try:
                    g = float(consts[i]["gain"])
                    o = float(consts[i]["offset"])
                    out[f"{nm} actual"] = g * (act - o) / 1e6
                except (KeyError, ValueError):
                    pass
            if st is not None:
                out[f"{nm} set"] = st / 100.0
        return out

    def time_axis(self, unit="min"):
        f = {"s": 1.0, "min": 1 / 60.0, "h": 1 / 3600.0}[unit]
        return self.time_s * f

    def nearest_scan(self, t_s: float) -> int:
        if self.n_scans == 0:
            return -1
        return int(np.argmin(np.abs(self.time_s - t_s)))
