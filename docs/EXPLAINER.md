# SPR2 Analyzer 2.0 — Explainer

This page explains what SPR2 Analyzer does and how it gets its numbers. For step-by-step instructions, see the [User Manual](MANUAL.md).

## 1. What problem it solves

A BioNavis MP-SPR Navi instrument records its measurements in `.spr2` files. These files are normally opened with BioNavis' own SPR Navi Data Viewer, which runs only on Windows. Kinetic fitting and layer modelling also need further software.

SPR2 Analyzer does all of this in one app, on Windows and macOS:

1. **Finds** measurements: the Browser page indexes a data folder and searches the files' parameters, comments and events.
2. **Reads** the raw `.spr2` file: scans, channels, calibration, events, temperatures and flow.
3. **Calculates** the same MP-SPR curve parameters as the Data Viewer, for every scan and channel.
4. **Plots** them over time as a sensorgram, with injection events marked.
5. **Fits** binding kinetics (1:1 Langmuir, multi-cycle or single-cycle) and steady-state affinity.
6. **Models** the layer stack with Fresnel optics to get thickness and refractive index.
7. **Exports** everything: one Excel workbook with all results (Export all), every table and graph by right-click (clipboard, CSV, XLSX, PNG/SVG/PDF), and Scrubber2, TraceDrawer and Winspall formats.

## 2. A little SPR background

In **surface plasmon resonance (SPR)**, light hits the back of a thin gold film on a glass prism. The reflected intensity is measured over a range of angles, which gives the **SPR curve**:

```
reflectance
 1.0 ─┐        ┌─────────────────
      │  TIR   │╲
      │  edge ─┘ ╲          ╱───
      │           ╲        ╱
      │            ╲      ╱
      │             ╲____╱  ← SPR minimum (PeakMinAngle)
 0.0 ─┴──────────────────────────── angle
```

* At the **TIR (total internal reflection) angle** the reflectance rises sharply. The TIR angle depends mostly on the **bulk liquid** above the sensor.
* At the **SPR minimum**, light couples into surface plasmons. Its angle shifts when molecules bind to the gold surface, because they change the refractive index right at the surface.

A *multi-parametric* SPR (MP-SPR) instrument scans the full angle range many times. It does this on several channels and often at two wavelengths, such as 670 nm and 785 nm. Each scan is one SPR curve. Tracking a curve parameter (usually the minimum angle) from scan to scan gives the **sensorgram**, a plot of binding over time.

## 3. Reading the `.spr2` file

The `.spr2` format is not documented publicly. SPR2 Analyzer decodes it directly. The conversions below were checked against the Data Viewer's own cache files:

| Quantity | Conversion |
|---|---|
| **Reflectance** | `R = value × 10000 / calibration_counts(position)`. The raw detector counts are divided by the instrument's calibration spectrum. This can be switched off on the Settings page. |
| **Angle** | `θ = 60° + asin( sin(k·(pos − TIR_c) + ext₀) / n_prism(λ) )`. Here `pos` is the stepper-motor position and `k = 2.22772·10⁻³ °/step`. `TIR_c` comes from the instrument parameter set (P1500[26..29]) and the wavelengths from P1500[19..22]. `n_prism` is 1.52012 at 670 nm and 1.51609 at 785 nm. The 60° is the prism apex angle. |
| **Temperature** | `T = gain · (actual − offset) / 10⁶` °C |

On the test file (5,394 scans), the results agree with the BioNavis viewer to within these limits:

* peak angle: 0.005°
* TIR angle: 0.015°
* intensities, widths and centroids: 0.0006

The first time a file is opened, it is decoded and cached, which takes about 15 s for 270 MB. After that it opens in about 0.1 s. The cache is stored in `%LOCALAPPDATA%\SPR2Analyzer\cache` on Windows and in `~/Library/Caches/SPR2Analyzer` on macOS.

## 4. The MP-SPR parameters

These parameters are calculated for every scan of every channel. The definitions follow the SPR Navi software manual (section 3.2.1).

