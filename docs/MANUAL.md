# SPR2 Analyzer 2.0 — User Manual

This manual explains how to use every page of SPR2 Analyzer. For what the numbers mean and how they are calculated, see the [Explainer](EXPLAINER.md).

**Shortcuts:** on macOS, use ⌘ wherever this manual says Ctrl, and ⌥ Option for Alt.

## Contents
1. [Installing](#1-installing)
2. [Opening a measurement](#2-opening-a-measurement)
3. [The main window](#3-the-main-window)
3a. [Browser](#3a-browser)
3b. [Exporting](#3b-exporting)
4. [SPR Curves](#4-spr-curves)
5. [Sensorgram](#5-sensorgram)
6. [Events](#6-events)
7. [Advanced Export](#7-advanced-export)
8. [Kinetics](#8-kinetics)
9. [Layer Solver](#9-layer-solver)
10. [Temperature & Flow](#10-temperature--flow)
11. [Settings](#11-settings)
12. [Typical workflows](#12-typical-workflows)
13. [Files the app writes](#13-files-the-app-writes)
14. [Troubleshooting](#14-troubleshooting)

---

## 1. Installing

**macOS:**
1. Open the `.dmg` from the Releases page.
2. Drag **SPR2 Analyzer** to Applications.
3. The first time, right-click the app ▸ **Open**.

**Windows (standalone, no Python needed):**
1. Unzip `SPR2Analyzer-2.0.0-win64.zip`.
2. Double-click `Install.bat`. It copies `SPR2 Analyzer.exe` and its files to `%LOCALAPPDATA%\Programs\SPR2Analyzer`, adds Start menu and desktop shortcuts, links `.spr2` files to the app and adds an entry under Settings ▸ Apps. No admin rights are needed.
3. Start the app from the Start menu or the desktop shortcut, or double-click a `.spr2` file.

You can also run `SPR2 Analyzer\SPR2 Analyzer.exe` from the unzipped folder without installing. If Windows SmartScreen warns about an unknown publisher (the exe is not code-signed), click **More info ▸ Run anyway**.

**Windows (from source):** double-click `windows\Install.bat` in a source checkout without a built exe. It sets up a private Python environment instead.

The [README](../README.md) covers installing from source and uninstalling.

## 2. Opening a measurement

Any of these ways works:

* The **Browser** page (the start page): double-click a measurement, or select it and click **Open**. See [Browser](#3a-browser).
* **File ▸ Open…** (Ctrl+O), the **Open** toolbar button, or **Browse files…** on the Browser page.
* Drag a `.spr2` file onto the window.
* Double-click a `.spr2` file in Explorer or Finder, after installing.
* On macOS, drop a `.spr2` file on the Dock icon.
* **File ▸ Open recent** lists the files you used last.

A progress bar appears while a new file is read, which takes about 15 s for a large file. After that the file opens almost at once from the cache. **File ▸ Reload (ignore cache)** reads the file again from disk. **File ▸ Clear file cache** frees disk space.

> **Dropbox / OneDrive users:** an online-only file is a 0-byte placeholder and opens with 0 scans. Make the file available offline first.

### Saving an analysis
**File ▸ Save analysis** (Ctrl+S) writes `<measurement>.spra` next to the `.spr2` file. The next time that `.spr2` is opened, the analysis comes back by itself, and the fits are re-run. It holds:
* Sensorgram: parameter, reference, offsets, t = 0, smoothing, scaling, PureKinetics gains, cursor and zoom.
* Advanced Export cursors and cut injections, and the Kinetics curves, injection table, channels and options.
* Settings, the layer model, and notes added in the app.

A `*` in the title bar means there are unsaved changes. The app asks before closing the file or quitting.
* **Save analysis as…** (Ctrl+Shift+S) saves under another name.
* **Load analysis…** applies a saved analysis to the open file, for example the same injection scheme on a repeat experiment.

## 3. The main window

* **Menus:** File · Edit · View · Tools · Help.
  * **File:** Open, Open recent, Reload, Save analysis, Export ▸ (Export all…, Sensorgram, SPR curves, Events, Experiment summary), Exit (Ctrl+Q).
  * **Edit:** Copy (selected table cells), Add note at time…, Event codes…
  * **View:** Zoom to extents (Ctrl+0), the Experiment panel, Theme ▸, Toggle dark (Ctrl+Shift+D).
  * **Tools:** Select calibration…, Rebuild search index, Populate cache for the Browser folder, Clear file cache, Export image of this page (Ctrl+Shift+E).
  * **Help:** Handbook (F1, this manual), About SPR2 Analyzer (version), File format and conversions.
* **Toolbar:** Open, Save analysis, Export… (Export all), Image… (the current page as PNG, SVG or PDF), Zoom to extents.
* **Header bar:** shows the file name and quick facts (scans, channels, duration, events, injections).
* **Pages (tabs):** Browser, SPR Curves, Sensorgram, Events, Advanced Export, Kinetics, Layer Solver, Temperature & Flow, Settings. The analysis pages are enabled once a file is open.
* **Experiment panel (left):** appears when a file is open; a tree of the file's metadata: measurement, channels, calibration, hardware info, temperature control and parameter sets.
* **Status bar (bottom):** a summary of the loaded file.
* **Sections:** each page's controls are grouped in sections that fold away. Click a section title to collapse or expand it. The app remembers which sections are open.
* **Themes:** **View ▸ Theme** switches between light themes (Daylight, Ocean, Sage, Rose) and dark themes (Midnight, Graphite). **Ctrl+T** moves to the next theme. **Ctrl+Alt+1…6** picks a theme directly.
* **View** menu: shows or hides the side panels.

### Working with graphs
* **Mouse wheel / drag:** zoom or pan the time axis.
* **Shift + wheel / drag:** zoom or pan the Y axis. This *pins* Y (thumbtack button in the graph's corner toolbar). Click the thumbtack to return to automatic Y.
* **Corner toolbar:** Back (undo the last zoom), zoom in / out, fit Y to the visible data (vertical arrows), fit time (horizontal arrows), fit all (diagonal arrows).
* **Double-click:** moves the time cursor to that point.
* **Right-click:** opens the plot menu. **Copy / save data & image** copies the plotted data (tab-separated), saves it as CSV or XLSX, saves the image as PNG, SVG or PDF, or copies the image. The menu also has the axis options and pyqtgraph's own export. **Export… ▸ CSV table (clean)** writes the graph's curves as labelled column pairs (curve name and axis label), without error-bar and helper columns. On the Kinetics isotherm graph it writes three tidy tables instead: Affinity (KD from Req first, then per channel), the per-injection isotherm points, and the fitted curves on one concentration column in nM.
* **Image…** saves the graph as PNG, SVG, PDF or JPEG. **Copy data** copies the plotted values to the clipboard, ready to paste into Excel.

## 3a. Browser

The start page, like the Data Viewer's Browser in SPR Navi.

* **Data folder:** `C:\SPR-Navi\Measured Data` when it exists, otherwise the last folder you used. **Folder…** picks another one; **Include subfolders** searches below it. **Refresh** picks up new and changed files; **Cancel** stops indexing.
* **Search parameters:** File name, User, Liquid / buffer, Measurement type, Test plan, Instrument serial, Date (YYYY-MM-DD), Sample, Comment / event text and Any field. Each field matches when it contains all the words you typed (not case-sensitive). **Match all** lists files that match every filled field, **Match any** files that match at least one. Empty fields are ignored. **Clear** empties the fields.
* **Results:** file, start time, user, liquid, type and duration. Hover a row to see all its parameters. Click a column title to sort.
* **Preview:** the init scan of each channel, the sensorgram of fixed-angle files, and the events table (time, comment, sample, concentration).
* **Open:** double-click a row, or select it and click **Open**. **Browse files…** opens any `.spr2` with the file dialog.
* Double-click the logo at the top to see the version.

Indexing reads only each file's header and events, about 0.05 s per file even for 270 MB files. The index is kept in `%LOCALAPPDATA%\SPR2Analyzer\search_index.json` (macOS: `~/Library/Application Support/SPR2Analyzer`) and only new or changed files are read again. **Settings ▸ Rebuild search index** reads every file again.

## 3b. Exporting

* **Export all:** **File ▸ Export ▸ Export all…** (Ctrl+E, toolbar **Export…**) writes one Excel workbook with these sheets:
  * *Info:* file and experiment metadata.
  * *Events:* every event with time, code, comment, sample, concentration and flow.
  * *Sensorgram:* every parameter of every channel against time, with the current reference, offsets, t = 0, smoothing, spike removal and scaling.
  * *SPR curves:* the scans selected on the SPR Curves page (angle, reflectance per channel).
  * *Kinetics:* the fit results, the curves and the fitted model.
  * *Layer fit:* the layer model and the measured and model curves.
  * *Temperature & Flow:* temperatures, pump speed and other scan metadata.
  Tick the option in the dialog to also write each sheet as a CSV file in a folder.
* **Any table or graph:** right-click ▸ **Copy** (tab-separated text that pastes into Excel), **Save CSV…**, **Save XLSX…**; graphs also **Save image…** (PNG, SVG, PDF) and **Copy image**. Ctrl+C copies the selected cells of a table. **Copy selection** copies only the selected rows.
* **Headers:** every exported file starts with a metadata header (file, path, export time, software version, channel, processing), and the column titles carry units, for example `Time (s)` or `PeakMinAngle Ch1 FC1 670nm (deg)`. In CSV files the header lines start with `#`.

## 4. SPR Curves

This page shows the full SPR curves (reflectance against angle) of the scans you select.

* **Scans list:** shows each scan's time and the minimum angle on each channel. Click a scan to show it. **Ctrl-click** or **Shift-click** selects several.
* **X:** *Angle (deg)* or *Stepper position*.
* **Y:** calibrated reflectance, raw values, the calibration spectrum, or the derivative.
* **Show MP-SPR markers:** marks the minimum, TIR, steepest fall and centroid on each curve.
* **Compare & history:**
  * **Compare with scan:** overlays a second scan, which you choose with the slider.
  * **History:** shows the N scans before the selected one.
  * **Show first scan / Show init scan:** overlays the first scan, or the initial wide-range scan. **Full init range** shows the whole range of the initial scan.
* **Calibration ▸ Select calibration:** tick it and click **Choose…** to use the calibration of another measurement (any `.spr2`, by default from `C:\SPR-Navi\Config\Calib`) or a text table (position, counts per channel). Reflectance and every parameter are recomputed. Untick to return to the file's own calibration. A saved analysis remembers the choice.
* **Export:**
  * **Export .dto…** writes Winspall-compatible files, one per scan and channel.
  * **Export CSV…** writes CSV or XLSX.
  * **Image…** and **Copy data** work as on every graph.

## 5. Sensorgram

This page plots MP-SPR parameters over time. It is the main analysis page.

**Graphs**
* **Graph 1:** pick the parameter to plot, for example PeakMinAngle, TirAngle, PureKinetics or PeakMinIntensity−TirIntensity. All parameters are listed in the [Explainer](EXPLAINER.md#4-the-mp-spr-parameters).
* **Double graph:** adds a second graph underneath with its own parameter, for example TirAngle to watch the bulk.
* **Event lane:** shows numbered event badges above the graph. Click a badge to highlight its event; double-click it for details.
* **Faint event lines:** draws vertical lines at events in a lighter style.

**Time axis**
* **Units:** s, min or h.
* **t=0 at cursor:** sets the time origin at the cursor. **Reset t** restores it.

**Reference channel**
* Choose a **Reference** channel and a **Reference gain**. Each channel then shows `channel − gain × reference`.
* **PureKinetics gain (G):**
  1. Turn on the **Statistics region** and drag it over a pure bulk step, such as a buffer or DMSO change with no binding.
  2. Click **Estimate from region**.
  3. **All = Ch1** copies channel 1's G to every channel.
* **Fixed angle:** set the angle used by FixedAngleIntensity. **Use steepest fall** sets it to the steepest-fall angle of the first scans and plots FixedAngleIntensity, like classic fixed-angle SPR.

**Offsets**
* **Auto-offset at cursor:** sets every channel to 0 at the time cursor.
* You can type offsets for each channel in the table. **Clear offsets** resets them.
* The offsets carry over to Advanced Export and Kinetics. In Advanced Export, the *Baseline level* corrections re-zero each cut on its own baseline.

**Processing**
* **Smoothing:** a moving average over a number of scans.
* **Remove spikes (bubbles/glitches):** removes disturbed scans and fills the gaps by interpolation.

**Scaling**
* **Normalised:** degrees or reflectance.
* **millidegrees**
* **Surface coverage (ng/cm²)**
* **Custom:** your own angle and intensity factors and unit label.

**Statistics region**
Turn it on and drag the blue band. The table shows mean, Δ, slope per minute, RMS noise and the number of points for each channel.

**Export**
* **Export data…** writes CSV, tab-separated text or Excel.
* **Advanced export ▶** sends the current view to the Advanced Export page.

## 6. Events

This page is a table of every event in the file: time, clock time, code, sample, concentration, flow and the raw comment.

* Click a row to highlight its event on the sensorgram. Double-click a row, or click its badge, to open its details. From there you can zoom to the event, set t = 0 at it, or compare the nearest scan on the SPR Curves page.
* **Add note…** adds your own event (code `NOTE`). It asks for a time (the cursor time is filled in) and a comment.
* **Copy table / Export events…** copies the table or saves it to a file.
* **Edit codes…** opens the event-code editor:
  * Each code has a short name, a colour and a pattern (a regular expression).
  * The pattern is matched against the event comment. Rules are tried from top to bottom, and the first match wins. The last rule catches everything else.
  * **Add code / Remove / Restore defaults** manage the list.

The **Events dock** next to the graphs shows the same list in a compact form.

## 7. Advanced Export

This page cuts injections out of the sensorgram, corrects their baselines and exports them for Scrubber2, TraceDrawer or the Kinetics page.

1. **Source:** pick the channel. **Refresh from sensorgram** picks up any changes you made on the Sensorgram page.
2. **Cursors:** four cursors mark each injection: **Base s.** (baseline start), **Inj s.** (injection start), **Inj e.** (injection end) and **Tail** (end of dissociation). Drag them on the graph, or type their times.
   * **Lock cursors to injection time** moves all four together when you drag **Inj s. (Base e.)**: set them once, then move the group to the next injection of the same length.
   * Double-click an injection event row to move **Base e.** (Inj s.) to that injection; with the lock on, the whole group moves.
   * **Auto zoom / reset zoom** zooms to the cursors and back.
3. **Injection:** enter a **Name** and a **Concentration** with unit.
4. **Baseline correction:** *No correction*, *Baseline slope*, *Baseline level*, or *Slope and level*. The correction uses the window from Base s. to Inj s.
5. Click **>> Add injection**. The injection is added to **Collected injections**.

**Faster: automatic cutting.**
1. Under **Auto-cut timing**, set **Baseline before**, **Injection length** and **Dissociation after**.
2. Under **Injection events**, tick **Only injection events** to filter the list.
3. Click **Add ALL injection events**. Every injection is cut with that timing.

**Export:**
* **Export Scrubber2…**
* **Export TraceDrawer…** (text import format)
* **Export CSV/XLSX…**
* **Send to Kinetics ▶**

**Collected injections:** click **Edit** to change names, concentrations and times in the table (the curve is cut again), **Delete** removes the selected rows and **Clear all** empties the list.

**Save step table… / Import step table…** saves and reloads the list of injections as JSON, so you can repeat the same analysis on another file.

## 8. Kinetics

Choose the **Method** first.

### Multi-cycle (separate injections)
1. Send curves from Advanced Export. They appear under **Curves**, with their concentrations.
2. Untick any curves you don't want to fit.
3. **Fit options:**
   * **Initial ka / kd:** starting guesses.
   * **Fit window:** fits only this much time after the injection start (0 = all).
   * **Fit bulk (RI) jump per curve**
   * **Local Rmax per curve**
4. Click **Fit 1:1 kinetics**. **Results** shows ka, kd, KD, Rmax, the bulk terms, RMS residual and reduced χ². The graph overlays the fit on the data.
5. **Steady-state affinity** fits KD from the response at the end of each injection. The **Report window** sets how long before the injection end the response is averaged.

### Kinetic titration (single-cycle)
1. Tick one or more **Channels**, and set the time range (**Start / End**), or click **Use Sensorgram view range**. With several channels, each is fitted on its own and the results are averaged. This only makes sense if the channels are replicates.
2. **Baseline before 1st inj.:** the mean of this window is set to zero. Channels with an offset on the Sensorgram page keep that baseline instead.
3. **Injections (low → high):** list each injection's start, length and concentration.
   * **Fill from INJ events in range** fills the list from the events. **Injection length** sets the contact time used.
   * **Dilution series…** fills the concentrations from a top concentration and a dilution factor.
   * **Add / Remove** edit the list by hand.
   * Each injection is shaded in its own colour, with its number and concentration at the top of the graph.
   * **Sensing delay (offset)** is added to every injection's start and end (seconds; it can be negative). Use it for the time the sample takes to reach the sensor after the valve switch. Increase it until each shaded block starts where the response starts to change. The fits, isotherm and exports all use the shifted times; the table keeps the times as entered.
4. Choose the **Model**:
   * **1:1 Langmuir:** A + B ⇌ AB. The binding rate grows in proportion to the concentration.
   * **1:1 + mass transport:** binding is slowed by transport of analyte to the surface. Adds km.
   * **Cooperative (Hill):** the rate grows as Cⁿ. Use it when the response rises faster than the concentration (oligomers, avidity, cooperativity). Reports n and K½ instead of KD.
   * **Heterogeneous ligand (2 sites):** two independent 1:1 sites, each with its own ka, kd and Rmax. Site 1 is the tighter one.
   * **One-phase association, each injection:** every injection is fitted on its own with Y = Y0 + (Plateau − Y0)(1 − e^(−kobs·t)), as in GraphPad Prism. ka and kd come from a weighted straight line through kobs vs C. KD also comes from a Langmuir fit to the plateaus. Results list kobs, t½, Y0, plateau and span per injection. An injection that is almost straight has no defined plateau; it is flagged and left out of the isotherm.

     The buffer phase after the last injection, up to **End**, is fitted with a one-phase decay to the baseline, R = Y0·e^(−kd·t). The first 10 s are skipped for the bulk jump. Set **End** well after the last injection to include it.
     * If the decay stands clearly above the noise (more than 2× the RMS residual), kd and t½ are reported. They also give KD = kd/ka when the kobs line has no usable intercept.
     * Otherwise kd is reported as an upper limit, and KD = kd/ka as an upper limit too. A KD from the plateaus is then only apparent: plateaus are true equilibria only if the complex can dissociate.

   If the 1:1 fit draws near-straight segments through curved data, try the other models and compare the RMS residual.
5. **Start each injection at the measured response** (on by default) restarts the model at the measured response at every injection start and end. Each injection's fit then starts where its data start, and ka, kd and Rmax stay shared. Untick it for one continuous model curve through the whole titration.
6. Optionally tick **Fit bulk (RI) jump per injection** and **Fit linear baseline drift**. These and the restart option do not apply to the one-phase model.
7. Click **Fit kinetic titration**.
   * **One channel:** Results shows ka, kd, KD = kd/ka (K½ for Hill), Rmax, the model's own parameters, RMS and χ², with standard errors.
   * **Several channels:** Results shows a row per channel, then mean ± SD, with the SEM in brackets.
   * A warning appears if kd runs to its lower limit. That means the data hold too little dissociation to measure kd, and KD is only an upper limit.

**Affinity from Req (main result).** Results start with KD and Rmax from the Langmuir fit to Req, with its standard error and R². With several channels the fit is to the channel mean, and the KD of each channel's own Req fit is listed with their mean ± SD. Injections that reached under 50% of equilibrium are named, because their Req is a long extrapolation. The same numbers head the Excel report, and the Affinity table comes first on the Isotherm sheet. Req depends on the chosen model, since kobs (or the plateau) comes from that fit.

**Isotherm.** The lower graph plots the response against concentration (log axis), one point per injection. Its title gives the KD from Req, and the Req fit is the thick coloured line:
* Open squares are the response averaged over the last **Isotherm report window** seconds of each injection.
* Filled circles are **Req**, the equilibrium response extrapolated with the fitted model (kobs = ka·C + kd for 1:1).
* Both get a Langmuir fit, Req = Rmax·C/(KD + C). The dashed curve is the isotherm predicted by the kinetic fit.
* If a fit shows no saturation (KD more than 10× the top concentration), it is reported as *not determined*.

**Error bars:**
* With one channel, they are standard errors from the signal noise. For Req, the error is divided by the fraction of equilibrium reached. These bars do not include the uncertainty in kobs.
* With several channels, they are the SD between channels, and the Langmuir fits are weighted by the SEM.

If the injections stay far from equilibrium, the kinetic KD is the better estimate.

**Copy results** copies the results text. **Image…** saves the graph. **Export data + fit…** saves either:
* an Excel file with three sheets:
  * **Summary:** the report, injections and kinetic fit, with mean, SD and SEM rows.
  * **Isotherm:** the per-injection table and the KD from each method.
  * **Sensorgram:** time, response, fit and residual per channel.
* or two CSV files, one with the report tables and one with the sensorgram.

**Export individual curves…** cuts the titration into one curve per injection and ticked channel. Each curve runs from its injection start to the next injection; the last one includes the dissociation. Time is in seconds from the injection start.
* **Format:** Excel (a Curves sheet and a Curve list sheet), CSV, TraceDrawer text or Scrubber2 text.
* **Start each curve at zero** subtracts each curve's response at its injection start, so the curves overlay.
* **Include the fitted curves** adds the model fit next to each curve (Excel and CSV only). The fit is shifted by the same amount as the data, so both start together.

## 9. Layer Solver

This page fits a multilayer optical model to one SPR curve.

1. **Data:** choose the **Channel** and **Scan**, or click **Use scan selected in SPR Curves**. The wavelength and prism index are shown.
2. **Layer stack:** the top row is the prism and the bottom row is the bulk medium.
   * Each row has a thickness (nm), n and k. Tick the values the fit may change.
   * **Insert layer / Remove layer** edit the stack.
   * The material list fills n and k for Au, Cr, Ti, water, PBS, air, protein, SiO₂ or polymer at the current wavelength.
   * **Load preset** starts from a standard stack: gold sensor in water, PBS or air, or gold + adlayer in PBS.
   * **Save model… / Load model…** save and reload the stack as JSON.
3. **Fit options:** **Fit angle offset**, **Fit intensity scale**, **Fit background**.
4. **Run:**
   * **Simulate** draws the model without fitting.
   * **Fit** fits the ticked values. **Results** shows the fitted values and the residual.
5. **Fit over time:** fits every Nth scan and plots the free values (for example the layer thickness) against time.

**Tip:** fit the bare chip first, with Cr and Au thickness free, in buffer. Then fix those values, add your layer, and fit only its thickness (and n if needed).

## 10. Temperature & Flow

This page plots the actual and set temperatures of the laser, flow cell and prism, and the pump speed, over the whole measurement. Under **Other scan metadata**, you can plot any other value recorded with each scan. **Image…** saves the graph.

## 11. Settings

**MP-SPR parameter calculation.** These control how the parameters are found:
* Peak parabola half-width (default 0.30°)
* Smoothing window (9 points)
* TIR derivative window (11 points)
* TIR and steepest-fall locate half-widths
* TIR intensity read offset (0.22°)
* Centroid level (R = 0.40)
* Peak width level (0.25)
* Weighted centroid power (2)
* **Search SPR minimum only above the TIR edge**
* **Normalise with instrument calibration spectrum**

**Angle conversion.** These set how stepper position becomes angle:
* Prism apex angle
* n of air at calibration
* Global angle offset

Click **Apply & recompute** to recalculate all parameters with the new settings. **Restore defaults** returns to values that match the BioNavis Data Viewer.

**Cache and search index.** The panel shows how many files are cached and how much disk space the cache uses.
* **Clear cache** deletes the parameter cache (files open slower once, then they are cached again).
* **Populate cache** reads every file of the Browser folder in the background, so they open at once later. A progress bar shows how far it is; **Cancel** stops it.
* **Rebuild search index** reads the header of every file of the Browser folder again.

**Fixed-angle measurements.** Files recorded at a fixed angle have no SPR curves. They open on the Sensorgram page with *FixedAngleIntensity*; the parameter (Operations) lists are hidden, while reference channel, Ch offsets, smoothing, events and all exports work.

## 12. Typical workflows

**Quick look at a binding experiment**
1. Open the file.
2. Go to **Sensorgram** and pick Graph 1 = PeakMinAngle.
3. Choose **Units = min**, **Scaling = millidegrees**, and tick **Remove spikes**.
4. Double-click just before the first injection, then click **Auto-offset at cursor**.
5. Click **Image…** for a figure, or **Export data…** for the numbers.

**Kinetics from a multi-cycle run**
1. On **Sensorgram**, set a reference channel if you have one.
2. On **Advanced Export**, set the auto-cut timing, then click **Add ALL injection events**.
3. Enter the concentrations and choose *Slope and level* correction.
4. Click **Send to Kinetics ▶**.
5. Click **Fit 1:1 kinetics**, then **Steady-state affinity** to check KD.

**Layer thickness**
1. On **SPR Curves**, select a scan before deposition and one after.
2. On **Layer Solver**, fit the bare chip on the first scan.
3. Add a layer, choose the second scan, and fit its thickness.
4. Use **Fit over time** to follow the growth.

## 13. Files the app writes

| What | Format |
|---|---|
| Sensorgram, curves, events | CSV, tab-separated text, Excel `.xlsx` |
| SPR curves for Winspall | `.dto` (one file per scan and channel) |
| Injections | Scrubber2 text, TraceDrawer text |
| Step tables, layer models | `.json` |
| Saved analyses | `.spra` (JSON, next to the `.spr2`) |
| Kinetic titration | Excel `.xlsx` (Summary, Isotherm, Sensorgram) or two CSV files |
| Titration, one curve per injection | Excel `.xlsx`, CSV, TraceDrawer text, Scrubber2 text |
| Graphs | PNG, SVG, PDF, JPEG |
| Export all | Excel `.xlsx` with 7 sheets, optional CSV folder |
| Any table or graph (right-click) | Clipboard (tab-separated), CSV, XLSX, image |

**Cache and settings**
* **Windows:** cache in `%LOCALAPPDATA%\SPR2Analyzer\cache`; search index in `%LOCALAPPDATA%\SPR2Analyzer\search_index.json`; the installed app in `%LOCALAPPDATA%\Programs\SPR2Analyzer`; settings in the registry under `HKCU\Software\SPR2Analyzer`.
* **macOS:** cache in `~/Library/Caches/SPR2Analyzer`; settings in `~/Library/Preferences/com.spr2analyzer.SPR2Analyzer.plist`.

## 14. Troubleshooting

| Problem | Fix |
|---|---|
| File opens with **0 scans** | It is probably a cloud placeholder (Dropbox, OneDrive or iCloud). Make it available offline, then use **File ▸ Reload (ignore cache)**. |
| macOS says the app **can't be opened** | Right-click it ▸ **Open**. If that doesn't help, run `xattr -dr com.apple.quarantine "/Applications/SPR2 Analyzer.app"` in Terminal. |
| Windows: **No compatible Python found** | Install Python 3.12 from python.org, or accept the winget offer. Then run `Install.bat` again. |
| Package installation failed | Check the internet connection and run the installer again. It starts over cleanly. |
| Numbers differ slightly from the Data Viewer | On **Settings**, click **Restore defaults**, then **Apply & recompute**. |
| A saved analysis doesn't come back | The `.spra` must sit next to the `.spr2` and have the same name. Otherwise use **File ▸ Load analysis…**. |
| Graph Y stuck after zooming | Y is pinned (thumbtack). Click the thumbtack, the fit-Y button, or View ▸ Zoom to extents (Ctrl+0). |
| A file is missing in the Browser | Click **Refresh**, check **Include subfolders**, or use **Settings ▸ Rebuild search index**. Online-only cloud files are skipped until they are downloaded. |
| Windows SmartScreen blocks the exe | The exe is not code-signed. Click **More info ▸ Run anyway**, or install from the zip with `Install.bat`. |
| Check that an installed copy works | Run `"SPR2 Analyzer.exe" --selftest <file.spr2> <folder>` and read `<folder>\selftest.log`. |
| Something looks wrong after an update | **File ▸ Clear file cache**, then open the file again. |
