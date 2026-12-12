# SPR2 Analyzer 2.0: UI design spec

`ui/theme.py` is the single source of truth for colours, fonts and spacing. Use the tokens and helpers it provides instead of hex values or inline `setStyleSheet` calls. The default theme is **Daylight**, a calm light theme that uses TraceKit's neutrals and accent blue so the two apps look like one family. **Midnight** is the matching dark theme. Ocean, Sage, Rose and Graphite stay available, and the theme names are unchanged, so saved QSettings values still work.

## 1. Tokens (`T("<key>")`)

| Token | Daylight | Midnight | Use |
|---|---|---|---|
| `bg` | `#f3f5f8` | `#12151b` | Window background, between cards |
| `card` | `#ffffff` | `#1a1e26` | Pages, side panels, tables |
| `alt` | `#f7f9fb` | `#1f242d` | Alternate rows, read-only fields, chips |
| `header` | `#f6f8fa` | `#20252e` | Table headers, section headers |
| `border` | `#dde3ea` | `#2d3440` | Card and table borders, dividers |
| `input_border` | `#b8c0cb` | `#3d4555` | Inputs and secondary buttons |
| `control` | `#848d99` | `#7d8796` | Checkbox and radio boxes, hover borders (at least 3:1) |
| `text` | `#1f2933` | `#e6e9ef` | Body text (14.8:1 on white) |
| `muted` | `#57606a` | `#a0a9b8` | Hints, labels, header text (6.4:1) |
| `accent` | `#2563eb` | `#2f62d6` | Primary buttons, selected tab, focus, slider |
| `accent_hover` | `#1d4ed8` | `#2754bd` | Hover and pressed state of the accent |
| `accent_text` | `#1d4ed8` | `#8fb0ff` | Accent-coloured *text* (links, app title) |
| `on_accent` | `#ffffff` | `#ffffff` | Text on the accent (5.1:1 or better) |
| `soft` / `hover` | `#e8f0fe` / `#eaeef4` | `#22305a` / `#272d38` | Selection background / hover background |
| `ok` `warn` `err` (+`_bg`) | green / amber / red | | Status messages (`set_tone`) |
| `plot_bg` `plot_fg` `axis` `lane` | | | Plot surface, tick text, axis lines, event lane |
| `ch` | see §4 | | Channel colours |
| `ref` `fit` `resid` `cursor` `region` | | | Non-channel series (§4) |

Every text token reaches at least 4.5:1 on `card` and `bg`, in every theme. The check is run with `theme.contrast_ratio()`.

## 2. Typography

* UI font: Segoe UI (Windows) or Helvetica Neue (macOS), 10 pt body. `FONT_PT` gives caption 9, title 13 and display 18. Monospace is `MONO_FONT` (Consolas); use it for numbers that must line up (raw event text, fit reports).
* Weights: 400 for body, 600 for labels, buttons, tabs and table headers, 700 for section headers and titles. Do not use more than 3 sizes on one page.
* Plot ticks are 9.5 pt in `plot_fg`. Axis titles are 11 pt semibold in `text`. Always give units: "Time (min)", "PeakMinAngle (deg)", "Response (mdeg)".
* Text roles (set with `setObjectName`): `Hint` and `Caption` (muted), `SectionTitle`, `PageTitle`, `Value` (monospace), `Banner`, `EmptyTitle` and `EmptyText`.

## 3. Spacing and shape

* 4 px grid: `SPACE = xxs 2, xs 4, sm 8, md 12, lg 16, xl 24, xxl 32`.
* Page margins: 8 px inside the tab pane. Gap between the plot and the side panel: 8 px (splitter handle 6 px).
* Side panel (`section_panel`): 8 px outer margin, 8 px between sections, 8 px padding inside each section, 6–8 px between form rows.
* Radii: 4 (checkbox), 6 (inputs, buttons), 8 (sections, tables, menus), 12 (cards, header, tab pane).
* Control height is about 28 px for inputs and buttons. Clickable areas must be at least 24 px.