| Parameter | Meaning | How it is calculated |
|---|---|---|
| **PeakMinAngle** / **PeakMinIntensity** | Position and depth of the SPR minimum | A parabola is fitted to ±0.30° around the lowest point. Its vertex gives the angle and the reflectance. By default the minimum is only searched above the TIR edge. |
| **TirAngle** | Critical angle, which measures the bulk refractive index | The angle where the curve rises most steeply. It comes from a Savitzky–Golay derivative (11 points), refined to below one sample. |
| **TirIntensity** | Reflectance just above the TIR edge | Read 0.22° above the TIR angle. |
| **PeakAngle−TirAngle** | Minimum position relative to the bulk | PeakMinAngle − TirAngle |
| **PureKinetics** | Surface binding with the bulk effect removed | PeakMinAngle − G·TirAngle. G is the bulk gain for each channel; see below. |
| **PeakAmplitude** | Depth of the dip | TirIntensity − PeakMinIntensity |
| **PW_0.25_Intensity** | Width of the dip | Width at R = 0.25 |
| **PW_0.25_Height** | Width relative to the dip depth | Width at R = min + 0.25 × amplitude |
| **SteepestFallAngle** / **Intensity** | The steepest point on the falling side of the dip | Most negative derivative before the minimum |
| **Centroid** | Centre of mass of the dip | First moment of the part below R = 0.40, weighted by (0.40 − R) |
| **WeightedCentroid** | Like Centroid, with more weight near the bottom of the dip | Weights (0.40 − R)² |
| **FixedAngleIntensity** | Reflectance at an angle you choose | Linear interpolation at that angle |

You can change every level, window and half-width on the **Settings** page.

**Bulk gain G (PureKinetics).** A change in the buffer's refractive index moves both the TIR angle and the SPR minimum. Binding moves mainly the minimum. G is the ratio of the two shifts for a pure bulk change. The app estimates G as the slope of PeakMinAngle against TirAngle inside a region you choose, such as a DMSO or buffer step with no binding. Subtracting G·TirAngle then removes the bulk response.

## 5. Turning parameters into a sensorgram

The Sensorgram page plots any parameter against time and lets you clean it up:

* **Reference channel.** Subtracts a reference channel, multiplied by a gain, from each channel.
* **Offsets.** Shifts channels so they start together. Auto-offset sets each channel to 0 at the cursor.
* **Spike removal.** Finds scans disturbed by air bubbles or drops in light. It flags points that differ from a running median by more than 8 robust standard deviations. Short single-trace glitches are removed too. The gaps are filled by interpolation.
* **Smoothing.** A moving average over a number of scans.
* **Scaling.** Converts the response to other units:
  * millidegrees: 1° = 1000 mdeg
  * surface coverage: 1° ≈ 1000 ng/cm² for angles, 1 R ≈ 1500 ng/cm² for intensities
  * custom factors
* **Statistics region.** Reports mean, change (Δ), slope per minute and RMS noise over a time range.

## 6. Events

The `.spr2` file contains an event log from the instrument and autosampler, with entries such as injections, flow changes and washes. The app matches each event comment against a list of rules (regular expressions) and gives it a short code:

`INJ` injection start · `IEND` injection end · `FLOW` flow rate · `RFL` pump refill · `PRM` priming · `RUN`/`FIN` run table start/end · `WSH` wash · `BUB` bubble · `NOTE` your notes · `EVT` other.

These codes appear as coloured badges above the graph. They are also used to cut injections automatically for export and kinetics. You can edit the rules; the first matching rule wins.

## 7. Kinetics

**1:1 Langmuir model.** An analyte at concentration C binds to the surface with association rate `ka` (1/M·s) and dissociation rate `kd` (1/s):

* During the injection (0 ≤ t ≤ t_end): `R(t) = Req + (R0 − Req)·e^(−kobs·t) + bulk`
  * `kobs = ka·C + kd`
  * `Req = ka·C·Rmax / kobs`
