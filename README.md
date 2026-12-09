# SPR2 Analyzer

A desktop app for Windows and macOS that opens **BioNavis MP-SPR Navi `.spr2`** measurement files and analyses them. It reproduces the analysis of BioNavis' SPR Navi Data Viewer and adds binding kinetics, a Fresnel layer solver and exports for Scrubber2, TraceDrawer and Winspall.

* **New to the app?** Read the [Explainer](docs/EXPLAINER.md). It covers what MP-SPR data is, what the app calculates and how.
* **Using the app?** The [User Manual](docs/MANUAL.md) walks through every page, setting and export.

**New in 1.3.2**
* **Kinetic titration:** the KD from the Langmuir fit to Req is now the main result, shown first in Results, on the isotherm graph and in the export, with per-channel fits.
* **Clean CSV from any graph:** right-click ▸ Export ▸ CSV table (clean). The isotherm graph exports Affinity, the points and the fitted curves as tidy tables.
* **Sensing delay** on the Kinetics page shifts all injections by the time the sample takes to reach the sensor.
* **One-phase titration model** also fits the dissociation after the last injection, giving kd, or an upper limit for kd and KD when nothing dissociates.

**New in 1.3.1**
* **Kinetic titration:** each injection's fit now starts at the measured response, and there is a new **one-phase association** model that fits every injection on its own (as in GraphPad Prism) and gives ka and kd from the kobs plot.

**New in 1.3.0**
* **Kinetic titration models:** 1:1, 1:1 + mass transport, cooperative (Hill) and heterogeneous ligand. The isotherm and exports follow the chosen model.
* **Export individual curves:** the titration cut into one curve per injection, for Excel, CSV, TraceDrawer or Scrubber2.

**New in 1.2.0**
* **Save analysis** (Ctrl+S) writes a `.spra` file next to the measurement, and the analysis comes back automatically when the file is opened again.
* **Kinetic titration:** several channels can be fitted together and averaged. Each injection is colour-coded, and there is a concentration vs Req isotherm with Langmuir fits.
* **Titration export:** a clean Excel or CSV export with Summary, Isotherm and Sensorgram tables.
* **Sensorgram offsets** now carry over to Advanced Export and Kinetics.

## Download and install

Get the latest files from the **[Releases](../../releases/latest)** page.

### macOS (Apple Silicon)
1. Download `SPR2Analyzer-<version>-mac-arm64.dmg` and open it.
2. Drag **SPR2 Analyzer** into **Applications**.
3. The first time, right-click the app and choose **Open**, then **Open** again. The app is not notarised by Apple, so a normal double-click is blocked once.

After that, `.spr2` files open in the app from Finder.

On an Intel Mac, or to build the app yourself, see [Building from source](#building-from-source).

### Windows 10/11
1. Download `SPR2Analyzer-<version>-windows.zip` and unzip it anywhere.
2. Open the `windows` folder and double-click **`Install.bat`**. No admin rights are needed.

The installer copies the app to `%LOCALAPPDATA%\Programs\SPR2Analyzer`. It then sets up its Python packages (about 150 MB download) and adds Start menu and desktop shortcuts. It also makes `.spr2` files open in the app. It needs Python 3.9–3.13; if none is found, it offers to install Python 3.12 with `winget`.

## Repository layout

| Path | Contents |
|---|---|
| `spr2analyzer/` | The application (Python package): file reader, analysis, kinetics, Fresnel solver, and the Qt user interface in `ui/`. |
| `windows/` | `Install.bat`, `Uninstall.bat`, and `SPR2Analyzer.bat` (run without installing). |
| `mac/` | `Install.command` (build and install the app), `Uninstall.command`, `SPR2Analyzer.command` (run from source). `packaging/` holds the app-bundle build scripts. |
| `docs/` | [Explainer](docs/EXPLAINER.md) and [User Manual](docs/MANUAL.md). |
| `requirements.txt` | Python packages: numpy, scipy, PySide6, pyqtgraph, openpyxl. |

## Building from source

You need Python 3.9–3.13 on every platform.

| | Run without installing | Install |
|---|---|---|
| **macOS** | Double-click `mac/SPR2Analyzer.command` | Double-click `mac/Install.command`. This builds `SPR2 Analyzer.app` and copies it to `~/Applications`. |
| **Windows** | Double-click `windows\SPR2Analyzer.bat` | Double-click `windows\Install.bat` |
| **Any (terminal)** | `pip install -r requirements.txt`, then `python -m spr2analyzer [file.spr2]` | |

To make a shareable macOS disk image, run:

```bash
bash mac/packaging/build_app.sh --dmg
```

The image is written to `dist/`. The app is built for the chip of the Mac that builds it.

## Uninstall

* **Windows:** run `windows\Uninstall.bat`.
* **macOS:** run `mac/Uninstall.command`, or drag the app to the Bin and delete `~/Library/Application Support/SPR2Analyzer` and `~/Library/Caches/SPR2Analyzer`.

Your `.spr2` data and exports are never touched.

## Not included
* Controlling the instrument. The pump, valves and autosampler need the real hardware and SPR Navi Control.
* Fixed-angle-only files have not been tested.
* TraceDrawer's proprietary `.bne` format. A text export that TraceDrawer can import is provided instead.

SPR2 Analyzer is an independent tool and is not affiliated with or endorsed by BioNavis.
