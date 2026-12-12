"""Compact event display: numbered, colour-coded badges in a thin lane above a plot.
Clicking a badge opens a popup with the full event details and actions."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from ..events import DEFAULT_CODES, EventCode, classify, summary, valve_state, codes_to_json, codes_from_json
from .common import fmt_time

AXIS_W = 84   # fixed left-axis width so the lane lines up with the plot below it



def text_on(color) -> str:
    """Readable label colour on a coloured badge: white, or dark ink when white fails WCAG AA."""
    from .theme import contrast_ratio
    name = color.name() if isinstance(color, QtGui.QColor) else str(color)
    try:
        return "#ffffff" if contrast_ratio(name, "#ffffff") >= 4.5 else "#1f2933"
    except Exception:  # noqa: BLE001
        return "#ffffff"

class EventHub(QtCore.QObject):
    """Shared event state: numbering, codes, filter and selection."""
    changed = QtCore.Signal()            # events or codes or filter changed
    selected = QtCore.Signal(int)        # index into items (-1 = none)
    request = QtCore.Signal(str, int)    # action, index

    def __init__(self, settings: QtCore.QSettings = None):
        super().__init__()
        self.qs = settings
        js = settings.value("event_codes", "") if settings is not None else ""
        self.codes = codes_from_json(js) if js else [EventCode(**vars(c)) for c in DEFAULT_CODES]
        self.hidden = set()
        self.events = []
        self.items = []
        self.sel = -1

    def set_events(self, events):
        self.events = events
        self.rebuild()

    def rebuild(self):
        self.events.sort(key=lambda e: e.time_s)
        self.items = []
        for i, e in enumerate(self.events):
            c = classify(e, self.codes)
            self.items.append({"num": i + 1, "ev": e, "code": c, "summary": summary(e, c)})
        self.sel = -1
        self.changed.emit()

    def set_codes(self, codes):
        self.codes = codes
        if self.qs is not None:
            self.qs.setValue("event_codes", codes_to_json(codes))
        self.rebuild()

    def visible(self, i):
        return self.items[i]["code"].code not in self.hidden

    def set_hidden(self, code, hide):
        (self.hidden.add if hide else self.hidden.discard)(code)
        self.changed.emit()

    def select(self, i):
        self.sel = i
        self.selected.emit(i)

    def counts(self):
        out = {}
        for it in self.items:
            out[it["code"].code] = out.get(it["code"].code, 0) + 1
        return out


# ------------------------------------------------------------------- badge
class Badge(pg.TextItem):
    def __init__(self, lane, idx, item):
        self.lane, self.idx = lane, idx
        col = QtGui.QColor(item["code"].color)
        super().__init__(anchor=(0.5, 0.5), fill=pg.mkBrush(col), border=pg.mkPen(col.darker(140)))
        self.item = item
        self.group = []          # indices of events folded into this badge when crowded
        self._render()
        e = item["ev"]
        self.setToolTip(f"#{item['num']} {item['code'].name} — {fmt_time(e.time_s)}\n{item['summary']}\n(click for details)")
        self.setAcceptHoverEvents(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self._col = col

    def _render(self):
        it = self.item
        extra = f"&nbsp;<span style='background:#222;color:#ffffff;'>&nbsp;+{len(self.group)}&nbsp;</span>" if self.group else ""
        self.setHtml(f"<span style='color:{text_on(it['code'].color)};font-size:8pt'><b>{it['num']}</b>&nbsp;{it['code'].code}{extra}</span>")

    def set_group(self, group):
        if group != self.group:
            self.group = group
            self._render()

    def set_selected(self, on):
        self.border = pg.mkPen("#000", width=2.5) if on else pg.mkPen(self._col.darker(140))
        self.setZValue(10 if on else 0)
        self.update()

    def mouseClickEvent(self, ev):
        if ev.button() == QtCore.Qt.LeftButton:
            ev.accept()
            if self.group:
                self.lane.group_clicked([self.idx] + self.group, ev.screenPos().toPoint())
            else:
                self.lane.badge_clicked(self.idx, ev.screenPos().toPoint())

    def hoverEvent(self, ev):
        if not ev.isExit():
            ev.acceptClicks(QtCore.Qt.LeftButton)


# -------------------------------------------------------------------- lane
class EventLane(pg.PlotWidget):
    """Thin strip of numbered event badges, x-linked to a main plot."""

    ROWS = 3

    def __init__(self, hub: EventHub, main_plots, time_fn=None, parent=None):
        super().__init__(parent=parent)
        self.hub = hub
        self.main_plots = list(main_plots)
        self.time_fn = time_fn or (lambda t: t / 60.0)
        self.badges = []
        self.hl_lines = []
        self.all_lines = []
        self.show_lines = False
        pi = self.getPlotItem()
        pi.hideButtons()
        pi.setMenuEnabled(False)
        pi.hideAxis("bottom")
        ax = pi.getAxis("left")
        ax.setWidth(AXIS_W)
        ax.setTicks([[]])
        ax.setLabel("Events", **{"font-size": "10pt", "font-weight": "bold"})
        ax.setPen(pg.mkPen(None))
        self.setFixedHeight(26 + 20 * (self.ROWS - 1))
        vb = pi.vb
        vb.setMouseEnabled(x=True, y=False)
        vb.setYRange(-0.5, self.ROWS - 0.5, padding=0)
        vb.invertY(True)
        vb.setMenuEnabled(False)
        from .theme import T
        self.is_event_lane = True
        self.setBackground(T("lane"))
        if self.main_plots:
            self.setXLink(self.main_plots[0])
            for p in self.main_plots:
                p.getPlotItem().getAxis("left").setWidth(AXIS_W)
        vb.sigXRangeChanged.connect(self._layout)
        vb.sigResized.connect(self._layout)
        hub.changed.connect(self.rebuild)
        hub.selected.connect(self._on_selected)
        self.popup = None

    def set_time_fn(self, fn):
        self.time_fn = fn
        self.rebuild()

    def rebuild(self):
        vb = self.getPlotItem().vb
        for b in self.badges:
            vb.removeItem(b)
        self.badges = []
        for i, it in enumerate(self.hub.items):
            if not self.hub.visible(i):
                continue
            b = Badge(self, i, it)
            b.setPos(self.time_fn(it["ev"].time_s), 0)
            vb.addItem(b, ignoreBounds=True)
            self.badges.append(b)
        self._draw_all_lines()
        self._on_selected(self.hub.sel)
        self._layout()

    def _layout(self, *a):
        if not self.badges:
            return
        vb = self.getPlotItem().vb
        ux = vb.viewPixelSize()[0]
        if not np.isfinite(ux) or ux <= 0:
            return
        # Greedy row packing in pixel space.  Badges that do not fit in any row are folded
        # into the nearest placed badge, which then shows "+N" and lists them when clicked.
        ends = [-np.inf] * self.ROWS
        last = [None] * self.ROWS
        groups = {}
        order = sorted(self.badges, key=lambda b: b.pos().x())
        base_w = {b: b.textItem.boundingRect().width() - (28 if b.group else 0) for b in order}
        for b in order:
            w = base_w[b] + 6
            x = b.pos().x() / ux
            start = x - w / 2
            row = next((r for r in range(self.ROWS) if ends[r] + 2 <= start), None)
            if row is None:
                host = min((last[r] for r in range(self.ROWS) if last[r] is not None),
                           key=lambda h: abs(h.pos().x() / ux - x))
                groups.setdefault(host, []).append(b.idx)
                b.setVisible(False)
                continue
            b.setVisible(True)
            ends[row] = x + w / 2
            last[row] = b
            b.setPos(b.pos().x(), row)
        for b in order:
            if b.isVisible():
                b.set_group(groups.get(b, []))
                if b.group:
                    r = int(round(b.pos().y()))
                    ends[r] = max(ends[r], b.pos().x() / ux + b.textItem.boundingRect().width() / 2)

    # -------------------------------------------------------- highlighting
    def _draw_all_lines(self):
        for p, ln in self.all_lines:
            p.removeItem(ln)
        self.all_lines = []
        if not self.show_lines:
            return
        for i, it in enumerate(self.hub.items):
            if not self.hub.visible(i):
                continue
            c = QtGui.QColor(it["code"].color)
            c.setAlpha(70)
            for p in self.main_plots:
                if not p.isVisible():
                    continue
                ln = pg.InfiniteLine(self.time_fn(it["ev"].time_s), angle=90, pen=pg.mkPen(c, width=1))
                ln.setZValue(-20)
                p.addItem(ln, ignoreBounds=True)
                self.all_lines.append((p, ln))

    def set_show_lines(self, on):
        self.show_lines = on
        self._draw_all_lines()

    def _on_selected(self, idx):
        for b in self.badges:
            b.set_selected(b.idx == idx)
        for p, ln in self.hl_lines:
            p.removeItem(ln)
        self.hl_lines = []
        if 0 <= idx < len(self.hub.items):
            it = self.hub.items[idx]
            x = self.time_fn(it["ev"].time_s)
            for p in self.main_plots + [self]:
                ln = pg.InfiniteLine(x, angle=90, pen=pg.mkPen(it["code"].color, width=2))
                ln.setZValue(-5)
                (p.getPlotItem().vb if p is self else p).addItem(ln, ignoreBounds=True)
                self.hl_lines.append(((p.getPlotItem().vb if p is self else p), ln))

    def badge_clicked(self, idx, global_pos):
        self.hub.select(idx)
        show_event_popup(self.hub, idx, global_pos, self)

    def group_clicked(self, idxs, global_pos):
        m = QtWidgets.QMenu(self)
        for i in sorted(idxs, key=lambda k: self.hub.items[k]["ev"].time_s):
            it = self.hub.items[i]
            pm = QtGui.QPixmap(12, 12)
            pm.fill(QtGui.QColor(it["code"].color))
            a = m.addAction(QtGui.QIcon(pm), f"#{it['num']} {it['code'].code}  {it['ev'].time_s / 60:.2f} min — {it['summary'][:60]}")
            a.setData(i)
        m.addSeparator()
        z = m.addAction("Zoom in on this group")
        a = m.exec(global_pos)
        if a is None:
            return
        if a is z:
            xs = [self.time_fn(self.hub.items[i]["ev"].time_s) for i in idxs]
            pad = max(1e-9, (max(xs) - min(xs)) * 0.3 or 0.5)
            self.getPlotItem().vb.setXRange(min(xs) - pad, max(xs) + pad, padding=0)
            return
        i = a.data()
        self.hub.select(i)
        show_event_popup(self.hub, i, global_pos, self)

    def center_on(self, idx, width=None):
        it = self.hub.items[idx]
        x = self.time_fn(it["ev"].time_s)
        vb = self.getPlotItem().vb
        a, b = vb.viewRange()[0]
        w = width if width else (b - a)
        vb.setXRange(x - w / 2, x + w / 2, padding=0)


# ------------------------------------------------------------------- popup
class EventPopup(QtWidgets.QFrame):
    ACTIONS = [("Show SPR curve", "curve"), ("Zoom here", "zoom"), ("t = 0 here", "tzero"),
               ("Cut injection…", "cut")]

    def __init__(self, hub, idx, parent=None):
        super().__init__(parent, QtCore.Qt.Popup)
        self.hub, self.idx = hub, idx
        it = hub.items[idx]
        e, c = it["ev"], it["code"]
        self.setObjectName("EventPopup")     # styled by the theme stylesheet
        lay = QtWidgets.QVBoxLayout(self)
        nav = QtWidgets.QHBoxLayout()
        prev = QtWidgets.QToolButton()
        prev.setText("◀")
        nxt = QtWidgets.QToolButton()
        nxt.setText("▶")
        prev.setEnabled(idx > 0)
        nxt.setEnabled(idx < len(hub.items) - 1)
        prev.clicked.connect(lambda: self._goto(idx - 1))
        nxt.clicked.connect(lambda: self._goto(idx + 1))
        title = QtWidgets.QLabel(
            f"<span style='background:{c.color};color:{text_on(c.color)};padding:2px 6px;border-radius:3px'>"
            f"<b>#{it['num']} {c.code}</b></span>&nbsp; <b>{c.name}</b>")
        nav.addWidget(title, 1)
        nav.addWidget(prev)
        nav.addWidget(nxt)
        lay.addLayout(nav)
        lay.addWidget(QtWidgets.QLabel(f"<span style='font-size:10pt'>{it['summary']}</span>"))
        g = QtWidgets.QFormLayout()
        g.setLabelAlignment(QtCore.Qt.AlignRight)
        g.addRow("Time:", QtWidgets.QLabel(f"{fmt_time(e.time_s)}  ({e.time_s / 60:.2f} min, {e.time_s:.1f} s)"))
        if e.timestamp:
            g.addRow("Clock:", QtWidgets.QLabel(e.timestamp.replace("T", "  ")))
        if e.sample.strip() and e.sample.strip() != "-":
            g.addRow("Sample:", QtWidgets.QLabel(e.sample))
        if e.concentration:
            g.addRow("Concentration:", QtWidgets.QLabel(f"{e.concentration:g} {e.conc_unit}"))
        if e.flow_ul_min is not None:
            g.addRow("Flow:", QtWidgets.QLabel(f"{e.flow_ul_min:g} µL/min"))
        vs = valve_state(e)
        if vs:
            g.addRow("Valves:", QtWidgets.QLabel("<br>".join(f"{k}: <b>{v}</b>" for k, v in vs.items())))
        raw = QtWidgets.QLabel(e.comment or "(empty)")
        from .theme import MONO_FONT
        raw.setFont(QtGui.QFont(MONO_FONT.split(",")[0].strip().strip('"')))
        raw.setObjectName("Hint")
        raw.setWordWrap(True)
        raw.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        g.addRow("Raw comment:", raw)
        lay.addLayout(g)
        bl = QtWidgets.QHBoxLayout()
        for lab, act in self.ACTIONS:
            if act == "cut" and c.code != "INJ":
                continue
            b = QtWidgets.QPushButton(lab)
            b.clicked.connect(lambda _=False, a=act: self._act(a))
            bl.addWidget(b)
        lay.addLayout(bl)
        self.setMinimumWidth(380)
        self.setMaximumWidth(560)

    def _act(self, a):
        self.close()
        self.hub.request.emit(a, self.idx)

    def _goto(self, j):
        pos = self.pos()
        self.close()
        self.hub.select(j)
        self.hub.request.emit("center", j)
        show_event_popup(self.hub, j, pos, self.parent(), exact=True)


def show_event_popup(hub, idx, global_pos, parent=None, exact=False):
    p = EventPopup(hub, idx, parent)
    p.adjustSize()
    pos = QtCore.QPoint(global_pos) if exact else QtCore.QPoint(global_pos.x() - 30, global_pos.y() + 14)
    scr = QtGui.QGuiApplication.screenAt(pos) or QtGui.QGuiApplication.primaryScreen()
    if scr is not None:
        r = scr.availableGeometry()
        pos.setX(max(r.left(), min(pos.x(), r.right() - p.width())))
        pos.setY(max(r.top(), min(pos.y(), r.bottom() - p.height())))
    p.move(pos)
    p.show()
    return p


# ------------------------------------------------------------ legend/list
class CodeLegend(QtWidgets.QWidget):
    """Colour chips with counts; unticking hides that event type everywhere."""
    editRequested = QtCore.Signal()

    def __init__(self, hub, columns=2, parent=None):
        super().__init__(parent)
        self.hub, self.columns = hub, columns
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(2)
        hub.changed.connect(self.rebuild)

    def rebuild(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        cnt = self.hub.counts()
        k = 0
        for c in self.hub.codes:
            n = cnt.get(c.code, 0)
            if n == 0:
                continue
            cb = QtWidgets.QCheckBox(f"{c.code}  {c.name} ({n})")
            cb.setChecked(c.code not in self.hub.hidden)
            from .common import swatch_icon
            cb.setIcon(swatch_icon(c.color))
            f = cb.font()
            f.setWeight(QtGui.QFont.DemiBold)
            cb.setFont(f)
            cb.toggled.connect(lambda on, code=c.code: self.hub.set_hidden(code, not on))
            self.grid.addWidget(cb, k // self.columns, k % self.columns)
            k += 1
        b = QtWidgets.QPushButton("Edit codes…")
        b.clicked.connect(self.editRequested)
        self.grid.addWidget(b, k // self.columns + 1, 0)


class EventList(QtWidgets.QTableWidget):
    """Numbered event list. Click selects (highlights on plots); double-click opens details."""

    def __init__(self, hub, full=False, parent=None):
        self.full = full
        cols = (["#", "Code", "Time", "min", "Description", "Sample", "Conc", "Flow", "Injection valve",
                 "Inlet", "Outlet", "Raw comment"] if full else ["#", "Code", "min", "Description"])
        super().__init__(0, len(cols), parent)
        self.hub = hub
        self.setHorizontalHeaderLabels(cols)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(20)
        self.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.horizontalHeader().setStretchLastSection(True)
        self.setAlternatingRowColors(True)
        self.filter_text = ""
        hub.changed.connect(self.rebuild)
        hub.selected.connect(self._sync_sel)
        self.itemSelectionChanged.connect(self._sel)
        self.cellDoubleClicked.connect(self._dclick)
        self._rows = []
        self._mute = False

    def set_filter(self, text):
        self.filter_text = text.lower()
        self.rebuild()

    def rebuild(self):
        self._mute = True
        self.setSortingEnabled(False)
        rows = []
        for i, it in enumerate(self.hub.items):
            if not self.hub.visible(i):
                continue
            e = it["ev"]
            if self.filter_text:
                hay = " ".join([it["code"].code, it["code"].name, it["summary"], e.comment, e.sample]).lower()
                if self.filter_text not in hay:
                    continue
            rows.append(i)
        self._rows = rows
        self.setRowCount(len(rows))
        for r, i in enumerate(rows):
            it = self.hub.items[i]
            e, c = it["ev"], it["code"]
            vs = valve_state(e)
            if self.full:
                vals = [it["num"], c.code, fmt_time(e.time_s), f"{e.time_s / 60:.2f}", it["summary"],
                        e.sample.strip().rstrip("-").strip(),
                        f"{e.concentration:g} {e.conc_unit}".strip() if e.concentration else "",
                        f"{e.flow_ul_min:g}" if e.flow_ul_min is not None else "",
                        vs.get("Injection Valve", ""), vs.get("Inlet Valve", ""), vs.get("Outlet Valve", ""),
                        e.comment]
            else:
                vals = [it["num"], c.code, f"{e.time_s / 60:.2f}", it["summary"]]
            for k, v in enumerate(vals):
                item = QtWidgets.QTableWidgetItem()
                if k == 0:
                    item.setData(QtCore.Qt.DisplayRole, int(v))
                else:
                    item.setText(str(v))
                if k == 1:
                    item.setBackground(QtGui.QColor(c.color))
                    item.setForeground(QtGui.QColor(text_on(c.color)))
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                    item.setTextAlignment(QtCore.Qt.AlignCenter)
                item.setToolTip(f"{c.name}: {e.comment}")
                self.setItem(r, k, item)
        self.resizeColumnsToContents()
        if self.full:
            self.setColumnWidth(4, min(360, self.columnWidth(4)))
        self._mute = False

    def _sel(self):
        if self._mute:
            return
        r = self.currentRow()
        if 0 <= r < len(self._rows):
            self._mute = True
            self.hub.select(self._rows[r])
            self.hub.request.emit("center", self._rows[r])
            self._mute = False

    def _sync_sel(self, idx):
        if self._mute:
            return
        self._mute = True
        if idx in self._rows:
            r = self._rows.index(idx)
            self.selectRow(r)
            self.scrollToItem(self.item(r, 0))
        else:
            self.clearSelection()
        self._mute = False

    def _dclick(self, r, c):
        if 0 <= r < len(self._rows):
            rect = self.visualItemRect(self.item(r, 0))
            show_event_popup(self.hub, self._rows[r], self.viewport().mapToGlobal(rect.bottomLeft()), self)

    def selected_index(self):
        r = self.currentRow()
        return self._rows[r] if 0 <= r < len(self._rows) else -1


class CodeEditor(QtWidgets.QDialog):
    """Edit event codes: code, name, colour and matching rule (regex on the event comment)."""

    def __init__(self, codes, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Event codes")
        self.resize(760, 420)
        self.tbl = QtWidgets.QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Code", "Name", "Colour", "Matches comment (regex, case-insensitive)"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.cellDoubleClicked.connect(self._pick_color)
        for c in codes:
            self._add_row(c)
        info = QtWidgets.QLabel("Rules are tried top to bottom; the first match wins. The last row is the fallback. "
                                "Double-click a colour to change it.")
        info.setWordWrap(True)
        add = QtWidgets.QPushButton("Add code")
        from .theme import danger
        rem = danger(QtWidgets.QPushButton("Remove"))
        up = QtWidgets.QToolButton()
        up.setArrowType(QtCore.Qt.UpArrow)
        up.setToolTip("Move the rule up (tried earlier)")
        dn = QtWidgets.QToolButton()
        dn.setArrowType(QtCore.Qt.DownArrow)
        dn.setToolTip("Move the rule down")
        rst = QtWidgets.QPushButton("Restore defaults")
        add.clicked.connect(lambda: self._add_row(EventCode("NEW", "New type", "#888888", "MY TEXT"), self.tbl.rowCount() - 1))
        rem.clicked.connect(lambda: self.tbl.removeRow(self.tbl.currentRow()) if self.tbl.rowCount() > 1 else None)
        up.clicked.connect(lambda: self._move(-1))
        dn.clicked.connect(lambda: self._move(1))
        rst.clicked.connect(self._reset)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        h = QtWidgets.QHBoxLayout()
        for b in (add, rem, up, dn, rst):
            h.addWidget(b)
        h.addStretch(1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(info)
        lay.addWidget(self.tbl)
        lay.addLayout(h)
        lay.addWidget(bb)

    def _add_row(self, c, at=None):
        r = self.tbl.rowCount() if at is None else max(0, at)
        self.tbl.insertRow(r)
        self.tbl.setItem(r, 0, QtWidgets.QTableWidgetItem(c.code))
        self.tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(c.name))
        it = QtWidgets.QTableWidgetItem(c.color)
        it.setBackground(QtGui.QColor(c.color))
        it.setForeground(QtGui.QColor(text_on(c.color)))
        it.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        self.tbl.setItem(r, 2, it)
        self.tbl.setItem(r, 3, QtWidgets.QTableWidgetItem(c.pattern))

    def _pick_color(self, r, c):
        if c != 2:
            return
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.tbl.item(r, 2).text()), self)
        if col.isValid():
            it = self.tbl.item(r, 2)
            it.setText(col.name())
            it.setBackground(col)

    def _move(self, d):
        r = self.tbl.currentRow()
        t = r + d
        if r < 0 or not (0 <= t < self.tbl.rowCount()):
            return
        rows = self.codes()
        rows[r], rows[t] = rows[t], rows[r]
        self.tbl.setRowCount(0)
        for c in rows:
            self._add_row(c)
        self.tbl.selectRow(t)

    def _reset(self):
        self.tbl.setRowCount(0)
        for c in DEFAULT_CODES:
            self._add_row(c)

    def codes(self):
        out = []
        for r in range(self.tbl.rowCount()):
            g = lambda c: self.tbl.item(r, c).text() if self.tbl.item(r, c) else ""
            out.append(EventCode(g(0).strip() or f"C{r}", g(1), g(2) or "#888888", g(3) or ".*"))
        return out