* After the injection: `R(t) = R_end · e^(−kd·(t − t_end))`
* Affinity: `KD = kd / ka`

There are two ways to fit it:

* **Multi-cycle.** Several injections, each at a different concentration, are fitted *globally*. They share `ka` and `kd`. `Rmax` is shared too, unless "Local Rmax" is on. Each curve can have its own bulk jump.
* **Kinetic titration (single-cycle).** Increasing concentrations are injected one after another without regeneration. The model chains the association and dissociation phases. It can also fit a bulk jump for each injection and a linear baseline drift.

**Steady-state affinity** fits `Req = Rmax·C / (KD + C)` to the response at the end of each injection. Each response is averaged over a report window.

## 8. Layer Solver (Fresnel modelling)

The layer solver calculates the p-polarised reflectance of a stack of layers. A typical stack is prism │ Cr │ Au │ your layer │ water. The calculation uses the standard transfer-matrix method. Each layer has a thickness *d*, a refractive index *n* and an extinction coefficient *k*. A least-squares fit adjusts the parameters you mark as free until the model matches a measured scan. Optionally it also fits an angle offset, an intensity scale and a background.

**Fit over time** repeats the fit for every Nth scan, so you can follow a layer's thickness as it grows. Built-in materials are Au, Cr, Ti, water, PBS, air, protein, SiO₂ and polymer, at 532–785 nm. A layer's thickness and index change can be converted to surface mass with de Feijter's formula: Γ = d·Δn / (dn/dc), with dn/dc = 0.185 mL/g.

## 9. Finding files fast: the header-only read

A `.spr2` file stores its header, calibration and init scan at the start, then thousands of scans, then the event list (`<meta_data>`) at the very end. The Browser does not need the scans, so `read_summary()` reads the first part up to the first scan, jumps to the end of the file to read the events, and estimates the number of scans from the file size and the size of one scan. This takes about 0.05 s even for a 270 MB file. The results go into a small JSON index that remembers each file's size and modification time, so a refresh only reads files that are new or changed.

**Select calibration** reuses the same reader: `read_calibration()` takes the calibration block of another `.spr2` file (or a text table) and the reflectance R = value × 10000 / calibration(pos) is recomputed with it.

**Fixed-angle files** have no angular scans. The reader accepts the two layouts the SPR Navi manual describes: scans with only one point per channel, and a separate fixed-angle data block. Either way the values become the *FixedAngleIntensity* series over time; curve parameters such as PeakMinAngle cannot be computed and their lists are hidden.

## 10. How the code is organised

| Module | Role |
|---|---|
| `spr2io.py` | Reads `.spr2` files (full, header-only summary, calibration, fixed angle), decodes the format and manages the cache |
| `search_index.py` | The Browser's search index: incremental indexing, Match all / Match any search |
| `paths.py` | Resource and per-user folders, also inside the standalone exe |
| `angle.py` | Converts stepper position to angle and gives the prism index |
| `analysis.py` | MP-SPR parameters, baseline correction, smoothing, noise and spike removal |
| `session.py` | One loaded measurement, with derived results cached |
| `events.py` | Event classification rules |
| `kinetics.py` | Langmuir, titration and steady-state fitting |
| `fresnel.py` | Multilayer optics and fitting, material table |
| `exporters.py` | `.dto`, CSV, XLSX, Scrubber2 and TraceDrawer writers, metadata headers |
| `ui/` | The Qt (PySide6) interface, one file per page; `export_all.py` (Export all workbook), `export_helpers.py` (right-click Copy / Save CSV / XLSX / image on every table and graph), `theme.py` (design system), `selftest.py` (smoke test of a build) |
| `tests/` | pytest tests on synthetic `.spr2` files |
| `windows/` | PyInstaller spec, `build.bat`, installer and uninstaller |

The app is written in Python and uses numpy, scipy, PySide6 (Qt 6), pyqtgraph and openpyxl. On Windows it ships as a standalone PyInstaller build (`SPR2 Analyzer.exe`), so no Python installation is needed.
