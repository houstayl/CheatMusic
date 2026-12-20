import tkinter as tk
from tkinter import ttk


UI_THEMES = {
    "dark": {
        "name": "dark",
        "bg": "#1E2128",
        "card": "#262A33",
        "card_border": "#363C49",
        "fg": "#E5E9F0",
        "muted": "#9CA3AF",
        "accent": "#3B82F6",
        "accent_hover": "#60A5FA",
        "accent_fg": "#FFFFFF",
        "btn_bg": "#303644",
        "btn_hover": "#3D4556",
        "btn_active": "#4A5468",
        "btn_border": "#424958",
        "entry_bg": "#181B21",
        "entry_fg": "#E5E9F0",
        "trough": "#181B21",
        "slider_thumb": "#4B5563",
        "slider_thumb_hover": "#60A5FA",
        "canvas_bg": "#14161B",
        "status_bg": "#181A20",
        "pill_bg": "#2B303B",
        "menu_bg": "#232730",
        "menu_fg": "#E5E9F0",
        "menu_active_bg": "#3B82F6",
        "menu_active_fg": "#FFFFFF",
        "tip_bg": "#111318",
        "tip_fg": "#F3F4F6",
        "tip_border": "#3F4756",
    },
    "light": {
        "name": "light",
        "bg": "#EFF2F6",
        "card": "#FFFFFF",
        "card_border": "#D4DBE6",
        "fg": "#1F2937",
        "muted": "#64748B",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_fg": "#FFFFFF",
        "btn_bg": "#F1F5F9",
        "btn_hover": "#E2E8F0",
        "btn_active": "#CBD5E1",
        "btn_border": "#CBD5E1",
        "entry_bg": "#FFFFFF",
        "entry_fg": "#1F2937",
        "trough": "#E2E8F0",
        "slider_thumb": "#64748B",
        "slider_thumb_hover": "#2563EB",
        "canvas_bg": "#D5DCE6",
        "status_bg": "#E7ECF3",
        "pill_bg": "#FFFFFF",
        "menu_bg": "#F8FAFC",
        "menu_fg": "#1F2937",
        "menu_active_bg": "#2563EB",
        "menu_active_fg": "#FFFFFF",
        "tip_bg": "#1F2937",
        "tip_fg": "#F9FAFB",
        "tip_border": "#374151",
    },
}


def _contrast_text_color(hex_color):
    """Return '#FFFFFF' or '#111827' depending on perceived luminance of hex_color."""
    h = (hex_color or "#000000").lstrip("#")
    if len(h) != 6:
        return "#FFFFFF"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return "#111827" if lum > 155 else "#FFFFFF"


class ToolTip:
    """Modern dark-card hover tooltip for Tkinter widgets."""
    BG = "#1F2937"
    FG = "#F9FAFB"
    BORDER = "#374151"
    FONT_FAMILY = "TkDefaultFont"

    def __init__(self, widget, text, delay_ms=350, wraplength=300):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.wraplength = wraplength
        self._after_id = None
        self._tip_window = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self):
        self._after_id = None
        if self._tip_window is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 10
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except tk.TclError:
            return
        tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        outer = tk.Frame(tw, bg=self.BORDER, padx=1, pady=1)
        outer.pack()
        label = tk.Label(
            outer,
            text=self.text,
            justify="left",
            background=self.BG,
            foreground=self.FG,
            relief="flat",
            borderwidth=0,
            padx=9,
            pady=6,
            wraplength=self.wraplength,
            font=(self.FONT_FAMILY, 9),
        )
        label.pack()
        tw.update_idletasks()
        sw = tw.winfo_screenwidth()
        sh = tw.winfo_screenheight()
        tw_w = tw.winfo_reqwidth()
        tw_h = tw.winfo_reqheight()
        if x + tw_w > sw - 8:
            x = max(8, sw - tw_w - 8)
        if y + tw_h > sh - 8:
            y = max(8, self.widget.winfo_rooty() - tw_h - 6)
        tw.wm_geometry(f"+{x}+{y}")
        self._tip_window = tw

    def _hide(self, _event=None):
        self._cancel()
        if self._tip_window is not None:
            try:
                self._tip_window.destroy()
            except tk.TclError:
                pass
            self._tip_window = None


