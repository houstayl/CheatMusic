# CheatMusic

> Visit **[cheatmusic.org](https://cheatmusic.org)** to download the free Windows executable, browse color-coded sheet music, support development on **Patreon**, or request a **Custom Conversion**.

**CheatMusic** is a fast, interactive optical music recognition (OMR) and sheet music annotation desktop application. It converts PDF or scanned JPG sheet music into color-coded CheatMusic scores — assigning each pitch (`A`–`G`) a distinct color and shading sharps, flats, and naturals so sight-reading is dramatically easier.

---

## Key Features

- **Fast Automated Detection Pipeline**
  - Multi-threaded coarse-to-fine template matching for clefs, notes, and accidentals.
  - Automatic staff-line and barline generation on clef match (with Alto/Tenor C-clef support).
  - Smart 1-click manual note placement:
    - **Quarter notes**: Eroded intersection image flood-fill bounding box with live hover preview and automatic chord-cluster splitting.
    - **Half & whole notes**: Black-and-white image flood fill(s) (1 cavity on a space, 2 partner cavities bisected by a staff line on a line) with automatic open-outline Paint repair prompts.
  - **Scanned & Distorted Score Tools**: Auto line-or-space detection, white-spot & quarter-note hole filling (`V`), all-pages contact-sheet Paint editor for faded half/whole notes, and a **Viterbi Curved-Staff Tracker** for warped pages.
- **Built-In Error Proofreading**
  - **Chord Letter Errors (`Ctrl+9`)**: Consensus-based neighbor check that isolates off-by-1 pitch mistakes.
  - **Accidental Errors (`Ctrl+0`)**: Flags tight-chord accidental ambiguity and overlapping same-color accidentals.
  - **Tie Errors (`Ctrl+8`)**: Detects likely cross-barline, system-break, and page-turn tied accidentals.
  - **Hide Identified Features**: Paints all detected boxes to the background color so missed symbols stand out immediately.
  - Smart page auto-skipping jumps straight to pages containing errors.
- **Modern Editing & Visualization**
  - Reorganized 9-menu interface, clickable Tool Palette, colored active-tool viewport border, and hover tooltips.
  - **3.5× Native Magnifying Glass (`Z`)** and instant **Eroded Intersection Peek** (hold `` ` ``) + live `Alt+Scroll` erode tuning.
  - Customizable `A`–`G` color palette (`View → Colors`), Dark/Light UI themes, Eye Comfort dark-score modes, and 50-step Undo/Redo (`Ctrl+Z` / `Ctrl+Shift+Z`).
- **Portable `.cmusic` Format & Flexible Exports**
  - Saves projects as lossless `.cmusic` ZIP archives (compatible with the CheatMusic mobile reader) while still opening legacy `.pkl` files.
  - Export to colored **PDF** (with optional legend cover page), full-page **JPG**, **Split JPG** (by grand staff or region), instant high-resolution **Screenshots** (`Ctrl+P` / `Shift+P`), and GUI **Batch Operations**.

---

## Installation & Running

### Option 1: Windows Executable (No Python Required)
Download the ready-to-run `.exe` directly from **[cheatmusic.org](https://cheatmusic.org)**.

### Option 2: Run from Source (Windows / Linux / macOS)

1. **Install Python 3.10+** (with `tkinter` included; on Ubuntu/Debian: `sudo apt install python3-tk`).
2. **Install Python dependencies:**
   ```bash
   pip install opencv-python numpy pillow pdf2image
   ```
3. **Install Poppler** (required by `pdf2image` to open PDFs):
   - **Windows**: Download Poppler from GitHub and add its `bin/` folder to your system `PATH`.
   - **Ubuntu / Debian**: `sudo apt install poppler-utils`
   - **macOS (Homebrew)**: `brew install poppler`
4. **Launch CheatMusic:**
   ```bash
   python Window.py
   ```

---

## Recommended Workflow

For multi-page steps, return to the start page and set **Mode** to **This Page and Onward (`F9`)**:

1. **Identify Clefs**: Template match Treble (`T`) and Bass (`R`) clefs (`Shift+Drag` any missed/mid-measure clefs). Staff lines and barlines auto-generate on match.
2. **Verify Staff Lines & Barlines**: If staff lines are skewed, shift the clef *away* from the skew direction and press `F1`. Delete false barlines with right-click/drag; single-click (`Y`) or `Shift+Drag` missing barlines.
3. **Template Match Half & Whole Notes**: Match `H` / `W` across the score (do not manually add missed ones yet).
4. **Non-CG / Scanned Scores Only**: Run `Notes → Scanned / Non-CG Images → Draw on unautosnapped half/whole notes` to close broken outlines on one contact sheet, then re-run auto-extend.
5. **Template Match Quarter Notes & Manual Note Pass**: Template match `Q`, then step through pages to single-click any missed half/whole or quarter notes.
6. **Extend Borders & Check Chord Errors**: Run `Notes → Adjust Note Borders (1 px) → Extend notes in all directions` **twice**, return to start page, and review `Ctrl+9`.
7. **Identify Accidentals**: Template match `2` (`♯`), `3` (`♮`), `4` (`♭`) (and `1` / `5` as needed), single-click missed accidentals, and remove key-signature/false positives (right-click or `Accidentals & Key → Review & Delete Accidentals on Sheet`).
8. **Check Accidental Errors**: Return to start page and review `Ctrl+0`.
9. **Shade Notes & Set Key**: Run `Calculate → Calculate note accidentals (shade notes)`, then select the key in the toolbar and run `Accidentals & Key → Set key for current page` (or `K` + drag for mid-page key changes).
10. **Check Tie Errors**: Return to start page and review `Ctrl+8`.
11. **Final Verification & Save**: Press `Esc` and `M`, optionally toggle `View → Hide identified features (find missing)`, verify visually, and save via `File → Save Annotations (.cmusic)`.

---

## Essential Controls

Open **Info → Keyboard Shortcuts...** inside the app for the complete searchable shortcut guide.

| Input | Action |
| --- | --- |
| `T` / `R` / `S` / `Y` | Active Tool: Treble Clef / Bass Clef / Staff Line / Barline |
| `H` / `W` / `Q` | Active Tool: Half / Whole / Quarter Note |
| `1`–`5` / `K` | Active Tool: Accidentals (`×`, `♯`, `♮`, `♭`, `♭♭`) / Key Signature |
| `F9` / `F11` / `F12` | Mode: This Page & Onward / All Pages / This Page Only |
| `F1` / `F2` / `F3` / `F4` | Generate Staves / Auto-Extend / Calc Note Letters / Calc Accidental Letters |
| `Left-Click` / `Left-Drag` | Select or smart 1-click add / Template match (or Key region) |
| `Shift+Click` / `Shift+Drag` | Raw 1-blob flood fill / Exact manual box (no auto-extend) |
| `Right-Click` / `Right-Drag` | Delete 1 feature / Box-delete features of active tool |
| `A`–`G`, `1`–`6`, `Arrows`, `Del` | Edit selected feature (letter, accidental, resize, delete) |
| `Ctrl+9` / `Ctrl+0` / `Ctrl+8` | Error Review: Chord Errors / Accidental Errors / Tie Errors |
| `Z` / Hold `` ` `` / `Alt+Scroll` | Toggle 3.5× Magnifier / Peek Eroded view / Adjust Erode % ±10% |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / Redo (up to 50 steps) |
| `Ctrl+P` / `Shift+P` | High-res screenshot of current view / first grand staff |
| `Alt+B` / `Alt+E` | Mark splice start/end pages and print CSV ranges (`filename,range`) |

---

## The `.cmusic` Format

A `.cmusic` file is a standard ZIP archive containing:
- `annotations.json` (`DEFLATED`): Page dimensions, clefs, staff lines, barlines, notes, accidentals, regions, and metadata.
- `images/page_<i>.png` (`STORED`): Lossless full-color page images.
- `bw/page_<i>.png` (`STORED`): Binary black-and-white page images.

Legacy `.pkl` files can still be opened via `File → Open Annotations (.cmusic / .pkl)` or bulk-converted via `File → Batch Operations → Convert .pkl folder to .cmusic`.

---

## Project Structure

| File | Purpose |
| --- | --- |
| `Window.py` | Main Tkinter GUI, toolbars, menus, canvas interaction, and event bindings |
| `ImageProcces.py` | Core OMR orchestration, clef/staff/barline detection, region building, and caches |
| `note_processing.py` | Quarter/half/whole note auto-extending, flood-fill click detection, and line/space analysis |
| `staff_viterbi.py` | Viterbi dynamic-programming curved staff-line tracker for distorted scans |
| `error_detection.py` | Chord letter (`Ctrl+9`), accidental (`Ctrl+0`), and cross-barline tie (`Ctrl+8`) error detectors |
| `rendering_mixin.py` | Annotated score rendering, accidental shading, Eye Comfort modes, and feature masking |
| `export_mixin.py` | PDF/JPG/split-JPG export, screenshots, batch operations, and `.cmusic`/`.pkl` I/O |
| `undo_mixin.py` | Multi-step undo/redo history with bounded RAM budgets |
| `cmusic_format.py` | `.cmusic` ZIP reader, writer, `.pkl` converter, and file combiner |
| `ui_components.py` | Dark/Light themes, custom sliders, tooltips, and searchable shortcuts dialog |
| `settings_manager.py` | Persistent per-user settings (`settings.json`) and color palette (`colors.txt`) |
| `PDFtoImages.py` | PDF-to-image conversion helper using `pdf2image` |
| `FeatureObject.py`, `Note.py`, `Region.py`, `StaffLine.py` | Core musical feature data models |
