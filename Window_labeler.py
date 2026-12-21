import argparse
import copy
import json
import os
import pickle
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from Note import Note


# =============================================================================
# Chord Catalog & Automatic Chord Detection Engine
# =============================================================================

ROOT_ORDER = [
    "C", "C#", "Db", "D", "D#", "Eb", "E",
    "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B",
]

ROOT_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
    "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}

# Preferred enharmonic spellings when pitch spelling alone is tied
PC_TO_ROOTS = {
    0: ["C"],
    1: ["C#", "Db"],
    2: ["D"],
    3: ["Eb", "D#"],
    4: ["E"],
    5: ["F"],
    6: ["F#", "Gb"],
    7: ["G"],
    8: ["Ab", "G#"],
    9: ["A"],
    10: ["Bb", "A#"],
    11: ["B"],
}

LETTER_TO_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LETTER_ORDER = ["C", "D", "E", "F", "G", "A", "B"]

ACC_TO_SEMITONE = {
    "": 0,
    "natural": 0,
    "sharp": 1,
    "flat": -1,
    "double_sharp": 2,
    "double_flat": -2,
}

ACC_TO_SYMBOL = {
    "": "",
    "natural": "",
    "sharp": "#",
    "flat": "b",
    "double_sharp": "##",
    "double_flat": "bb",
}

TRIAD_TYPES = [
    ("major", "Major", "1"),
    ("minor", "Minor", "2"),
    ("diminished", "Diminished", "3"),
    ("augmented", "Augmented", "4"),
]

TETRAD_TYPES = [
    ("maj7", "Major 7th (maj7)", "5"),
    ("dom7", "Dominant 7th (dom7)", "6"),
    ("min7", "Minor 7th (min7)", "7"),
    ("min7b5", "Half-Dim (min7b5)", "8"),
    ("dim7", "Diminished 7th (dim7)", "9"),
    ("minmaj7", "Minor-Major 7th (minmaj7)", "0"),
]

ALL_CHORD_TYPES = TRIAD_TYPES + TETRAD_TYPES
TYPE_CODE_TO_LABEL = {code: label for code, label, _ in ALL_CHORD_TYPES}
TYPE_LABEL_TO_CODE = {label: code for code, label, _ in ALL_CHORD_TYPES}
TYPE_CODE_TO_CATEGORY = {code: "Triad" for code, _, _ in TRIAD_TYPES}
TYPE_CODE_TO_CATEGORY.update({code: "Tetrad" for code, _, _ in TETRAD_TYPES})
KEY_DIGIT_TO_TYPE = {key: code for code, _, key in ALL_CHORD_TYPES}

# Semitone intervals & diatonic letter steps for each chord type
CHORD_TEMPLATES = {
    "major":      ((0, 4, 7),      (0, 2, 4)),
    "minor":      ((0, 3, 7),      (0, 2, 4)),
    "diminished": ((0, 3, 6),      (0, 2, 4)),
    "augmented":  ((0, 4, 8),      (0, 2, 4)),
    "maj7":       ((0, 4, 7, 11),  (0, 2, 4, 6)),
    "dom7":       ((0, 4, 7, 10),  (0, 2, 4, 6)),
    "min7":       ((0, 3, 7, 10),  (0, 2, 4, 6)),
    "min7b5":     ((0, 3, 6, 10),  (0, 2, 4, 6)),
    "dim7":       ((0, 3, 6, 9),   (0, 2, 4, 6)),
    "minmaj7":    ((0, 3, 7, 11),  (0, 2, 4, 6)),
}


def note_to_pitch_info(note):
    """Return (pitch_class, spelled_name, letter_upper) for a CheatMusic Note, or None if unlabeled."""
    letter = (getattr(note, "letter", "") or "").strip().upper()
    if letter not in LETTER_TO_PC:
        return None
    acc = (getattr(note, "accidental", "") or "").strip().lower()
    offset = ACC_TO_SEMITONE.get(acc, 0)
    pc = (LETTER_TO_PC[letter] + offset) % 12
    spelled = letter + ACC_TO_SYMBOL.get(acc, "")
    return pc, spelled, letter


def _expected_chord_letters(root_name, chord_type):
    """Return the set of expected diatonic letter names (e.g. {'F', 'A', 'C'}) for (root_name, chord_type)."""
    base_letter = root_name[0].upper()
    root_idx = LETTER_ORDER.index(base_letter)
    _, letter_steps = CHORD_TEMPLATES[chord_type]
    return {LETTER_ORDER[(root_idx + step) % 7] for step in letter_steps}


def _expected_chord_spellings(root_name, chord_type):
    """Return exact expected spelled note names (e.g. {'F#', 'A#', 'C#'}) for (root_name, chord_type)."""
    root_pc = ROOT_TO_PC[root_name]
    base_letter = root_name[0].upper()
    root_idx = LETTER_ORDER.index(base_letter)
    intervals, letter_steps = CHORD_TEMPLATES[chord_type]
    spellings = set()
    for iv, lstep in zip(intervals, letter_steps):
        target_pc = (root_pc + iv) % 12
        let = LETTER_ORDER[(root_idx + lstep) % 7]
        diff = (target_pc - LETTER_TO_PC[let]) % 12
        if diff > 6:
            diff -= 12
        sym = {0: "", 1: "#", 2: "##", -1: "b", -2: "bb"}.get(diff, "")
        spellings.add(let + sym)
    return spellings


def detect_chord_from_notes(notes):
    """
    Identify the best-matching (root, chord_type, info_dict) from a group of Note objects.
    Handles inversions, octave doublings, enharmonic spellings (F# vs Gb, C# vs Db, etc.),
    omitted-5th 7th chords, and occasional non-chord passing tones.
    Returns (root_name, chord_type, info_dict) or None if fewer than 2 distinct pitch classes.
    """
    parsed = []
    for n in notes:
        info = note_to_pitch_info(n)
        if info is None:
            continue
        pc, spelled, letter = info
        y = n.center[1] if hasattr(n, "center") else 0
        parsed.append((pc, spelled, letter, y))

    if not parsed:
        return None

    pc_counts = {}
    spelled_set = set()
    letter_set = set()
    for pc, spelled, letter, _ in parsed:
        pc_counts[pc] = pc_counts.get(pc, 0) + 1
        spelled_set.add(spelled)
        letter_set.add(letter)

    pcs = set(pc_counts.keys())
    if len(pcs) < 2:
        return None

    # In image coordinates, larger y is visually lower on the page (bass note)
    bass_pc = max(parsed, key=lambda item: item[3])[0]
    total_notes = len(parsed)

    # First pass: score each (root_pc, chord_type)
    best_choice = None
    best_score = -1e9

    for root_pc in range(12):
        candidate_roots = PC_TO_ROOTS[root_pc]
        for chord_type, (intervals, _) in CHORD_TEMPLATES.items():
            template = {(root_pc + iv) % 12 for iv in intervals}
            matched = pcs & template
            missing = template - pcs
            extra = pcs - template

            # Must match at least root + 3rd, or at least 3 distinct chord tones
            has_root = root_pc in pcs
            if len(matched) < 2:
                continue
            if len(template) == 3 and len(matched) < 2:
                continue
            if len(template) == 4 and len(matched) < 3:
                continue

            # Weighted note coverage (counts octave doublings)
            matched_weight = sum(pc_counts[p] for p in matched)
            extra_weight = sum(pc_counts[p] for p in extra)

            score = 0.0
            # Exact pitch-class match gets a strong base bonus
            if not missing and not extra:
                score += 100.0
                # Prefer 4-note tetrad when all 4 tones are present
                score += 10.0 * len(template)
            else:
                score += 22.0 * len(matched)
                # Omitted 5th in a 7th chord (e.g. C-E-Bb = C dom7) is very common in piano music
                fifth_pc = (root_pc + 7) % 12
                for m_pc in missing:
                    if len(template) == 4 and m_pc == fifth_pc and has_root:
                        score -= 6.0
                    elif m_pc == root_pc:
                        score -= 30.0
                    else:
                        score -= 20.0
                score -= 18.0 * len(extra)

            # Weight ratio bonus favors templates explaining the majority of noteheads
            score += 6.0 * (matched_weight / float(total_notes)) - 4.0 * (extra_weight / float(total_notes))

            # Bass note tie-breaker (resolves Am7 vs C6, C dim7 vs Eb/F#/A dim7, C aug vs E/Ab aug)
            if root_pc == bass_pc:
                score += 4.5
            elif has_root:
                score += 1.0

            # Evaluate each enharmonic spelling for this root_pc (e.g., F# vs Gb)
            for enh_idx, root_name in enumerate(candidate_roots):
                exp_spellings = _expected_chord_spellings(root_name, chord_type)
                exp_letters = _expected_chord_letters(root_name, chord_type)
                exact_spell_hits = len(spelled_set & exp_spellings)
                letter_hits = len(letter_set & exp_letters)
                root_spelled_hit = 1.5 if root_name in spelled_set else 0.0
                # Slight preference for simpler/common enharmonic spelling (index 0 in PC_TO_ROOTS)
                pref_bonus = 0.25 if enh_idx == 0 else 0.0
                total_score = score + 2.2 * exact_spell_hits + 0.8 * letter_hits + root_spelled_hit + pref_bonus

                if total_score > best_score:
                    best_score = total_score
                    best_choice = (
                        root_name,
                        chord_type,
                        {
                            "matched_pcs": len(matched),
                            "template_size": len(template),
                            "missing": len(missing),
                            "extra": len(extra),
                            "spelled_notes": sorted(spelled_set),
                            "note_count": total_notes,
                            "score": round(total_score, 2),
                        },
                    )

    return best_choice


