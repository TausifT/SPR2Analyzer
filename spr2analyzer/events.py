"""Event classification: short codes for common SPR Navi / autosampler events."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict


@dataclass
class EventCode:
    code: str          # short identifier shown on badges, e.g. "INJ"
    name: str          # human name
    color: str         # hex colour
    pattern: str       # case-insensitive regex matched against the comment (and type)
    enabled: bool = True


DEFAULT_CODES = [
    EventCode("INJ", "Injection start", "#e8590c", r"INJECTION.*START|INJECT(ION)?\s*$|^INJ\b"),
    EventCode("IEND", "Injection end", "#c2255c", r"INJECTION.*END"),
    EventCode("FLOW", "Flow rate set", "#1c7ed6", r"#FLOW:|FLOW RATE|PUMP SPEED"),
    EventCode("RFL", "Pump refill", "#0c8599", r"PUMP REFILL|REFILL"),
    EventCode("PRM", "Priming", "#7048e8", r"PRIM(E|ING)"),
    EventCode("RUN", "Run table start", "#2b8a3e", r"START RUN TABLE|RUN TABLE START|ROW START"),
    EventCode("FIN", "Run table finished", "#5c940d", r"RUN TABLE FINISHED|RUN TABLE END"),
    EventCode("WSH", "Wash", "#1098ad", r"WASH"),
    EventCode("BUB", "Bubble / kick", "#f08c00", r"BUBBLE|KICK"),
    EventCode("NOTE", "User note", "#495057", r"^__note__$"),
    EventCode("EVT", "Other event", "#868e96", r".*"),
]


def codes_to_json(codes) -> str:
    return json.dumps([asdict(c) for c in codes])


def codes_from_json(s: str):
    try:
        return [EventCode(**d) for d in json.loads(s)]
    except Exception:
        return [EventCode(**asdict(c)) for c in DEFAULT_CODES]


def classify(ev, codes) -> EventCode:
    text = ev.comment or ""
    if getattr(ev, "type", "") == "note":
        for c in codes:
            if c.code == "NOTE":
                return c
    for c in codes:
        if c.code == "NOTE":
            continue
        try:
            if re.search(c.pattern, text, re.I):
                return c
        except re.error:
            continue
    return codes[-1]


_NUM = r"[-+]?\d+(?:\.\d+)?"


def summary(ev, code: EventCode) -> str:
    """Compact human-readable one-liner for an event."""
    c = ev.comment or ""
    sample = re.sub(r"\s*-\s*$", "", (ev.sample or "").strip())
    conc = f"{ev.concentration:g} {ev.conc_unit}".strip() if ev.concentration else ""
    if code.code == "INJ":
        m = re.search(r"INJECTION\s+(\d+)\s+(\w+)\s+LOOP", c, re.I)
        loop = f"Inj {m.group(1)} ({m.group(2).lower()} loop)" if m else "Injection"
        src = re.search(r"START,\s*([^,]+)", c, re.I)
        parts = [loop, src.group(1).strip() if src else "", sample, conc]
        return " · ".join(p for p in parts if p)
    if code.code == "IEND":
        m = re.search(r"INJECTION\s+(\d+)", c, re.I)
        return f"End of inj {m.group(1)}" if m else "Injection end"
    if code.code == "FLOW":
        m = re.search(r"#FLOW:\s*(" + _NUM + ")", c, re.I)
        v = m.group(1) if m else (f"{ev.flow_ul_min:g}" if ev.flow_ul_min is not None else "?")
        return f"Flow {v} µL/min"
    if code.code == "RFL":
        m = re.search(r"@(\w+)", c)
        n = re.search(r"\((" + _NUM + r")\s*ul left,\s*(" + _NUM + r")\s*ul needed", c, re.I)
        s = "Pump refill" + (f" @{m.group(1).lower()}" if m else "")
        if n:
            s += f" ({n.group(1)} µL left, {n.group(2)} needed)"
        return s
    if code.code == "PRM":
        st = "started" if re.search("start", c, re.I) else ("finished" if re.search("finish", c, re.I) else "")
        what = re.sub(r"^#\s*|\s*(Started|Finished)\s*$", "", c, flags=re.I)
        return f"{what} {st}".strip()
    if code.code == "RUN":
        m = re.search(r"\(([^)]*)\)", c)
        return "Run table started" + (f" ({m.group(1)})" if m else "")
    if code.code == "FIN":
        return "Run table finished"
    txt = re.sub(r"^(#AS\s*)?#\s*", "", c).strip()
    return " · ".join(p for p in (txt, sample, conc) if p) or "(no comment)"


def valve_state(ev) -> dict:
    out = {}
    for part in (ev.flow_channels or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = v.strip()
    return out