class ModernSlider(ttk.Frame):
    """Drop-in modern replacement for tk.Scale using ttk.Scale + live value readout."""
    def __init__(self, master, from_=0, to=100, resolution=1, label="", unit="", command=None, initial=None):
        super().__init__(master, style="Card.TFrame")
        self._from = from_
        self._to = to
        self._resolution = resolution
        self._unit = unit
        self._command = command
        self._updating = False
        self._value = self._snap(initial if initial is not None else from_)

        header = ttk.Frame(self, style="Card.TFrame")
        header.pack(fill="x", padx=2)
        self.title_label = ttk.Label(header, text=label, style="SliderTitle.TLabel")
        self.title_label.pack(side="left")
        self.value_var = tk.StringVar(value=self._format_val(self._value))
        self.value_label = ttk.Label(header, textvariable=self.value_var, style="SliderValue.TLabel")
        self.value_label.pack(side="right")

        self.scale = ttk.Scale(
            self,
            from_=from_,
            to=to,
            orient="horizontal",
            command=self._on_scale_move,
            style="Modern.Horizontal.TScale",
            takefocus=0,
        )
        self.scale.pack(fill="x", padx=2, pady=(1, 0))
        self.set(self._value, invoke_command=False)

    def _snap(self, raw):
        v = float(raw)
        if self._resolution and self._resolution > 0:
            v = round((v - self._from) / self._resolution) * self._resolution + self._from
        v = max(self._from, min(self._to, v))
        if isinstance(self._from, int) and isinstance(self._to, int) and isinstance(self._resolution, int):
            return int(round(v))
        return round(v, 4)

    def _format_val(self, val):
        return f"{val}{self._unit}"

    def _on_scale_move(self, raw):
        if self._updating:
            return
        snapped = self._snap(raw)
        if snapped == self._value:
            return
        self._value = snapped
        self.value_var.set(self._format_val(snapped))
        if self._command is not None:
            self._command(snapped)

    def get(self):
        return self._value

    def set(self, value, invoke_command=False):
        snapped = self._snap(value)
        self._value = snapped
        self.value_var.set(self._format_val(snapped))
        self._updating = True
        try:
            self.scale.set(snapped)
        finally:
            self._updating = False
        if invoke_command and self._command is not None:
            self._command(snapped)

    def bind_tooltip(self, tooltip_cls, text, **kwargs):
        return [tooltip_cls(w, text, **kwargs) for w in (self, self.title_label, self.value_label, self.scale)]


