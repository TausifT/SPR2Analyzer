"""Small synthetic .spr2 files in the SPR Navi XML layout, for tests."""
from __future__ import annotations

import numpy as np

from spr2analyzer.angle import AngleModel, prism_index
from spr2analyzer.fresnel import default_gold_model, model_curve

TIR_POS = [1930.0, 1940.0, 1950.0, 1960.0]
START, STEP, NPTS = 13800, 10, 1200


def angle_axis(ch=0):
    am = AngleModel(tir_pos=TIR_POS, wavelengths=[670.0] * 4)
    pos = START + STEP * np.arange(NPTS)
    return pos, am.angle(pos, ch)


def spr_curve(theta, shift=0.0):
    mdl = default_gold_model(670.0, prism_index(670.0))
    return model_curve(mdl, np.asarray(theta) - shift)


def shift_at(t_s, inj=((300, 600, 0.05), (900, 1200, 0.10))):
    """Angle shift (deg) over time: binding steps during the injections."""
    out = np.zeros_like(np.asarray(t_s, float))
    for a, b, amp in inj:
        out += np.where(t_s >= a, amp * (1 - np.exp(-(np.minimum(t_s, b) - a) / 60.0)), 0.0)
    return out


def _f(a):
    return ";".join(f"{v:.6f}" for v in a)


def write_spr2(path, n_scans=40, nch=2, dt=30.0, user="Alice", liquid="PBS", comment_word="BSA",
               fixed=False, calib_level=10000.0, events=None):
    """fixed=True writes 1-point scans (fixed-angle samples)."""
    L = ['<?xml version="1.0" encoding="ASCII" ?>', '<spr_navi_data version="0.3">', "\t<header>",
         f"\t\t<measurement_type>{'FIXED-ANGLE' if fixed else 'ANGULAR-SCAN'}</measurement_type>",
         "\t\t<start_time>2026-11-18T11:24:13.9</start_time>", f"\t\t<user>{user}</user>",
         f"\t\t<liquid>{liquid}</liquid>", "\t\t<temperature>25</temperature>",
         "\t\t<flow_rate>20 uL/min</flow_rate>", "\t\t<test_plan>synthetic</test_plan>",
         "\t\t<device_serial>999</device_serial>", '\t\t<t_ctrl ch="Flow">', "\t\t\t<gain>8087</gain>",
         "\t\t\t<offset>32107</offset>", "\t\t</t_ctrl>", "\t</header>"]
    ncal = 1400
    p1500 = ["0"] * 40
    for c in range(4):
        p1500[19 + c] = "670"
        p1500[26 + c] = f"{TIR_POS[c]:.0f}"
    L.append(f'\t<calibration device_serial="999" t="2026-11-17T11:47:04.0" channels="{nch}" step_len="10" '
             f'points="{ncal}" start_pos="13000">')
    L.append(f'\t\t<prm_set set="P1500">{";".join(p1500)}</prm_set>')
    L.append(f'\t\t<prm_set set="P2000">{";".join(f"FC{c + 1}" for c in range(nch))}</prm_set>')
    for c in range(nch):
        L += [f'\t\t<ch number="{c}">', "\t\t\t<fc>", f"\t\t\t\t<number>{c + 1}</number>", "\t\t\t</fc>",
              "\t\t\t<laser>", "\t\t\t\t<wl>670</wl>", "\t\t\t</laser>",
              f"\t\t\t<data>{_f(np.full(ncal, calib_level))}</data>", "\t\t</ch>"]
    L.append("\t</calibration>")
    k = calib_level / 10000.0
    L.append('\t<init_scan dir="Forward" step_len="10">')
    for c in range(nch):
        pos, th = angle_axis(c)
        L.append(f'\t\t<ch number="{c}" start_pos="{START}">{_f(spr_curve(th) * k)}</ch>')
    L.append("\t</init_scan>")
    t = np.arange(n_scans) * dt
    sh = shift_at(t)
    for i in range(n_scans):
        if fixed:
            L.append(f'\t<scan rtime="{t[i] * 1000:.0f}" dir="Forward" step_len="10">')
            L.append(f"\t\t<pump_v>{20 + (i % 3)}</pump_v>")
            for c in range(nch):
                pos, th = angle_axis(c)
                j = int(np.argmin(np.abs(th - 69.0)))
                v = spr_curve(th[j:j + 1], sh[i] * (1 + 0.2 * c))[0] * k
                L.append(f'\t\t<ch number="{c}" start_pos="{pos[j]:.0f}">{v:.6f}</ch>')
        else:
            L.append(f'\t<scan rtime="{t[i] * 1000:.0f}" dir="Forward" step_len="10">')
            L.append(f"\t\t<pump_v>{20 + (i % 3)}</pump_v>")
            L.append('\t\t<t_ctrl ch="flow">')
            L.append(f"\t\t\t<act>{32107 + 3000 + i}</act>")
            L.append("\t\t\t<set>2500</set>")
            L.append("\t\t</t_ctrl>")
            for c in range(nch):
                pos, th = angle_axis(c)
                L.append(f'\t\t<ch number="{c}" start_pos="{START}">{_f(spr_curve(th, sh[i] * (1 + 0.2 * c)) * k)}</ch>')
        L.append("\t</scan>")
    L.append("\t<meta_data>")
    evs = events if events is not None else [
        (300.0, f"#AS #INJECTION 1 DUAL LOOP START, {comment_word}", f"{comment_word} 10 nM", 10.0, "nM"),
        (600.0, "#AS #INJECTION 1 END", "-", 0.0, "-"),
        (900.0, f"#AS #INJECTION 2 DUAL LOOP START, {comment_word}", f"{comment_word} 50 nM", 50.0, "nM"),
        (1200.0, "#AS #FLOW:20.0", "-", 0.0, "-")]
    for (te, com, smp, conc, unit) in evs:
        L += [f'\t\t<event type="user" elapsed="{te:.6f}" ts="2026-11-18T11:30:00.0">', "\t\t\t<concentration>",
              f"\t\t\t\t<value>{conc:E}</value>", f"\t\t\t\t<unit>{unit}</unit>", "\t\t\t</concentration> ",
              f"\t\t\t<sample>{smp}</sample>", f"\t\t\t<comment>{com}</comment>", "\t\t\t<flowulmin>20.0</flowulmin>",
              "\t\t\t<flowchannels>Injection Valve: Inject; Inlet Valve: FC1; Outlet Valve: FC4;</flowchannels>",
              "\t\t</event> "]
    L += ["\t</meta_data> ", "</spr_navi_data>"]
    with open(path, "w", encoding="ascii", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")
    return path
