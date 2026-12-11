import os

import numpy as np
import pytest

from spr2analyzer import spr2io
from spr2analyzer.session import Session
from synth import write_spr2


def test_read_full_file(spr2_file):
    m = spr2io.read_spr2(spr2_file)
    assert m.n_scans == 40 and m.n_channels == 2
    assert m.raw.shape == (40, 2, 1200)
    assert m.time_s[1] == pytest.approx(30.0)
    assert len(m.events) == 4 and m.events[0].is_injection_start
    assert m.events[2].concentration == 50 and m.events[2].conc_unit == "nM"
    assert m.header["user"] == "Alice"
    assert "pump_v" in m.meta and "t_flow_act" in m.meta
    s = Session(m)
    assert "flow actual" in s.temperatures()


def test_summary_reads_only_header_and_events(spr2_file):
    s = spr2io.read_summary(spr2_file)
    assert s.n_scans == 0 and s.raw is None
    assert s.header["user"] == "Alice" and len(s.events) == 4
    assert s.init_raw.shape == (2, 1200) and s.calib_counts.shape == (2, 1400)
    assert s.header["_n_scans_est"] == 40
    assert s.header["_last_time_s"] == pytest.approx(39 * 30.0)


def test_cache_roundtrip(spr2_file):
    m1 = spr2io.open_measurement(spr2_file)
    assert spr2io.is_cached(spr2_file)
    m2 = spr2io.open_measurement(spr2_file)
    assert np.array_equal(m1.raw, m2.raw) and len(m2.events) == 4
    assert spr2io.clear_cache() >= 1 and not spr2io.is_cached(spr2_file)


def test_select_calibration_from_other_file(tmp_path, spr2_file):
    other = write_spr2(str(tmp_path / "other.spr2"), n_scans=3, calib_level=20000.0)
    cal = spr2io.read_calibration(other)
    assert cal["counts"].shape == (2, 1400) and np.allclose(cal["counts"], 20000)
    s = Session(spr2io.read_spr2(spr2_file))
    r0 = s.R(0)[0].copy()
    s.set_calibration(cal)
    assert s.calibration_source == other
    assert np.allclose(s.R(0)[0], r0 / 2, rtol=1e-5)          # twice the counts -> half the reflectance
    s.set_calibration(None)
    assert np.allclose(s.R(0)[0], r0) and s.calibration_source is None


def test_calibration_text_file(tmp_path):
    fn = tmp_path / "cal.txt"
    pos = np.arange(1000, 1200, 10)
    with open(fn, "w") as f:
        f.write("# position counts1 counts2\n")
        for p in pos:
            f.write(f"{p}\t{p * 2}\t{p * 3}\n")
    cal = spr2io.read_calibration(str(fn))
    assert cal["counts"].shape == (2, pos.size) and cal["counts"][1, 0] == 3000


def test_fixed_angle_one_point_scans(tmp_path):
    fn = write_spr2(str(tmp_path / "fa.spr2"), n_scans=50, fixed=True)
    m = spr2io.read_spr2(fn)
    assert m.n_scans == 0 and m.fixed_angle["values"].shape == (2, 50)
    s = Session(m)
    assert s.fixed_only and s.has_sensorgram
    assert s.available_series() == ["FixedAngleIntensity"]
    y = s.series("FixedAngleIntensity", 0)
    assert y.shape == (50,) and np.all(np.isfinite(y))
    assert len(s.time_s) == 50 and not s.bad_mask(0).any()


def test_fixed_angle_block():
    lines = ['<point time="0.0">', '<ch number="0">0.30</ch>', '<ch number="1">0.40</ch>', "</point>",
             '<point time="1.5">', '<ch number="0">0.31</ch>', '<ch number="1">0.41</ch>', "</point>"]
    t, Y = spr2io._parse_fixed_lines(lines)
    assert list(t) == [0.0, 1.5] and Y.shape == (2, 2) and Y[1, 1] == pytest.approx(0.41)
    t, Y = spr2io._parse_fixed_lines(["0;0.1;0.2", "2;0.11;0.21", "4;0.12;0.22"])
    assert Y.shape == (2, 3) and t[-1] == 4


def test_viewer_parameter_set_matches_manual():
    from spr2analyzer.session import EXTRA_SERIES
    assert "FixedAngleIntensity" in EXTRA_SERIES and "PureKinetics" in EXTRA_SERIES