KEYBOARD_SHORTCUT_GROUPS = [
    ("Active Tool Selection (no feature selected)", [
        ("T", "Treble Clef"),
        ("R", "Bass Clef"),
        ("S", "Staff Line"),
        ("Y", "Barline"),
        ("H", "Half Note (Auto-extend ON, threshold 80)"),
        ("W", "Whole Note (Auto-extend ON, threshold 80)"),
        ("Q", "Quarter Note (Auto-extend ON, threshold 80)"),
        ("1 / 2 / 3 / 4 / 5", "Double Sharp (1), Sharp (2), Natural (3), Flat (4), Double Flat (5)"),
        ("K", "Key Signature"),
    ]),
    ("Mode & Function Keys", [
        ("F1", "Generate staff lines — Primary (overwrites existing)"),
        ("F2", "Auto-extend notes (using Note width % sweep)"),
        ("F3", "Calculate note letters"),
        ("F4", "Calculate accidental letters"),
        ("F5", "Regenerate images"),
        ("F6", "Open current image (or selected feature crop) in default .jpg editor"),
        ("F7", "Handle half/whole & quarter note overlap"),
        ("F9", "Mode: This Page and Onward"),
        ("F11", "Mode: All pages"),
        ("F12", "Mode: This Page Only"),
    ]),
    ("Navigation, Zoom & View Modes", [
        ("Left / Right", "Previous / Next page (when no feature is selected)"),
        ("[ / ]", "Jump -5 / +5 pages"),
        ("{ / }", "Jump -10 / +10 pages"),
        ("I / O", "Zoom In / Zoom Out"),
        ("M", "Toggle borders & crosshairs"),
        ("Hold ` (backtick)", "Peek at eroded intersection image"),
        ("Z", "Toggle magnifying glass loupe (3.5× native zoom at cursor)"),
        ("Ctrl + H", "View: Color image"),
        ("Ctrl + J", "View: Eroded intersection image"),
        ("Ctrl + K", "View: Black & white image"),
        ("Ctrl + L", "View: Horizontal erode image"),
        ("Ctrl + ;", "View: Vertical erode image"),
        ("Ctrl + '", "View: Only vertically eroded image"),
    ]),
    ("Show / Hide Layers & Error Filters", [
        ("Ctrl + S", "Toggle Staff Lines"),
        ("Ctrl + R", "Toggle Bass Clefs"),
        ("Ctrl + T", "Toggle Treble Clefs"),
        ("Ctrl + Y", "Toggle Barlines"),
        ("Ctrl + N", "Toggle Notes"),
        ("Ctrl + 1 .. 5", "Toggle Accidentals"),
        ("Ctrl + A .. G", "Filter notes by letter A–G"),
        ("Ctrl + 8", "Filter: Detect tie errors"),
        ("Ctrl + 9", "Filter: Detect chord letter errors (improved)"),
        ("Ctrl + 0", "Filter: Detect accidental errors"),
        ("Escape", "Clear active filter / deselect current feature"),
    ]),
    ("Selected Feature Editing", [
        ("A .. G", "Set letter on selected note or accidental"),
        ("1 .. 5 / 6", "Set accidental (1=×, 2=♯, 3=♮, 4=♭, 5=♭♭, 6=Clear)"),
        ("V", "Fill holes in selected quarter note"),
        ("Delete", "Delete selected feature"),
        ("Arrow keys", "Expand that border outward by 1 px"),
        ("Shift + Arrows", "Shrink opposite border inward by 1 px"),
        ("Alt + Arrows", "Expand that border outward by 5 px"),
        ("Ctrl + Arrows", "Move feature center by 1 px"),
        ("\\  /  |", "Expand left & right horizontally by 1 px / 5 px"),
    ]),
    ("Undo / Redo & Screenshots", [
        ("Ctrl + Z", "Undo"),
        ("Ctrl + Shift + Z", "Redo"),
        ("Ctrl + P", "Save screenshot of current view"),
        ("Shift + P", "Save screenshot from top of page to 2nd region border"),
    ]),
    ("Mouse + Modifier Gestures", [
        ("Left-click", "Select hovered feature, or smart-add (notes, accidentals, barlines)"),
        ("Left-drag", "Template match (or set key signature)"),
        ("Shift + Left-click", "Simple 1-blob flood-fill add (quarter: raw; half/whole: 1 space)"),
        ("Shift + Left-drag", "Manual add box (no template matching / no auto-extend)"),
        ("Right-drag", "Box-delete features of the active tool type"),
        ("Middle-drag", "Pan canvas"),
        ("Scroll / Shift+Scroll", "Vertical / Horizontal scroll (deselects current feature)"),
        ("Ctrl + Scroll", "Zoom at cursor (deselects current feature)"),
        ("Alt + Scroll", "Step Erode strength % by ±10% with eroded peek"),
    ]),
]


