import numpy as np
import pytest

from spr2analyzer.analysis import (PARAM_NAMES, baseline_correct, compute_parameters, fixed_angle_intensity,
                                   moving_average, despike)
from spr2analyzer.kinetics import Curve, fit_global_11, langmuir_11, steady_state_affinity, conc_to_molar
from synth import angle_axis, spr_curve


@pytest.fixture(scope="module")
def curves():
    _, th = angle_axis(0)
    shifts = np.array([0.0, 0.05, 0.10, 0.20])
    R = np.vstack([spr_curve(th, s) for s in shifts])
    return th, R, shifts


def test_all_operation_parameters_exist(curves):
    th, R, _ = curves
    p = compute_parameters(th, R)
    for name in ["PeakMinAngle", "PeakMinIntensity", "TirAngle", "TirIntensity", "PeakAngle-TirAngle",
                 "PeakAmplitude", "PW_0.25_Intensity", "PW_0.25_Height", "SteepestFallAngle",
                 "SteepestFallIntensity", "Centroid", "WeightedCentroid"]:
        assert name in PARAM_NAMES and name in p
        assert np.all(np.isfinite(p[name])), name


def test_peak_minimum_matches_fine_grid(curves):
    th, R, shifts = curves
    p = compute_parameters(th, R)
    fine = np.linspace(th[0], th[-1], 40001)
    true = np.array([fine[np.argmin(spr_curve(fine, s))] for s in shifts])
    assert np.allclose(p["PeakMinAngle"], true, atol=0.01)
    # the minimum follows the applied shift
    assert np.allclose(p["PeakMinAngle"] - p["PeakMinAngle"][0], shifts, atol=0.005)
    assert np.all(p["PeakAmplitude"] > 0)
    assert np.allclose(p["PeakAngle-TirAngle"], p["PeakMinAngle"] - p["TirAngle"])
    assert np.allclose(p["PeakAmplitude"], p["TirIntensity"] - p["PeakMinIntensity"])
    assert np.all(p["SteepestFallAngle"] < p["PeakMinAngle"])
    assert np.all(p["TirAngle"] < p["SteepestFallAngle"])


def test_fixed_angle_intensity(curves):
    th, R, _ = curves
    a = th[300] + 0.3 * (th[301] - th[300])
    v = fixed_angle_intensity(th, R, a)
    assert np.allclose(v, R[:, 300] + 0.3 * (R[:, 301] - R[:, 300]))


def test_baseline_correction_modes():
    t = np.linspace(-60, 300, 361)
    y = 0.01 * t + 2.0
    assert abs(np.mean(baseline_correct(t, y, -60, 0, "level")[t <= 0])) < 1e-9
    ys = baseline_correct(t, y, -60, 0, "slope+level")
    assert np.allclose(ys, 0, atol=1e-9)


def test_moving_average_and_despike():
    y = np.ones(50)
    assert np.allclose(moving_average(y, 5), 1)
    y = 1 + 0.01 * np.random.default_rng(1).standard_normal(200)
    y[20] = 100
    assert despike(y)[20] < 2
    m = np.zeros(200, bool)
    m[50] = True
    assert abs(despike(y, m)[50] - 1) < 0.1


def test_global_11_fit_recovers_rates():
    ka, kd, Rmax = 2e5, 1e-3, 1.0
    cs = []
    for c in (10e-9, 30e-9, 100e-9):
        t = np.arange(0, 900, 2.0)
        cs.append(Curve(f"{c}", t, langmuir_11(t, c, ka, kd, Rmax, 300.0), c, 300.0))
    r = fit_global_11(cs, fit_bulk=False)
    assert r["ka"] == pytest.approx(ka, rel=0.02)
    assert r["kd"] == pytest.approx(kd, rel=0.02)
    assert r["KD"] == pytest.approx(kd / ka, rel=0.03)


def test_steady_state_affinity():
    C = np.array([1, 3, 10, 30, 100]) * 1e-9
    KD, Rmax = 10e-9, 2.0
    req = Rmax * C / (KD + C)
    k, r, f = steady_state_affinity(C, req)
    assert k == pytest.approx(KD, rel=1e-3) and r == pytest.approx(Rmax, rel=1e-3)
    assert conc_to_molar(5, "nM") == pytest.approx(5e-9)