# =============================================================================
# Hover Tooltip Helper (matches Window.py style)
# =============================================================================

class ToolTip:
    def __init__(self, widget, text, delay=400, wraplength=340):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.wraplength = wraplength
        self._tip_window = None
        self._after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._cancel, add="+")
        widget.bind("<ButtonPress>", self._cancel, add="+")

    def _schedule(self, event=None):
        self._cancel()
        self._after_id = self.widget.after(self.delay, self._show)

    def _cancel(self, event=None):
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None
        if self._tip_window is not None:
            self._tip_window.destroy()
            self._tip_window = None

    def _show(self):
        if self._tip_window is not None:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self._tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw,
            text=self.text,
            justify="left",
            background="#ffffe0",
            foreground="#111111",
            relief="solid",
            borderwidth=1,
            wraplength=self.wraplength,
            padx=8,
            pady=5,
            font=("TkDefaultFont", 9),
        )
        lbl.pack()


# =============================================================================
# Stamp Asset Manager
# =============================================================================

class ChordStampLibrary:
    """Loads, trims, caches, and renders chord stamp PNGs from the chords/ folder."""

    def __init__(self, chords_dir):
        self.chords_dir = chords_dir
        self._raw_cache = {}          # (root, chord_type) -> (rgba_trimmed, rgb_trimmed)
        self._scaled_cache = {}       # (root, chord_type, scale_key, transparent) -> PIL Image
        self._available = set()
        self._trim_box = None
        self._scan()

    def _scan(self):
        if not os.path.isdir(self.chords_dir):
            return
        for fname in os.listdir(self.chords_dir):
            if not fname.lower().endswith(".png"):
                continue
            stem = fname[:-4]
            if "_" not in stem:
                continue
            root, ctype = stem.split("_", 1)
            self._available.add((root, ctype))

        # Compute a uniform trim box from a representative stamp so all stamps align consistently
        sample_path = self.get_path("C", "dim7")
        if sample_path and os.path.isfile(sample_path):
            with Image.open(sample_path) as im:
                arr = np.array(im.convert("RGB"))
                non_white = np.any(arr < 248, axis=2)
                ys, xs = np.where(non_white)
                if len(xs) > 0 and len(ys) > 0:
                    h, w = arr.shape[:2]
                    pad = 16
                    x0 = max(0, int(xs.min()) - pad)
                    y0 = max(0, int(ys.min()) - pad)
                    x1 = min(w, int(xs.max()) + pad)
                    y1 = min(h, int(ys.max()) + pad)
                    self._trim_box = (x0, y0, x1, y1)

    def get_path(self, root, chord_type):
        return os.path.join(self.chords_dir, f"{root}_{chord_type}.png")

    def has_stamp(self, root, chord_type):
        return (root, chord_type) in self._available

    def _load_pair(self, root, chord_type):
        key = (root, chord_type)
        if key in self._raw_cache:
            return self._raw_cache[key]
        path = self.get_path(root, chord_type)
        if not os.path.isfile(path):
            return None
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            if self._trim_box is not None:
                # Expand trim box dynamically if this stamp has ink outside the default box
                arr_full = np.array(rgb)
                non_white = np.any(arr_full < 248, axis=2)
                ys, xs = np.where(non_white)
                if len(xs) > 0:
                    h, w = arr_full.shape[:2]
                    pad = 12
                    bx0, by0, bx1, by1 = self._trim_box
                    box = (
                        min(bx0, max(0, int(xs.min()) - pad)),
                        min(by0, max(0, int(ys.min()) - pad)),
                        max(bx1, min(w, int(xs.max()) + pad)),
                        max(by1, min(h, int(ys.max()) + pad)),
                    )
                    rgb = rgb.crop(box)
                else:
                    rgb = rgb.crop(self._trim_box)

            arr = np.array(rgb)
            # Soft transparency for near-white background so antialiased edges stay crisp
            min_ch = arr.min(axis=2).astype(np.int16)
            alpha = np.where(min_ch >= 245, 0, np.where(min_ch >= 215, (245 - min_ch) * 255 // 30, 255)).astype(np.uint8)
            rgba_arr = np.dstack((arr, alpha))
            rgba = Image.fromarray(rgba_arr, mode="RGBA")
            self._raw_cache[key] = (rgba, rgb)
            return rgba, rgb

    def get_stamp_image(self, root, chord_type, scale, transparent=True):
        """Return a PIL Image (RGBA if transparent else RGB) resized by `scale`."""
        scale_key = round(max(0.03, float(scale)), 4)
        ckey = (root, chord_type, scale_key, bool(transparent))
        if ckey in self._scaled_cache:
            return self._scaled_cache[ckey]
        pair = self._load_pair(root, chord_type)
        if pair is None:
            return None
        base = pair[0] if transparent else pair[1]
        nw = max(4, int(round(base.width * scale_key)))
        nh = max(4, int(round(base.height * scale_key)))
        resized = base.resize((nw, nh), Image.LANCZOS)
        # Cap cache size gently
        if len(self._scaled_cache) > 256:
            self._scaled_cache.clear()
        self._scaled_cache[ckey] = resized
        return resized

    def get_thumbnail(self, root, chord_type, max_w=120, max_h=72):
        pair = self._load_pair(root, chord_type)
        if pair is None:
            return None
        thumb = pair[1].copy()
        thumb.thumbnail((max_w, max_h), Image.LANCZOS)
        return thumb


# =============================================================================
# Main Chord Labeler Window
# =============================================================================

class ChordLabelerWindow(tk.Tk):
    def __init__(self, initial_pkl=None):
        super().__init__()
        self.title("CheatMusic Chord Labeler")
        self.geometry("1420x900")
        self.dirname = os.path.dirname(os.path.abspath(__file__))
        self.chords_dir = os.path.join(self.dirname, "chords")
        self.stamp_lib = ChordStampLibrary(self.chords_dir)

        # Document state
        self.image_processor = None
        self.file_name = ""
        self.pkl_path = ""
        self.num_pages = 0
        self.image_index = 0
        self.scale = 1.0

        # Placed stamps per page: {page_idx: [dict(root, chord_type, x, y, scale, transparent), ...]}
        self.stamps = {}
        self._undo_stack = []
        self._redo_stack = []
        self._max_undo = 100

        # Canvas / interaction state
        self._cached_page_rgb = None
        self._display_photo = None
        self._canvas_image_id = None
        self._preview_photo = None
        self._preview_item_id = None
        self._thumb_photo = None
        self._highlight_ids = []
        self._rdrag_start = None
        self._rdrag_rect_id = None
        self._moving_stamp = None  # (page_idx, stamp_idx, dx_img, dy_img)

        # UI variables
        self.page_indicator = tk.StringVar(value="Page: 0 / 0")
        self.zoom_indicator = tk.StringVar(value="100%")
        self.status_text = tk.StringVar(value="Ready — Open a .pkl file (Ctrl+O) to begin labeling chords")
        self.chord_status_text = tk.StringVar(value="Active Stamp: C Major")
        self.cursor_coords_text = tk.StringVar(value="x: -, y: -")

        self.root_var = tk.StringVar(value="C")
        self.category_var = tk.StringVar(value="Triad")
        self.type_label_var = tk.StringVar(value=TRIAD_TYPES[0][1])

        self.stamp_scale_var = tk.IntVar(value=35)  # percentage of trimmed stamp size
        self.transparent_bg_var = tk.BooleanVar(value=True)
        self.non_natural_only_var = tk.BooleanVar(value=False)
        self.show_accidentals_var = tk.BooleanVar(value=True)
        self.show_borders_var = tk.BooleanVar(value=False)

        self._build_menu()
        self._build_ui()
        self._bind_events()
        self._refresh_chord_type_options(keep_current=False)
        self._update_stamp_preview_thumb()

        if initial_pkl and os.path.isfile(initial_pkl):
            self.after(50, lambda: self.open_pkl(initial_pkl))

    # -------------------------------------------------------------------------
    # Menu & Toolbar Construction
    # -------------------------------------------------------------------------

    def _build_menu(self):
        menubar = tk.Menu(self)
        self.config(menu=menubar)

        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Open .pkl File... (Ctrl+O)", command=self.open_pkl)
        file_menu.add_separator()
        file_menu.add_command(label="Open Stamp Project (.json)...", command=self.load_stamp_project)
        file_menu.add_command(label="Save Stamp Project (.json)... (Ctrl+S)", command=self.save_stamp_project)
        file_menu.add_separator()
        file_menu.add_command(label="Export Stamped PDF...", command=self.export_stamped_pdf)
        file_menu.add_command(label="Export Stamped JPGs (All Pages)...", command=self.export_stamped_jpgs)
        file_menu.add_command(label="Save Current Page JPG...", command=self.export_current_page_jpg)
        file_menu.add_separator()
        file_menu.add_command(label="Undo (Ctrl+Z)", command=self.undo)
        file_menu.add_command(label="Redo (Ctrl+Shift+Z)", command=self.redo)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.destroy)

        # View menu
        view_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="Zoom In (i)", command=self.zoom_in)
        view_menu.add_command(label="Zoom Out (o)", command=self.zoom_out)
        view_menu.add_command(label="Zoom 100%", command=self.zoom_reset)
        view_menu.add_command(label="Fit Width", command=self.zoom_fit)
        view_menu.add_separator()
        view_menu.add_checkbutton(
            label="Only Show Non-Natural (Shaded) Notes (v)",
            variable=self.non_natural_only_var,
            command=self.render_page,
        )
        view_menu.add_checkbutton(
            label="Show Accidentals",
            variable=self.show_accidentals_var,
            command=self.render_page,
        )
        view_menu.add_checkbutton(
            label="Show Note Borders",
            variable=self.show_borders_var,
            command=self.render_page,
        )
        view_menu.add_separator()
        view_menu.add_checkbutton(
            label="Transparent Stamp Background",
            variable=self.transparent_bg_var,
            command=self._on_stamp_style_changed,
        )

        # Stamps menu (all 17 roots x Triads & Tetrads + shortcut quick selectors)
        stamps_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Stamps", menu=stamps_menu)

        by_root_menu = tk.Menu(stamps_menu, tearoff=0)
        for root in ROOT_ORDER:
            rmenu = tk.Menu(by_root_menu, tearoff=0)
            for code, label, key_digit in TRIAD_TYPES:
                if self.stamp_lib.has_stamp(root, code):
                    rmenu.add_command(
                        label=f"{root} {label}   [{key_digit}]",
                        command=lambda r=root, c=code: self.select_chord(r, c),
                    )
            rmenu.add_separator()
            for code, label, key_digit in TETRAD_TYPES:
                if self.stamp_lib.has_stamp(root, code):
                    rmenu.add_command(
                        label=f"{root} {label}   [{key_digit}]",
                        command=lambda r=root, c=code: self.select_chord(r, c),
                    )
            by_root_menu.add_cascade(label=root, menu=rmenu)
        stamps_menu.add_cascade(label="Select Stamp by Root (All 170)", menu=by_root_menu)

        stamps_menu.add_separator()
        triad_quick = tk.Menu(stamps_menu, tearoff=0)
        for code, label, key_digit in TRIAD_TYPES:
            triad_quick.add_command(
                label=f"{label} ({key_digit})",
                command=lambda c=code: self.select_chord(self.root_var.get(), c),
            )
        stamps_menu.add_cascade(label="Triad Types (Current Root)", menu=triad_quick)

        tetrad_quick = tk.Menu(stamps_menu, tearoff=0)
        for code, label, key_digit in TETRAD_TYPES:
            tetrad_quick.add_command(
                label=f"{label} ({key_digit})",
                command=lambda c=code: self.select_chord(self.root_var.get(), c),
            )
        stamps_menu.add_cascade(label="Tetrad Types (Current Root)", menu=tetrad_quick)

        stamps_menu.add_separator()
        stamps_menu.add_command(label="Stamp Scale +5% (.)", command=lambda: self.adjust_stamp_scale(5))
        stamps_menu.add_command(label="Stamp Scale -5% (,)", command=lambda: self.adjust_stamp_scale(-5))
        stamps_menu.add_separator()
        stamps_menu.add_command(label="Clear Stamps on Current Page", command=self.clear_current_page_stamps)
        stamps_menu.add_command(label="Clear All Stamps (All Pages)", command=self.clear_all_stamps)

        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="Keyboard Shortcuts & Controls (?)", command=self.show_shortcuts_dialog)

    def _build_ui(self):
        # Top toolbar container
        toolbar = tk.Frame(self, padx=6, pady=4, relief="groove", bd=1)
        toolbar.pack(side="top", fill="x")

        # 1. File & Navigation group
        nav_group = tk.LabelFrame(toolbar, text="File & Navigation", padx=5, pady=3)
        nav_group.pack(side="left", fill="y", padx=(0, 6))

        open_btn = tk.Button(nav_group, text="Open .pkl", command=self.open_pkl, takefocus=0)
        open_btn.pack(side="left", padx=(0, 6))

        tk.Button(nav_group, text="< Prev", command=self.prev_page, takefocus=0).pack(side="left", padx=1)
        tk.Label(nav_group, textvariable=self.page_indicator, width=11, font=("TkDefaultFont", 9, "bold")).pack(side="left", padx=3)
        tk.Button(nav_group, text="Next >", command=self.next_page, takefocus=0).pack(side="left", padx=1)

        tk.Label(nav_group, text="Go:").pack(side="left", padx=(6, 2))
        self.page_jump_entry = tk.Entry(nav_group, width=4)
        self.page_jump_entry.pack(side="left")
        self.page_jump_entry.bind("<Return>", self._on_page_jump)

        tk.Label(nav_group, text="Zoom:").pack(side="left", padx=(8, 2))
        tk.Button(nav_group, text="-", width=2, command=self.zoom_out, takefocus=0).pack(side="left", padx=1)
        tk.Button(nav_group, textvariable=self.zoom_indicator, width=5, command=self.zoom_reset, takefocus=0).pack(side="left", padx=1)
        tk.Button(nav_group, text="+", width=2, command=self.zoom_in, takefocus=0).pack(side="left", padx=1)
        tk.Button(nav_group, text="Fit", width=3, command=self.zoom_fit, takefocus=0).pack(side="left", padx=1)

        # 2. Chord Stamp Picker group (Root -> Triad/Tetrad -> Chord Type)
        chord_group = tk.LabelFrame(toolbar, text="Chord Stamp (Root → Triad/Tetrad → Type)", padx=6, pady=3)
        chord_group.pack(side="left", fill="y", padx=(0, 6))

        tk.Label(chord_group, text="Root:").pack(side="left", padx=(0, 2))
        self.root_combo = ttk.Combobox(
            chord_group, state="readonly", values=ROOT_ORDER,
            textvariable=self.root_var, width=4, takefocus=0,
        )
        self.root_combo.pack(side="left", padx=(0, 6))
        self.root_combo.bind("<<ComboboxSelected>>", lambda e: self._on_chord_selection_changed())

        tk.Label(chord_group, text="Group:").pack(side="left", padx=(0, 2))
        self.category_combo = ttk.Combobox(
            chord_group, state="readonly", values=["Triad", "Tetrad"],
            textvariable=self.category_var, width=7, takefocus=0,
        )
        self.category_combo.pack(side="left", padx=(0, 6))
        self.category_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_chord_type_options(keep_current=False))

        tk.Label(chord_group, text="Type:").pack(side="left", padx=(0, 2))
        self.type_combo = ttk.Combobox(
            chord_group, state="readonly", values=[],
            textvariable=self.type_label_var, width=22, takefocus=0,
        )
        self.type_combo.pack(side="left", padx=(0, 6))
        self.type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_chord_selection_changed())

        # Live stamp thumbnail preview inside chord group
        self.thumb_label = tk.Label(chord_group, bg="#ffffff", relief="solid", bd=1)
        self.thumb_label.pack(side="left", padx=(4, 2))

        # 3. Stamp Scale & View Mode group
        opts_group = tk.LabelFrame(toolbar, text="Stamp Scale & View Mode", padx=6, pady=2)
        opts_group.pack(side="left", fill="y")

        self.stamp_scale_slider = tk.Scale(
            opts_group, from_=10, to=150, resolution=5, orient="horizontal",
            label="Stamp scale %", variable=self.stamp_scale_var,
            length=135, takefocus=0, command=lambda v: self._on_stamp_style_changed(),
        )
        self.stamp_scale_slider.pack(side="left", padx=(0, 8))

        checks_frame = tk.Frame(opts_group)
        checks_frame.pack(side="left", fill="y")
        self.non_natural_cb = tk.Checkbutton(
            checks_frame,
            text="Non-natural (shaded) notes only (v)",
            variable=self.non_natural_only_var,
            command=self.render_page,
            takefocus=0,
        )
        self.non_natural_cb.pack(anchor="w")

        self.transparent_cb = tk.Checkbutton(
            checks_frame,
            text="Transparent stamp background",
            variable=self.transparent_bg_var,
            command=self._on_stamp_style_changed,
            takefocus=0,
        )
        self.transparent_cb.pack(anchor="w")

        # Tooltips
        self._tooltips = [
            ToolTip(
                self.root_combo,
                "Chord Root: Choose from all 17 roots.\n"
                "Shortcuts: a–g = natural root, Shift+C/D/F/G/A = sharp, "
                "# or = makes sharp, - makes flat, ` makes natural.",
            ),
            ToolTip(self.category_combo, "Chord Category: Switch between Triads (1–4) and Tetrads (5–0). Shortcut: Tab."),
            ToolTip(
                self.type_combo,
                "Chord Type:\nTriads: 1=Major, 2=Minor, 3=Dim, 4=Aug\n"
                "Tetrads: 5=maj7, 6=dom7, 7=min7, 8=min7b5, 9=dim7, 0=minmaj7",
            ),
            ToolTip(
                self.stamp_scale_slider,
                "Stamp Scale %: Resize chord stamps before placing (shortcuts: , = -5%, . = +5%).",
            ),
            ToolTip(
                self.non_natural_cb,
                "Non-natural (shaded) notes only (v): Hide all natural/unshaded notes and show only notes with sharps, flats, double sharps, or double flats.",
            ),
        ]

        # Main scrollable canvas area
        canvas_wrap = tk.Frame(self, bg="#0d9488", padx=3, pady=3)
        canvas_wrap.pack(side="top", fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_wrap, bg="#e2e8f0", highlightthickness=0, cursor="crosshair")
        self.vbar = tk.Scrollbar(canvas_wrap, orient="vertical", command=self.canvas.yview)
        self.hbar = tk.Scrollbar(canvas_wrap, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set)

        self.vbar.pack(side="right", fill="y")
        self.hbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        # Bottom status bar
        status_bar = tk.Frame(self, relief="sunken", bd=1, padx=6, pady=2)
        status_bar.pack(side="bottom", fill="x")
        tk.Label(status_bar, textvariable=self.status_text, anchor="w").pack(side="left", fill="x", expand=True)
        tk.Label(status_bar, textvariable=self.chord_status_text, fg="#0f766e", font=("TkDefaultFont", 9, "bold"), padx=12).pack(side="left")
        tk.Label(status_bar, textvariable=self.cursor_coords_text, width=16, anchor="e").pack(side="right")

    def _bind_events(self):
        # Canvas mouse events
        self.canvas.bind("<Motion>", self._on_mouse_move)
        self.canvas.bind("<Leave>", self._clear_cursor_preview)
        self.canvas.bind("<ButtonPress-1>", self._on_left_press)
        self.canvas.bind("<B1-Motion>", self._on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)
        self.canvas.bind("<ButtonPress-3>", self._on_right_press)
        self.canvas.bind("<B3-Motion>", self._on_right_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_right_release)

        # Scrolling & zoom wheel (Linux + Windows/macOS)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Shift-MouseWheel>", self._on_shift_mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._on_ctrl_mousewheel)
        self.canvas.bind("<Button-4>", self._on_linux_scroll_up)
        self.canvas.bind("<Button-5>", self._on_linux_scroll_down)
        self.canvas.bind("<Shift-Button-4>", lambda e: self.canvas.xview_scroll(-3, "units"))
        self.canvas.bind("<Shift-Button-5>", lambda e: self.canvas.xview_scroll(3, "units"))
        self.canvas.bind("<Control-Button-4>", lambda e: self.zoom_in())
        self.canvas.bind("<Control-Button-5>", lambda e: self.zoom_out())

        # Global keyboard shortcuts
        self.bind("<Left>", lambda e: None if isinstance(e.widget, tk.Entry) else self.prev_page())
        self.bind("<Right>", lambda e: None if isinstance(e.widget, tk.Entry) else self.next_page())
        self.bind("<Tab>", self._on_tab_toggle_category)
        self.bind("<Control-o>", lambda e: self.open_pkl())
        self.bind("<Control-s>", lambda e: self.save_stamp_project())
        self.bind("<Control-z>", lambda e: self.undo())
        self.bind("<Control-Z>", lambda e: self.redo())
        self.bind("<Control-Shift-Z>", lambda e: self.redo())
        self.bind("<Control-Shift-z>", lambda e: self.redo())
        self.bind("<Alt-d>", lambda e: self._set_root_if_valid("Db"))
        self.bind("<Alt-e>", lambda e: self._set_root_if_valid("Eb"))
        self.bind("<Alt-g>", lambda e: self._set_root_if_valid("Gb"))
        self.bind("<Alt-a>", lambda e: self._set_root_if_valid("Ab"))
        self.bind("<Alt-b>", lambda e: self._set_root_if_valid("Bb"))
        self.bind("<Key>", self._on_keypress)

    # -------------------------------------------------------------------------
    # Document Loading & Rendering
    # -------------------------------------------------------------------------

    def _has_pages(self):
        return self.image_processor is not None and self.num_pages > 0

    def open_pkl(self, file_path=""):
        if not file_path:
            file_path = filedialog.askopenfilename(
                title="Open CheatMusic .pkl File",
                initialdir=self.dirname,
                filetypes=[("CheatMusic pkl files", "*.pkl"), ("All files", "*.*")],
            )
        if not file_path:
            return

        self.config(cursor="watch")
        self.status_text.set(f"Loading {os.path.basename(file_path)}...")
        self.update_idletasks()
        try:
            with open(file_path, "rb") as f:
                ip = pickle.load(f)
                try:
                    fname = pickle.load(f)
                except EOFError:
                    fname = os.path.splitext(os.path.basename(file_path))[0]

            # Ensure gray_images and bw_images lists exist with length num_pages
            if not getattr(ip, "gray_images", None) or len(ip.gray_images) < ip.num_pages:
                ip.gray_images = [None] * ip.num_pages
            if not getattr(ip, "bw_images", None) or len(ip.bw_images) < ip.num_pages:
                ip.bw_images = [None] * ip.num_pages

            def _is_encoded_buf(val):
                if isinstance(val, (bytes, bytearray)):
                    return True
                if isinstance(val, np.ndarray):
                    # Compressed PNG buffers from cv.imencode are 1D (N,) or 2D (N, 1)
                    return val.ndim == 1 or (val.ndim == 2 and val.shape[1] == 1)
                return False

            # Decompress PNG-encoded color & bw buffers in memory if compressed .pkl
            for i in range(ip.num_pages):
                raw_color = ip.images[i]
                if raw_color is None:
                    continue
                if _is_encoded_buf(raw_color):
                    buf = np.frombuffer(raw_color, dtype=np.uint8) if isinstance(raw_color, (bytes, bytearray)) else raw_color
                    ip.images[i] = cv.imdecode(buf, cv.IMREAD_COLOR)

                raw_gray = ip.gray_images[i]
                if raw_gray is None or _is_encoded_buf(raw_gray):
                    if raw_gray is not None and _is_encoded_buf(raw_gray):
                        buf_g = np.frombuffer(raw_gray, dtype=np.uint8) if isinstance(raw_gray, (bytes, bytearray)) else raw_gray
                        ip.gray_images[i] = cv.imdecode(buf_g, cv.IMREAD_GRAYSCALE)
                    elif ip.images[i] is not None:
                        ip.gray_images[i] = cv.cvtColor(ip.images[i], cv.COLOR_BGR2GRAY)

                raw_bw = ip.bw_images[i]
                if raw_bw is None or _is_encoded_buf(raw_bw):
                    if raw_bw is not None and _is_encoded_buf(raw_bw):
                        buf_b = np.frombuffer(raw_bw, dtype=np.uint8) if isinstance(raw_bw, (bytes, bytearray)) else raw_bw
                        ip.bw_images[i] = cv.imdecode(buf_b, cv.IMREAD_GRAYSCALE)
                    elif ip.gray_images[i] is not None:
                        ip.bw_images[i] = cv.threshold(ip.gray_images[i], 210, 255, cv.THRESH_BINARY)[1]

            if hasattr(ip, "invalidate_page_cache"):
                ip.invalidate_page_cache()

            self.image_processor = ip
            self.pkl_path = file_path
            self.file_name = fname if isinstance(fname, str) and fname.strip() else os.path.splitext(os.path.basename(file_path))[0]
            self.num_pages = ip.num_pages
            self.image_index = 0
            self.stamps = {}
            self._undo_stack.clear()
            self._redo_stack.clear()

            self.title(f"CheatMusic Chord Labeler — {self.file_name}")
            self.render_page()
            self.zoom_fit()
            self.status_text.set(
                f"Loaded {os.path.basename(file_path)} ({self.num_pages} pages) — "
                "Left-click to stamp | Right-drag notes to auto-detect chord | Right-click stamp to delete"
            )
        except Exception as exc:
            messagebox.showerror("Error Opening .pkl", f"Failed to load {file_path}:\n{exc}")
            self.status_text.set("Failed to load .pkl file")
        finally:
            self.config(cursor="")

    def _render_base_page_rgb(self, page_index):
        """Render the colored sheet music for page_index (respecting non-natural filter) as an RGB numpy array."""
        ip = self.image_processor
        if ip.images[page_index] is None:
            return None
        show_acc = 1 if (self.show_accidentals_var.get() and not self.non_natural_only_var.get()) else 0
        filter_flags = [0, 0, 0, 0, 0, 1, show_acc, 0]
        only_filter = "non_natural" if self.non_natural_only_var.get() else "none"
        bgr = ip.draw_image_without_writing(
            filter_flags,
            page_index,
            self.show_borders_var.get(),
            False,
            "0",
            None,
            1,
            only_filter,
        )
        return cv.cvtColor(bgr, cv.COLOR_BGR2RGB)

    def _compose_page_with_stamps(self, page_index, base_rgb=None):
        """Return a PIL RGB Image of page_index with all placed chord stamps composited on top."""
        if base_rgb is None:
            base_rgb = self._render_base_page_rgb(page_index)
        if base_rgb is None:
            return None
        out = Image.fromarray(base_rgb).convert("RGB")
        for st in self.stamps.get(page_index, []):
            stamp_im = self.stamp_lib.get_stamp_image(
                st["root"], st["chord_type"], st["scale"], transparent=st.get("transparent", True)
            )
            if stamp_im is None:
                continue
            px = int(round(st["x"] - stamp_im.width / 2.0))
            py = int(round(st["y"] - stamp_im.height / 2.0))
            if stamp_im.mode == "RGBA":
                out.paste(stamp_im, (px, py), stamp_im)
            else:
                out.paste(stamp_im, (px, py))
        return out

    def render_page(self):
        if not self._has_pages():
            self.page_indicator.set("Page: 0 / 0")
            return
        self.page_indicator.set(f"Page: {self.image_index + 1} / {self.num_pages}")
        self._cached_page_rgb = self._render_base_page_rgb(self.image_index)
        self._display_page()

    def _display_page(self):
        if not self._has_pages() or self._cached_page_rgb is None:
            return
        composed = self._compose_page_with_stamps(self.image_index, self._cached_page_rgb)
        if composed is None:
            return
        w, h = composed.size
        if abs(self.scale - 1.0) > 1e-4:
            nw = max(1, int(round(w * self.scale)))
            nh = max(1, int(round(h * self.scale)))
            resamp = Image.BILINEAR if self.scale > 1.0 else Image.LANCZOS
            disp = composed.resize((nw, nh), resamp)
        else:
            disp = composed

        self._display_photo = ImageTk.PhotoImage(disp)
        if self._canvas_image_id is None:
            self._canvas_image_id = self.canvas.create_image(0, 0, image=self._display_photo, anchor="nw")
        else:
            self.canvas.itemconfig(self._canvas_image_id, image=self._display_photo)
        self.canvas.tag_lower(self._canvas_image_id)
        self.canvas.config(scrollregion=(0, 0, disp.width, disp.height))
        self.zoom_indicator.set(f"{round(self.scale * 100)}%")

    # -------------------------------------------------------------------------
    # Navigation & Zoom
    # -------------------------------------------------------------------------

    def go_to_page(self, page_idx):
        if not self._has_pages():
            return
        self.image_index = max(0, min(self.num_pages - 1, int(page_idx)))
        self._clear_highlights()
        self.render_page()
        self.canvas.yview_moveto(0)

    def prev_page(self):
        if self._has_pages():
            self.go_to_page((self.image_index - 1) % self.num_pages)

    def next_page(self):
        if self._has_pages():
            self.go_to_page((self.image_index + 1) % self.num_pages)

    def _on_page_jump(self, event=None):
        if not self._has_pages():
            return
        raw = self.page_jump_entry.get().strip()
        try:
            # Accept 1-based page number matching "Page: X / N"
            target = int(raw) - 1
            self.go_to_page(target)
        except ValueError:
            self.status_text.set(f"Invalid page number: {raw!r}")
        self.focus_set()

    def zoom_in(self):
        if not self._has_pages():
            return
        self.scale = min(4.0, round(self.scale * 1.15, 3))
        self._display_page()

    def zoom_out(self):
        if not self._has_pages():
            return
        self.scale = max(0.2, round(self.scale / 1.15, 3))
        self._display_page()

    def zoom_reset(self):
        if not self._has_pages():
            return
        self.scale = 1.0
        self._display_page()

    def zoom_fit(self):
        if not self._has_pages() or self._cached_page_rgb is None:
            return
        self.update_idletasks()
        cw = max(200, self.canvas.winfo_width() - 16)
        img_w = self._cached_page_rgb.shape[1]
        if img_w > 0:
            self.scale = max(0.2, min(2.0, cw / float(img_w)))
            self._display_page()

    def _on_mousewheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(delta * 3, "units")

    def _on_shift_mousewheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.canvas.xview_scroll(delta * 3, "units")

    def _on_ctrl_mousewheel(self, event):
        if event.delta > 0:
            self.zoom_in()
        else:
            self.zoom_out()

    def _on_linux_scroll_up(self, event):
        self.canvas.yview_scroll(-3, "units")

    def _on_linux_scroll_down(self, event):
        self.canvas.yview_scroll(3, "units")

    # -------------------------------------------------------------------------
    # Chord Stamp Selection & Shortcuts
    # -------------------------------------------------------------------------

    def get_active_chord(self):
        root = self.root_var.get()
        ctype = TYPE_LABEL_TO_CODE.get(self.type_label_var.get(), "major")
        return root, ctype

    def _refresh_chord_type_options(self, keep_current=True):
        cat = self.category_var.get()
        options = [label for _, label, _ in (TRIAD_TYPES if cat == "Triad" else TETRAD_TYPES)]
        self.type_combo.config(values=options)
        if not keep_current or self.type_label_var.get() not in options:
            self.type_label_var.set(options[0])
        self._on_chord_selection_changed()

    def select_chord(self, root, chord_type):
        if root not in ROOT_ORDER or chord_type not in TYPE_CODE_TO_LABEL:
            return
        self.root_var.set(root)
        self.category_var.set(TYPE_CODE_TO_CATEGORY[chord_type])
        self._refresh_chord_type_options(keep_current=True)
        self.type_label_var.set(TYPE_CODE_TO_LABEL[chord_type])
        self._on_chord_selection_changed()

    def _set_root_if_valid(self, root):
        if root in ROOT_ORDER:
            self.root_var.set(root)
            self._on_chord_selection_changed()

    def _modify_current_root_accidental(self, acc_char):
        base = self.root_var.get()[0]
        candidate = base if acc_char == "" else f"{base}{acc_char}"
        if candidate in ROOT_ORDER:
            self.root_var.set(candidate)
            self._on_chord_selection_changed()
        else:
            self.status_text.set(f"No stamp root for {candidate} (available: {', '.join(ROOT_ORDER)})")

    def _on_tab_toggle_category(self, event=None):
        if isinstance(event.widget, tk.Entry):
            return
        self.category_var.set("Tetrad" if self.category_var.get() == "Triad" else "Triad")
        self._refresh_chord_type_options(keep_current=False)
        return "break"

    def _on_chord_selection_changed(self):
        root, ctype = self.get_active_chord()
        cat = TYPE_CODE_TO_CATEGORY.get(ctype, "Triad")
        label = TYPE_CODE_TO_LABEL.get(ctype, ctype)
        self.chord_status_text.set(f"Active Stamp: {root} {label} ({cat})")
        self._update_stamp_preview_thumb()

    def _on_stamp_style_changed(self):
        self._update_stamp_preview_thumb()
        self._clear_cursor_preview()

    def adjust_stamp_scale(self, delta_pct):
        new_val = max(10, min(150, self.stamp_scale_var.get() + delta_pct))
        self.stamp_scale_var.set(new_val)
        self.status_text.set(f"Stamp scale: {new_val}%")
        self._clear_cursor_preview()

    def _update_stamp_preview_thumb(self):
        root, ctype = self.get_active_chord()
        thumb = self.stamp_lib.get_thumbnail(root, ctype, max_w=96, max_h=44)
        if thumb is not None:
            self._thumb_photo = ImageTk.PhotoImage(thumb)
            self.thumb_label.config(image=self._thumb_photo, text="")
        else:
            self.thumb_label.config(image="", text="No PNG")

    def _on_keypress(self, event):
        if isinstance(event.widget, tk.Entry):
            return
        # Ignore when Ctrl or Alt modifier is held (handled by dedicated bindings).
        # Note: on Windows, 0x0008 is NumLock while Alt is 0x20000.
        alt_mask = 0x20000 if sys.platform == "win32" else (0x0008 | 0x0010 | 0x20000 if sys.platform == "darwin" else 0x0008)
        if (event.state & 0x4) or (event.state & alt_mask):
            return
        c = event.char
        if not c:
            return

        # Zoom & page jumps
        if c in ("i", "I"):
            self.zoom_in()
            return
        if c in ("o", "O"):
            self.zoom_out()
            return
        if c in ("[", "]", "{", "}") and self._has_pages():
            deltas = {"[": -5, "]": 5, "{": -10, "}": 10}
            self.go_to_page((self.image_index + deltas[c]) % self.num_pages)
            return
        if c in ("v", "V"):
            self.non_natural_only_var.set(not self.non_natural_only_var.get())
            self.render_page()
            mode_lbl = "Non-Natural (Shaded) Notes Only" if self.non_natural_only_var.get() else "All Colored Notes"
            self.status_text.set(f"View Mode: {mode_lbl}")
            return
        if c == ",":
            self.adjust_stamp_scale(-5)
            return
        if c == ".":
            self.adjust_stamp_scale(5)
            return
        if c == "?":
            self.show_shortcuts_dialog()
            return

        # Root selection: lowercase c,d,e,f,g,a,b -> natural root; Shift+C/D/F/G/A -> sharp root
        if c in ("c", "d", "e", "f", "g", "a", "b"):
            self._set_root_if_valid(c.upper())
            return
        if c in ("C", "D", "F", "G", "A"):
            self._set_root_if_valid(c + "#")
            return
        # Root accidental modifiers: # or = -> sharp, - -> flat, ` -> natural
        if c in ("#", "="):
            self._modify_current_root_accidental("#")
            return
        if c == "-":
            self._modify_current_root_accidental("b")
            return
        if c == "`":
            self._modify_current_root_accidental("")
            return

        # Chord types: 1-4 = Triads, 5-0 = Tetrads
        if c in KEY_DIGIT_TO_TYPE:
            self.select_chord(self.root_var.get(), KEY_DIGIT_TO_TYPE[c])
            return

    # -------------------------------------------------------------------------
    # Canvas Interaction: Preview, Place, Move, Delete & Right-Drag Chord Detect
    # -------------------------------------------------------------------------

    def _canvas_to_image(self, cx, cy):
        s = self.scale if self.scale > 0 else 1.0
        return cx / s, cy / s

    def _clear_cursor_preview(self, event=None):
        if self._preview_item_id is not None:
            self.canvas.delete(self._preview_item_id)
            self._preview_item_id = None

    def _clear_highlights(self):
        for item_id in self._highlight_ids:
            self.canvas.delete(item_id)
        self._highlight_ids.clear()

    def _on_mouse_move(self, event):
        if not self._has_pages():
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        ix, iy = self._canvas_to_image(cx, cy)
        self.cursor_coords_text.set(f"x: {int(ix)}, y: {int(iy)}")

        # Don't show ghost stamp while right-dragging a chord detection box
        if self._rdrag_start is not None:
            self._clear_cursor_preview()
            return

        root, ctype = self.get_active_chord()
        effective_scale = (self.stamp_scale_var.get() / 100.0) * self.scale
        preview_im = self.stamp_lib.get_stamp_image(
            root, ctype, effective_scale, transparent=self.transparent_bg_var.get()
        )
        if preview_im is None:
            self._clear_cursor_preview()
            return

        # Make preview slightly translucent so user sees exact alignment underneath
        if preview_im.mode != "RGBA":
            ghost = preview_im.convert("RGBA")
            alpha = ghost.getchannel("A").point(lambda a: int(a * 0.72))
            ghost.putalpha(alpha)
        else:
            ghost = preview_im.copy()
            alpha = ghost.getchannel("A").point(lambda a: int(a * 0.72))
            ghost.putalpha(alpha)

        self._preview_photo = ImageTk.PhotoImage(ghost)
        if self._preview_item_id is None:
            self._preview_item_id = self.canvas.create_image(cx, cy, image=self._preview_photo, anchor="center")
        else:
            self.canvas.coords(self._preview_item_id, cx, cy)
            self.canvas.itemconfig(self._preview_item_id, image=self._preview_photo)

    def _find_stamp_at(self, page_index, ix, iy):
        """Return index of topmost placed stamp containing image point (ix, iy), or None."""
        page_stamps = self.stamps.get(page_index, [])
        for idx in range(len(page_stamps) - 1, -1, -1):
            st = page_stamps[idx]
            im = self.stamp_lib.get_stamp_image(st["root"], st["chord_type"], st["scale"], transparent=True)
            if im is None:
                continue
            hw = im.width / 2.0
            hh = im.height / 2.0
            if (st["x"] - hw) <= ix <= (st["x"] + hw) and (st["y"] - hh) <= iy <= (st["y"] + hh):
                return idx
        return None

    def _on_left_press(self, event):
        if not self._has_pages():
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        ix, iy = self._canvas_to_image(cx, cy)

        # Ctrl + Left-click drags an existing placed stamp
        if event.state & 0x4:
            hit = self._find_stamp_at(self.image_index, ix, iy)
            if hit is not None:
                self._push_undo()
                st = self.stamps[self.image_index][hit]
                self._moving_stamp = (self.image_index, hit, st["x"] - ix, st["y"] - iy)
                self._clear_cursor_preview()
                return

        # Standard Left-click places active stamp
        root, ctype = self.get_active_chord()
        if not self.stamp_lib.has_stamp(root, ctype):
            self.status_text.set(f"Stamp PNG not found for {root}_{ctype}.png")
            return
        self._push_undo()
        self.stamps.setdefault(self.image_index, []).append({
            "root": root,
            "chord_type": ctype,
            "x": ix,
            "y": iy,
            "scale": self.stamp_scale_var.get() / 100.0,
            "transparent": self.transparent_bg_var.get(),
        })
        self._display_page()
        label = TYPE_CODE_TO_LABEL.get(ctype, ctype)
        self.status_text.set(f"Stamped {root} {label} at ({int(ix)}, {int(iy)})  [Ctrl+drag to move, Right-click to delete]")

    def _on_left_drag(self, event):
        if self._moving_stamp is None:
            return
        page_idx, hit, dx, dy = self._moving_stamp
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        ix, iy = self._canvas_to_image(cx, cy)
        st = self.stamps[page_idx][hit]
        st["x"] = ix + dx
        st["y"] = iy + dy
        self._display_page()

    def _on_left_release(self, event):
        if self._moving_stamp is not None:
            self._moving_stamp = None
            self.status_text.set("Moved stamp")

    def _on_right_press(self, event):
        if not self._has_pages():
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        self._rdrag_start = (cx, cy)
        self._clear_cursor_preview()
        if self._rdrag_rect_id is not None:
            self.canvas.delete(self._rdrag_rect_id)
        self._rdrag_rect_id = self.canvas.create_rectangle(
            cx, cy, cx, cy, outline="#0d9488", width=2, dash=(5, 3)
        )

    def _on_right_drag(self, event):
        if self._rdrag_start is None or self._rdrag_rect_id is None:
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        sx, sy = self._rdrag_start
        self.canvas.coords(self._rdrag_rect_id, sx, sy, cx, cy)

    def _on_right_release(self, event):
        if self._rdrag_start is None:
            return
        sx, sy = self._rdrag_start
        ex = self.canvas.canvasx(event.x)
        ey = self.canvas.canvasy(event.y)
        self._rdrag_start = None
        if self._rdrag_rect_id is not None:
            self.canvas.delete(self._rdrag_rect_id)
            self._rdrag_rect_id = None

        # Short right-click (<= 6 px): delete placed stamp under cursor
        if abs(ex - sx) <= 6 and abs(ey - sy) <= 6:
            ix, iy = self._canvas_to_image(ex, ey)
            hit = self._find_stamp_at(self.image_index, ix, iy)
            if hit is not None:
                self._push_undo()
                removed = self.stamps[self.image_index].pop(hit)
                self._display_page()
                self.status_text.set(
                    f"Deleted stamp: {removed['root']} {TYPE_CODE_TO_LABEL.get(removed['chord_type'], removed['chord_type'])}"
                )
            return

        # Right-click and drag: detect chord from notes inside dragged rectangle
        ix0, iy0 = self._canvas_to_image(min(sx, ex), min(sy, ey))
        ix1, iy1 = self._canvas_to_image(max(sx, ex), max(sy, ey))
        self._detect_chord_in_box(ix0, iy0, ix1, iy1)

    def _detect_chord_in_box(self, x0, y0, x1, y1):
        self._clear_highlights()
        page_notes = self.image_processor.notes[self.image_index] or []
        selected = [
            n for n in page_notes
            if n.letter and x0 <= n.center[0] <= x1 and y0 <= n.center[1] <= y1
        ]
        if not selected:
            self.status_text.set("No labeled notes found in right-drag selection")
            return

        # Briefly highlight the notes used for detection
        for n in selected:
            hid = self.canvas.create_rectangle(
                n.topleft[0] * self.scale,
                n.topleft[1] * self.scale,
                n.bottomright[0] * self.scale,
                n.bottomright[1] * self.scale,
                outline="#0d9488",
                width=2,
            )
            self._highlight_ids.append(hid)
        self.after(1400, self._clear_highlights)

        result = detect_chord_from_notes(selected)
        if result is None:
            spelled = sorted({note_to_pitch_info(n)[1] for n in selected if note_to_pitch_info(n)})
            self.status_text.set(f"Need at least 2 distinct pitches to detect a chord (found: {', '.join(spelled)})")
            return

        root, ctype, info = result
        self.select_chord(root, ctype)
        label = TYPE_CODE_TO_LABEL.get(ctype, ctype)
        notes_str = ", ".join(info["spelled_notes"])
        qual = "exact match" if (info["missing"] == 0 and info["extra"] == 0) else f"best fit, missing={info['missing']}, extra={info['extra']}"
        self.status_text.set(
            f"Detected: {root} {label}  ({qual} from {info['note_count']} note(s): {notes_str}) — Left-click to stamp!"
        )

    # -------------------------------------------------------------------------
    # Undo / Redo & Clear
    # -------------------------------------------------------------------------

    def _push_undo(self):
        self._undo_stack.append(copy.deepcopy(self.stamps))
        if len(self._undo_stack) > self._max_undo:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self):
        if not self._undo_stack:
            self.status_text.set("Nothing to undo")
            return
        self._redo_stack.append(copy.deepcopy(self.stamps))
        self.stamps = self._undo_stack.pop()
        self._display_page()
        self.status_text.set("Undid last stamp action")

    def redo(self):
        if not self._redo_stack:
            self.status_text.set("Nothing to redo")
            return
        self._undo_stack.append(copy.deepcopy(self.stamps))
        self.stamps = self._redo_stack.pop()
        self._display_page()
        self.status_text.set("Redid stamp action")

    def clear_current_page_stamps(self):
        if not self._has_pages():
            return
        if not self.stamps.get(self.image_index):
            return
        self._push_undo()
        self.stamps[self.image_index] = []
        self._display_page()
        self.status_text.set(f"Cleared stamps on page {self.image_index + 1}")

    def clear_all_stamps(self):
        if not self._has_pages() or not any(self.stamps.values()):
            return
        if not messagebox.askokcancel("Clear All Stamps", "Delete all placed stamps on every page?"):
            return
        self._push_undo()
        self.stamps = {}
        self._display_page()
        self.status_text.set("Cleared all stamps")

    # -------------------------------------------------------------------------
    # Project Save/Load & Exporting Stamped Scores
    # -------------------------------------------------------------------------

    def save_stamp_project(self):
        if not self._has_pages():
            return
        path = filedialog.asksaveasfilename(
            title="Save Stamp Project",
            initialdir=self.dirname,
            initialfile=f"{self.file_name}_stamps.json",
            defaultextension=".json",
            filetypes=[("JSON stamp project", "*.json")],
        )
        if not path:
            return
        payload = {
            "pkl_path": self.pkl_path,
            "file_name": self.file_name,
            "stamps": {str(k): v for k, v in self.stamps.items() if v},
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        self.status_text.set(f"Saved stamp project: {os.path.basename(path)}")

    def load_stamp_project(self):
        path = filedialog.askopenfilename(
            title="Open Stamp Project",
            initialdir=self.dirname,
            filetypes=[("JSON stamp project", "*.json")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            pkl = payload.get("pkl_path", "")
            if (not self._has_pages()) and pkl and os.path.isfile(pkl):
                self.open_pkl(pkl)
            self._push_undo()
            self.stamps = {int(k): v for k, v in payload.get("stamps", {}).items()}
            self._display_page()
            self.status_text.set(f"Loaded stamp project: {os.path.basename(path)}")
        except Exception as exc:
            messagebox.showerror("Error", f"Could not load stamp project:\n{exc}")

    def export_stamped_pdf(self):
        if not self._has_pages():
            return
        pdf_path = filedialog.asksaveasfilename(
            title="Export Stamped PDF",
            initialdir=self.dirname,
            initialfile=f"{self.file_name}_chords.pdf",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
        )
        if not pdf_path:
            return
        self.config(cursor="watch")
        try:
            pages = []
            for i in range(self.num_pages):
                self.status_text.set(f"Exporting PDF page {i + 1}/{self.num_pages}...")
                self.update_idletasks()
                im = self._compose_page_with_stamps(i)
                if im is not None:
                    pages.append(im)
            if pages:
                pages[0].save(pdf_path, "PDF", resolution=100.0, save_all=True, append_images=pages[1:])
                self.status_text.set(f"Exported stamped PDF: {os.path.basename(pdf_path)}")
        finally:
            self.config(cursor="")

    def export_stamped_jpgs(self):
        if not self._has_pages():
            return
        folder = filedialog.askdirectory(title="Select Output Folder for Stamped JPGs", initialdir=self.dirname)
        if not folder:
            return
        self.config(cursor="watch")
        try:
            for i in range(self.num_pages):
                self.status_text.set(f"Exporting JPG page {i + 1}/{self.num_pages}...")
                self.update_idletasks()
                im = self._compose_page_with_stamps(i)
                if im is not None:
                    im.save(os.path.join(folder, f"{self.file_name}_chords_{i}.jpg"), "JPEG", quality=100)
            self.status_text.set(f"Exported {self.num_pages} stamped JPG(s) to {folder}")
        finally:
            self.config(cursor="")

    def export_current_page_jpg(self):
        if not self._has_pages():
            return
        path = filedialog.asksaveasfilename(
            title="Save Current Page JPG",
            initialdir=self.dirname,
            initialfile=f"{self.file_name}_chords_p{self.image_index}.jpg",
            defaultextension=".jpg",
            filetypes=[("JPEG", "*.jpg")],
        )
        if not path:
            return
        im = self._compose_page_with_stamps(self.image_index)
        if im is not None:
            im.save(path, "JPEG", quality=100)
            self.status_text.set(f"Saved {os.path.basename(path)}")

    def show_shortcuts_dialog(self):
        msg = (
            "MOUSE CONTROLS\n"
            "• Left-click: Place active chord stamp\n"
            "• Right-click & drag: Auto-detect chord from notes & select its stamp\n"
            "• Right-click on stamp: Delete that stamp\n"
            "• Ctrl + Left-drag on stamp: Move stamp\n"
            "• Scroll / Shift+Scroll / Ctrl+Scroll: Vertical / Horizontal / Zoom\n\n"
            "CHORD STAMP SHORTCUTS (ALL 170 STAMPS)\n"
            "• c, d, e, f, g, a, b: Select natural root\n"
            "• Shift + C/D/F/G/A: Select C#, D#, F#, G#, A#\n"
            "• Alt + D/E/G/A/B: Select Db, Eb, Gb, Ab, Bb\n"
            "• # or = / - / `: Change current root to sharp / flat / natural\n"
            "• Tab: Switch Triad ↔ Tetrad\n"
            "• Triads:  1=Major, 2=Minor, 3=Diminished, 4=Augmented\n"
            "• Tetrads: 5=maj7, 6=dom7, 7=min7, 8=min7b5, 9=dim7, 0=minmaj7\n\n"
            "VIEW, SCALE & NAVIGATION\n"
            "• v: Toggle Non-Natural (Shaded) Notes Only view\n"
            "• , / .: Decrease / Increase stamp scale by 5%\n"
            "• i / o: Zoom in / Zoom out\n"
            "• Left / Right: Prev / Next page  ([ ] ±5, { } ±10)\n"
            "• Ctrl+Z / Ctrl+Shift+Z: Undo / Redo\n"
            "• Ctrl+O / Ctrl+S: Open .pkl / Save stamp project"
        )
        messagebox.showinfo("CheatMusic Chord Labeler — Shortcuts", msg)


def main():
    parser = argparse.ArgumentParser(description="CheatMusic Chord Labeler")
    parser.add_argument("--pkl", type=str, default=None, help="Path to a .pkl file to open on launch")
    parser.add_argument("file", nargs="?", default=None, help="Optional positional .pkl file path")
    args = parser.parse_args()
    pkl_path = args.pkl or args.file
    app = ChordLabelerWindow(initial_pkl=pkl_path)
    app.mainloop()


if __name__ == "__main__":
    main()