def open_keyboard_shortcuts_dialog(parent, theme, font_family="TkDefaultFont"):
    """Open a clean, searchable, themed keyboard shortcuts reference dialog."""
    existing = getattr(parent, "_shortcuts_dialog", None)
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.lift()
                existing.focus_force()
                return existing
        except tk.TclError:
            pass

    win = tk.Toplevel(parent)
    parent._shortcuts_dialog = win
    win.title("Keyboard Shortcuts — CheatMusic")
    win.geometry("680x580")
    win.minsize(520, 400)
    win.configure(bg=theme["bg"])
    win.transient(parent)

    # Header + search bar
    header = tk.Frame(win, bg=theme["bg"], padx=14, pady=10)
    header.pack(fill="x")
    tk.Label(
        header,
        text="Keyboard & Mouse Shortcuts",
        bg=theme["bg"],
        fg=theme["fg"],
        font=(font_family, 13, "bold"),
    ).pack(side="left")

    search_var = tk.StringVar()
    search_frame = tk.Frame(header, bg=theme["card_border"], padx=1, pady=1)
    search_frame.pack(side="right")
    search_entry = tk.Entry(
        search_frame,
        textvariable=search_var,
        width=24,
        bg=theme["entry_bg"],
        fg=theme["entry_fg"],
        insertbackground=theme["fg"],
        relief="flat",
        font=(font_family, 9),
    )
    search_entry.pack(padx=6, pady=3)
    tk.Label(
        header,
        text="Filter:",
        bg=theme["bg"],
        fg=theme["muted"],
        font=(font_family, 9),
    ).pack(side="right", padx=(0, 6))

    # Scrollable body
    body_wrap = tk.Frame(win, bg=theme["bg"], padx=14, pady=0)
    body_wrap.pack(fill="both", expand=True)

    canvas = tk.Canvas(body_wrap, bg=theme["bg"], highlightthickness=0, borderwidth=0)
    vbar = ttk.Scrollbar(body_wrap, orient="vertical", command=canvas.yview, style="Modern.Vertical.TScrollbar")
    canvas.configure(yscrollcommand=vbar.set)
    vbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)

    inner = tk.Frame(canvas, bg=theme["bg"])
    win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

    def _on_inner_cfg(_e=None):
        canvas.configure(scrollregion=canvas.bbox("all"))

    def _on_canvas_cfg(e):
        canvas.itemconfig(win_id, width=e.width)

    inner.bind("<Configure>", _on_inner_cfg)
    canvas.bind("<Configure>", _on_canvas_cfg)

    def _on_wheel(e):
        if e.num == 4:
            canvas.yview_scroll(-2, "units")
        elif e.num == 5:
            canvas.yview_scroll(2, "units")
        else:
            canvas.yview_scroll(int(-1 * (e.delta / 120)) * 2, "units")

    win.bind("<MouseWheel>", _on_wheel, add="+")
    win.bind("<Button-4>", _on_wheel, add="+")
    win.bind("<Button-5>", _on_wheel, add="+")

    def _cleanup(_e=None):
        if getattr(parent, "_shortcuts_dialog", None) is win:
            parent._shortcuts_dialog = None

    def _render_list(*_args):
        q = search_var.get().strip().lower()
        for child in inner.winfo_children():
            child.destroy()

        shown = 0
        for group_title, rows in KEYBOARD_SHORTCUT_GROUPS:
            matched = [
                (k, d) for (k, d) in rows
                if not q or q in k.lower() or q in d.lower() or q in group_title.lower()
            ]
            if not matched:
                continue
            shown += len(matched)

            card_border = tk.Frame(inner, bg=theme["card_border"], padx=1, pady=1)
            card_border.pack(fill="x", pady=(0, 10))
            card = tk.Frame(card_border, bg=theme["card"], padx=10, pady=8)
            card.pack(fill="x")

            tk.Label(
                card,
                text=group_title,
                bg=theme["card"],
                fg=theme["accent_hover"],
                font=(font_family, 10, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(0, 5))

            for idx, (key_txt, desc_txt) in enumerate(matched):
                row_f = tk.Frame(card, bg=theme["card"])
                row_f.pack(fill="x", pady=2)
                key_pill = tk.Label(
                    row_f,
                    text=key_txt,
                    bg=theme["pill_bg"],
                    fg=theme["fg"],
                    font=(font_family, 9, "bold"),
                    width=20,
                    anchor="w",
                    padx=6,
                    pady=2,
                )
                key_pill.pack(side="left", padx=(0, 10))
                tk.Label(
                    row_f,
                    text=desc_txt,
                    bg=theme["card"],
                    fg=theme["fg"],
                    font=(font_family, 9),
                    anchor="w",
                    justify="left",
                    wraplength=420,
                ).pack(side="left", fill="x", expand=True)

        if shown == 0:
            tk.Label(
                inner,
                text="No matching shortcuts found.",
                bg=theme["bg"],
                fg=theme["muted"],
                font=(font_family, 10),
                pady=20,
            ).pack()
        canvas.yview_moveto(0.0)

    search_var.trace_add("write", _render_list)
    _render_list()

    # Footer
    footer = tk.Frame(win, bg=theme["bg"], padx=14, pady=10)
    footer.pack(fill="x")
    ttk.Button(footer, text="Close", style="Modern.TButton", command=win.destroy).pack(side="right")

    win.bind("<Escape>", lambda _e: win.destroy())
    win.bind("<Destroy>", lambda e: _cleanup() if e.widget is win else None)
    search_entry.focus_set()
    return win