## 4. Plot colours

Channels 1–4 (`LIGHT_CH`; `DARK_CH` in dark themes) stay distinct under simulated deutan, protan and tritan colour vision (minimum ΔE 15.7). Each one reaches at least 5.1:1 on the plot background, so the same colours work for the channel labels.

| Ch1 | Ch2 | Ch3 | Ch4 |
|---|---|---|---|
| `#0b63c5` blue | `#c2410c` vermilion | `#047857` bluish green | `#a8327f` magenta |

* Use `theme.channel_color(i)` or `common.ch_color(i)`. Use `theme.series_pen(i)` for channels: solid 1.6 px; channels 5 and up are dashed automatically.
* `series_pen("ref")`: reference channel, grey dashed. `series_pen("fit")`: model or fit line, near-black solid 1.4 px (near-white in dark themes). `series_pen("resid")`: residuals, thin grey. `series_pen("cursor")`: cursor lines.
* Markers: use filled symbols with a `plot_bg`-coloured outline (`symbolPen=T("plot_bg")`), never a black outline (`"k"`).
* Grid: `showGrid(alpha=T("grid_alpha"))`. Legend: translucent `card` background (set by the theme).

## 5. Components

* **Primary button**: `theme.primary(btn)` (TraceKit's `#Primary` objectName also works). Allow **one per panel or dialog**. It is the action the panel exists for (Export, Fit, Open, Apply).
* **Destructive action**: `theme.danger(btn)` for Delete, Clear all and Remove. The text is red, and the background turns red on hover.
* **Secondary button**: the default button style. For a text-only link button, use `btn.setProperty("flat", True)`.
* **Status text**: `theme.set_tone(label, "ok" | "warn" | "err" | "info")` turns a label into a coloured pill. Use it for fit results and warnings. Do not use QMessageBox for these.
* **Toolbar**: `theme.toolbar_style(self.addToolBar("Main"))` gives the same look as TraceKit: fixed, text beside the icon, 18 px icons.
* **Empty state**: `theme.empty_state(title, text, [(label, callback), …])`. The first action is primary.
* **App icon**: `theme.app_icon()`. The files are in `spr2analyzer/assets/icon.{svg,png,ico}`. The .ico holds 16–256 px sizes, for Windows shortcuts and the installer.
* **Checkboxes, radio buttons, spin boxes and combo boxes** are fully styled by the theme, with visible boxes and chevrons from `assets/ui/*.svg`. Do not override them per widget.

## 6. Page anatomy

```
┌ Header card ──────────────────────────────────────────────────────────┐
│ App title · file name · fact chips ……………………  [Open…] (primary)        │
└───────────────────────────────────────────────────────────────────────┘
 (Curves) Sensorgram  Events  Adv. Export  Kinetics  Layer  T&Flow  Settings   ← pill tabs
┌ Page card (tab pane) ─────────────────────────────────────────────────┐
│ ┌ Plot area (stretch 1) ─────────────────┐ ┌ Side panel 340–420 px ──┐ │
│ │ channel toggles · axis pickers (one row) │ │ ▸ Section (collapsible) │ │
│ │ event lane                               │ │ ▸ Section               │ │
│ │ plot                                     │ │ ▾ Export                │ │
│ │ readout / status line (Hint)             │ │   [Primary export] [..] │ │
│ └──────────────────────────────────────────┘ └─────────────────────────┘ │
└───────────────────────────────────────────────────────────────────────┘
 Status bar: message (muted) …………………………………… progress (permanent, right)
```

* The side panel is always on the **right** and always built with `section_panel(...)`. The **Export** section is always the last section, and its first button is primary.
* Section order: Source/Data, then Display, then Processing, then Analysis/Fit, then Results, then Export.
* Status bar: transient messages use `statusBar().showMessage(msg, 4000)`, as in TraceKit. Persistent file facts go in the left label. Progress goes in the right permanent widget.

## 7. Family conventions (match TraceKit)

* Menus: **File · Edit · View · Tools · Help**. File has Open… (Ctrl+O), Open recent, Save analysis (Ctrl+S), Save analysis as… (Ctrl+Shift+S), Export ▸ …, Exit (Ctrl+Q). View has Zoom to extents (Ctrl+0), Theme ▸ …, and Toggle dark (Ctrl+Shift+D; use `theme.dark_variant()`). Help has Handbook (README) (F1) and About SPR2 Analyzer.
* Shortcuts shared with TraceKit: Ctrl+E export current data, Ctrl+Shift+E export image, Ctrl+P report, F2 rename, Delete delete, Alt+Return properties.
* Menu items that open a dialog end with "…". Use Title-case verb phrases: "Export TraceDrawer…", not "TraceDrawer export".
* Export dialogs: a `QFileDialog.getSaveFileName` titled "Export <what>". The default name is `<measurement>_<what>.<ext>`, and the dialog opens in the last export directory (`QSettings "lastexportdir"`). The filter lists the most specific format first. After saving, show `statusBar().showMessage(f"Exported {n} curve(s) to {path}", 5000)`. Show a dialog only on error.

## 8. Developer to-do (outside theme.py)

**main_window.py**
1. `main()`: call `app.setWindowIcon(theme.app_icon())`. On Windows, also call `ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SPR2Analyzer.2")` so the taskbar uses the icon. The installer and shortcuts should point at `spr2analyzer/assets/icon.ico`.
2. Replace the `self.welcome` QLabel with `theme.empty_state("Open a measurement to begin", "Drag a BioNavis MP-SPR Navi .spr2 file here, or open one from disk.", [("Open .spr2…", self.open_dialog), ("Open recent…", <show self.recent_menu>, False)])`. Hide the empty **Experiment** dock (`d1`) until a file is loaded, because an empty white panel takes up 300 px.
3. Header: remove the "Theme" label and `cmb_theme` combo (the theme belongs in View ▸ Theme), so the header holds only identity and file facts. The "⏱" glyph in the duration chip is missing from Segoe UI. Use the text "Duration 4:40:28" instead.
4. Add the menus, shortcuts and Toggle dark action from §7. Add a TraceKit-style main toolbar with `theme.toolbar_style()`: Open, Save analysis, Export…, Image…, Zoom to extents.
5. Status bar: keep the file facts in `status_lbl`. Use `statusBar().showMessage(..., 4000)` for transient confirmations ("Saved analysis", "Exported …").
6. `set_theme()` should also restyle hard-coded plot colours (see the items below for common.py, layer_tab.py, misc_tabs.py and export_tab.py) once they use tokens.

**common.py**
7. Remove `CH_COLORS` (the old red/green palette, which is not colour-blind safe), or alias it to `theme.LIGHT_CH`. The line `pg.setConfigOptions(background="w", foreground="k")` is overridden later, so remove it.
8. `ChannelChecks` (lines ~111/123): replace the per-widget `setStyleSheet` with a channel colour swatch. Set `btn.setIcon()` to a 10×10 rounded square in `ch_color(i)`, and keep the text in `T("text")` at weight 600. Coloured text on checkboxes is harder to read. If coloured text stays, it already passes AA with the new palette.
9. `EventMarkers`: injection line `#e08a00` → `T("warn")`, other events `#999999` → `T("ref")`, highlight `#ff0000` → `T("accent")`, width 2.

**sensorgram_tab.py**
10. The side panel (`side`, a QTabWidget "SideTabs") clips its content on the right by about 10 px, because the content's minimum width is larger than the viewport. Set `side.setMinimumWidth(380)` and `sp.setSizes([1000, 380])`, or give the scroll content `setMinimumWidth(0)` with `QSizePolicy.Ignored` horizontally.
11. Export section: there are four equal buttons. Make **Export data…** primary. **Advanced export ▶** should become a flat or secondary button with the label "Open in Advanced Export ▶".
12. The hint text "wheel/drag: time · Shift+wheel/drag: Y (pins …)" in the channel row is crowded and contains a glyph the font is missing. Move it to the plot tooltip or the status bar, and keep the channel row for toggles only.
13. Line ~495, PureKinetics gain labels: `setStyleSheet(color …)` → swatch icon (see item 8).

**curves_tab.py**
14. Export section: make `btn_dto` ("Export .dto…") primary. Wrap the other three (CSV, Image, Copy) in one row of secondary buttons.
15. Line 390: the marker `symbolPen="k"` → `T("plot_bg")` (it is invisible on dark themes).
16. The scan table's Min-X columns are cut off at 340 px. Set `left` to a minimum of 360, or resize the columns to their contents with the time column stretched.

**export_tab.py**
17. The page has two primaries (`btn_add`, `btn_kin`) and the Export buttons are secondary. Make `btn_add` (">> Add injection") primary in "Cursors / injections". In the Export section, make `btn_td` primary and `btn_kin` secondary (flat, "Send to Kinetics ▶").
18. `btn_del` and `btn_clear` → `theme.danger()`.
19. `CURSOR_COLORS` and the `#e76f51` zero line: map them to tokens. Base = `T("ref")`, Inj s./Inj e. = `T("accent")` (solid / dashed), Tail = `T("muted")`, zero line = `series_pen("cursor")`. Avoid orange/red cursors next to the vermilion Ch2.
20. Bottom plot empty state: when no injections have been collected, show the centred Hint "Add injections with ›› Add injection to see aligned curves" instead of empty 0–1 axes.

**kinetics_tab.py**
21. `INJ_COLORS` (12 rainbow colours) can't be told apart by colour-blind users and some fail contrast. Use a sequential ramp so concentration order is visible, for example `pg.colormap.get("viridis")` sampled over 0.0–0.85, or cividis. Label injections in the legend by concentration.
22. Fits: draw the model with `series_pen("fit")` over the data, and residuals with `series_pen("resid")`.
23. Make `kt_btn_exp` ("Export data + fit…") primary in its section. `btn_fit` and `kt_btn_fit` stay primary, because they are in different sections.
24. Empty plots show 0–1 axes with no data. Add a Hint overlay: "Fit runs on curves sent from Advanced Export".
25. Results: show the fit status with `set_tone(label, "ok"/"warn")`. For example, warn when KD is outside the concentration range.

**layer_tab.py**
26. Line 299: model `pg.mkPen("k", width=2)` → `series_pen("fit")`. Line 302: residual `#d62728` → `series_pen("resid")`.
27. `btn_del` ("Remove layer") → `danger()`.

**misc_tabs.py**
28. Temperature colours `{"laser": "#9467bd", "flow": "#1f5fd1", "prism": "#d62728"}` and pump `#2ca02c` → `T("ch")[3]`, `[0]`, `[1]`, `[2]`, so the plots follow the theme and stay colour-blind safe.

**events_tab.py / event_lane.py**
29. Event-code colours are user data, so keep them. White label text on light code colours (for example `#888888`) fails contrast. Pick the text colour by luminance: use `#1f2933` when `contrast_ratio(color, "#ffffff") < 4.5`.
30. `CodeEditor` buttons "▲"/"▼" → `QToolButton` with arrow types. "Remove" → `danger()`.

**timeplot.py**
31. Line 216: separator `color: #ccc` → `T("border")`. Several overlay buttons use glyphs that Segoe UI lacks (they render as boxes). Use `QStyle` standard icons or SVGs in `assets/ui/`.

**browser_tab.py** (new)
32. Line 346: `#c0392b` → `T("err")`.

**Everywhere**
33. Remove the remaining inline `setStyleSheet(...)` calls with colours. Use objectNames or properties from §2 and §5.
34. Give every page plot an axis title with units, and put an empty-state Hint in plots that have no data.
