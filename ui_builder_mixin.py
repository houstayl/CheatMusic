import platform
import re
import subprocess
import tkinter as tk
from tkinter import Canvas, ttk
from Note import Note
from ui_components import (
    UI_THEMES,
    _contrast_text_color,
    ToolTip,
    ModernSlider,
)


class UIBuilderMixin:
    """Toolbar, status/filter bar, canvas, menu bar, event bindings, and responsive layout."""

    def _build_toolbar(self):
        """Create the top toolbar cards, tool palette, mode/key selectors, and parameter sliders."""
        self.left_frame = ttk.Frame(self, style="Toolbar.TFrame")
        self.left_frame.pack(side="top", fill="x")
        row0 = ttk.Frame(self.left_frame, style="Toolbar.TFrame")
        row0.pack(side="top", fill="x", padx=8, pady=(6, 3))
        row1_tools = ttk.Frame(self.left_frame, style="Toolbar.TFrame")
        row1_tools.pack(side="top", fill="x", padx=8, pady=(0, 3))
        row2_params = ttk.Frame(self.left_frame, style="Toolbar.TFrame")
        row2_params.pack(side="top", fill="x", padx=8, pady=(0, 6))

        nav_card, nav_group = self._make_card(row0, "PAGE & ZOOM")
        tool_card, tool_group = self._make_card(row0, "MODE & KEY")
        display_card, display_group = self._make_card(row0, "DISPLAY")

        self._row0 = row0
        self._nav_card = nav_card
        self._tool_card = tool_card
        self._display_card = display_card
        self._compact_toolbar = None
        self._apply_toolbar_layout(compact=False)
        self.left_frame.bind("<Configure>", self._on_toolbar_configure)

        palette_card, palette_group = self._make_card(row1_tools, "TOOLS")
        palette_card.pack(side="left", fill="x", expand=True)

        params_card, params_group = self._make_card(row2_params, "DETECTION PARAMETERS")
        params_card.pack(side="left", fill="x", expand=True)
        self.params_group = params_group
        self.palette_group = palette_group

        self.page_indicator = tk.StringVar(value="Page: 0/0")
        self.zoom_indicator = tk.StringVar(value="100%")
        self.status_text = tk.StringVar(value="Ready — Open a PDF, JPG folder, .cmusic, or .pkl file")
        self.feature_info_text = tk.StringVar(value="No feature selected")
        self.cursor_coords_text = tk.StringVar(value="x: -, y: -")

        # Show selected feature pill badge + clickable visual tool palette
        self.selected_label_text = tk.StringVar()
        self.current_feature_type = "treble_clef"
        self.current_feature = None
        self.selected_label_text.set("Treble Clef")
        self.selected_label = tk.Label(
            palette_group,
            textvariable=self.selected_label_text,
            font=(self._ui_font_family, 9, "bold"),
            padx=8,
            pady=2,
            relief="flat",
            bd=0,
            anchor="center",
        )
        self._tool_palette_buttons = {}
        self._tool_palette_specs = [
            # 1. Clefs, staff lines, and barlines
            ("treble_clef", None, "Treble", "Treble Clef (T)"),
            ("bass_clef", None, "Bass", "Bass Clef (R)"),
            ("staff_line", None, "Staff", "Staff Line (S)"),
            ("barline", None, "Barline", "Barline (Y)"),
            None,
            # 2. Half/whole notes, then quarter notes
            ("note", "half", "Half", "Half Note (H)"),
            ("note", "whole", "Whole", "Whole Note (W)"),
            ("note", "quarter", "Quarter", "Quarter Note (Q)"),
            None,
            # 3. Accidentals
            ("double_sharp", None, "×", "Double Sharp (1)"),
            ("sharp", None, "♯", "Sharp (2)"),
            ("natural", None, "♮", "Natural (3)"),
            ("flat", None, "♭", "Flat (4)"),
            ("double_flat", None, "♭♭", "Double Flat (5)"),
            None,
            # 4. Key
            ("key", None, "Key", "Key Signature (K)"),
        ]

        # Setting how the features will be added to just the current page, all pages, or the current and next pages
        self.add_mode_label = ttk.Label(tool_group, text="Mode:", style="Card.TLabel")
        self.add_mode_combobox_values = ["This Page and Onward", "All pages", "This Page Only"]
        self.add_mode_combobox = ttk.Combobox(tool_group, state="readonly", values=self.add_mode_combobox_values, width=21, takefocus=0, style="Modern.TCombobox", postcommand=self.set_cursor)
        self.add_mode_combobox.current(0)
        self.add_mode_combobox.bind("<<ComboboxSelected>>", self.clear_combobox)

        self.allow_note_to_be_auto_extended = tk.BooleanVar(value=True)
        self.allow_note_to_be_auto_extended_check_button = ttk.Checkbutton(
            tool_group,
            text="Auto-extend notes",
            onvalue=True,
            offvalue=False,
            variable=self.allow_note_to_be_auto_extended,
            style="Modern.TCheckbutton",
            takefocus=0,
        )

        self.auto_detect_line_or_space = tk.BooleanVar(value=False)
        self.auto_detect_line_or_space_check_button = ttk.Checkbutton(
            tool_group,
            text="Auto detect if note is on line or space",
            onvalue=True,
            offvalue=False,
            variable=self.auto_detect_line_or_space,
            style="Modern.TCheckbutton",
            takefocus=0,
        )

        # Hover info tooltips for the Active Tool & Mode controls
        _mode_tooltip_text = (
            "Mode: Controls which pages template matching and menu actions apply to:\n"
            "• This Page and Onward (F9): Current page through the last page.\n"
            "• All pages (F11): Every page in the document.\n"
            "• This Page Only (F12): Only the current page.\n"
            "Tip: Hold Shift + click (or Shift + drag) at any time to manually add a single feature without template matching."
        )
        self._tool_tooltips = [
            ToolTip(
                self.selected_label,
                "Active Tool: Feature type added when clicking or dragging on the page "
                "(matches the colored border around the viewport).\n"
                "Shortcuts: T = treble clef, R = bass clef, Q/H/W = quarter/half/whole note, "
                "Y = barline, S = staff line, "
                "1–5 = accidentals (1 = double sharp, 2 = sharp, 3 = natural, 4 = flat, "
                "5 = double flat).\n"
                "Notes: Drag = template match; Click = smart auto-detect (quarter: flood-fill & split; "
                "half/whole: auto line/space); Shift+Click = simple 1-blob flood-fill (quarter: no size check; "
                "half/whole: 1 space flood-fill); Shift+Drag = manual box with no auto-extending."
            ),
            ToolTip(self.add_mode_label, _mode_tooltip_text),
            ToolTip(self.add_mode_combobox, _mode_tooltip_text),
            ToolTip(
                self.allow_note_to_be_auto_extended_check_button,
                "Auto-extend notes: Only affects template-matched notes. "
                "When checked, template-matched notes are automatically extended (auto-detecting note width)."
            ),
            ToolTip(
                self.auto_detect_line_or_space_check_button,
                "Auto detect if note is on line or space (off by default): When checked, "
                "automatically runs line/space detection after template matching or manually "
                "adding notes (and auto-extending), before calculating note letters."
            ),
        ]

        self.note_type = tk.StringVar()
        self.note_types = ["quarter", "half", "whole"]
        self.note_type.set(self.note_types[0])

        # Modern flat ttk sliders with live numeric value badges (takefocus=0)
        self.staff_line_error_scale = ModernSlider(params_group, from_=0, to=42, resolution=1, label="Staff error", unit=" px", initial=5)
        self.note_width_ratio_scale = ModernSlider(params_group, from_=50, to=200, resolution=5, label="Note width (upper)", unit="%", initial=105)
        self.note_width_ratio_lower_scale = ModernSlider(params_group, from_=50, to=200, resolution=5, label="Note width (lower)", unit="%", initial=50)
        self.threshold_scale = ModernSlider(params_group, from_=0, to=99, resolution=1, label="Threshold", unit="%", initial=80)
        self.blackness_scale = ModernSlider(params_group, from_=0, to=255, resolution=5, label="Blackness", unit="", command=self.on_blackness_scale_change, initial=210)
        self.erode_strength_scale = ModernSlider(params_group, from_=50, to=300, resolution=10, label="Erode strength", unit="%", command=self.on_erode_scale_change, initial=100)

        # Hover info tooltips for the scale bars
        self._scale_tooltips = []
        self._scale_tooltips.extend(self.staff_line_error_scale.bind_tooltip(
            ToolTip,
            "Staff error (px): Vertical search tolerance when detecting staff lines "
            "and calculating note letters on distorted/warped images. Increase if staff "
            "lines curve or tilt noticeably (default: 5 px). Only used in Calculate -> "
            "Calculate note letters for distorted image."
        ))
        self._scale_tooltips.extend(self.note_width_ratio_scale.bind_tooltip(
            ToolTip,
            "Note width % (upper): Starting upper bound for notehead width as a percentage of note height "
            "(default: 145%). When auto-extending with Note width %, sweeps from upper down to lower in 5% steps."
        ))
        self._scale_tooltips.extend(self.note_width_ratio_lower_scale.bind_tooltip(
            ToolTip,
            "Note width % (lower): Ending lower bound for notehead width as a percentage of note height "
            "(default: 105%). Auto-extending sweeps down from upper to lower in 5% decrements "
            "(use 50–105% for small notes)."
        ))
        self._scale_tooltips.extend(self.threshold_scale.bind_tooltip(
            ToolTip,
            "Threshold %: Template-matching similarity cutoff (0–99%, default: 80%). "
            "Lower values detect fainter matches but may add false positives; higher "
            "values require a closer match."
        ))
        self._scale_tooltips.extend(self.blackness_scale.bind_tooltip(
            ToolTip,
            "Blackness: Binary black/white cutoff (0–255, default: 210). Higher values "
            "treat lighter gray pixels as black ink; lower values keep only darker ink. "
            "Press CTRL-K to view black-and-white image and F5 to refresh."
        ))
        self._scale_tooltips.extend(self.erode_strength_scale.bind_tooltip(
            ToolTip,
            "Erode strength %: Morphological erode/dilate strength (50–300%, default: 100%) "
            "used to isolate staff lines, quarter notes, and barlines. Higher values remove "
            "thicker stems/lines; lower values preserve fainter details.\n"
            "Quick controls: Alt + Scroll adjusts erode strength while peeking at the "
            "intersection image; hold ` (backtick) anytime to peek at the intersection image."
        ))

        # Used for two-click diagonal staff line
        self.staff_line_diagonal_coordinates = []

        # Setting the key
        self.sharp_order = ['f', 'c', 'g', 'd', 'a', 'e', 'b']
        self.flat_order = ['b', 'e', 'a', 'd', 'g', 'c', 'f']
        self.key_type = tk.StringVar()
        self.key_values = ["None", "1 sharp", "2 sharps", "3 sharps", "4 sharps", "5 sharps", "6 sharps", "7 sharps", "1 flat", "2 flats", "3 flats", "4 flats", "5 flats", "6 flats", "7 flats"]
        self.key_type.set(self.key_values[0])
        self.key_label = ttk.Label(tool_group, text="Key:", style="Card.TLabel")
        self.key_combobox = ttk.Combobox(tool_group, state="readonly", textvariable=self.key_type, values=self.key_values, width=9, takefocus=0, style="Modern.TCombobox")
        self.key_combobox.bind("<<ComboboxSelected>>", self.clear_combobox)

        # Filtering what is displayed: staff line, (unused legacy implied line), bass, treble, barline, note, accidental, region border
        self.filter_list = []
        for i in range(8):
            self.filter_list.append(tk.IntVar())
            self.filter_list[i].set(1)
        self.filter_list[1].set(0)

        # Navigation & zoom controls
        self.prev_page_btn = ttk.Button(nav_group, text="‹", width=2, command=self.previous_image, style="Compact.TButton", takefocus=0)
        self.page_indicator_label = ttk.Label(nav_group, textvariable=self.page_indicator, width=10, anchor="center", style="Card.TLabel")
        self.next_page_btn = ttk.Button(nav_group, text="›", width=2, command=self.next_image, style="Compact.TButton", takefocus=0)

        self.zoom_out_btn = ttk.Button(nav_group, text="−", width=2, command=self.zoom_out, style="Compact.TButton", takefocus=0)
        self.zoom_reset_btn = ttk.Button(nav_group, textvariable=self.zoom_indicator, width=5, command=self.zoom_reset, style="Compact.TButton", takefocus=0)
        self.zoom_in_btn = ttk.Button(nav_group, text="+", width=2, command=self.zoom_in, style="Compact.TButton", takefocus=0)
        self.zoom_fit_btn = ttk.Button(nav_group, text="Fit", width=3, command=self.zoom_fit, style="Compact.TButton", takefocus=0)

        self.prev_page_btn.pack(side="left", padx=1)
        self.page_indicator_label.pack(side="left", padx=3)
        self.next_page_btn.pack(side="left", padx=(1, 8))
        ttk.Separator(nav_group, orient="vertical", style="Divider.TSeparator").pack(side="left", fill="y", padx=(0, 8), pady=2)
        self.zoom_out_btn.pack(side="left", padx=1)
        self.zoom_reset_btn.pack(side="left", padx=1)
        self.zoom_in_btn.pack(side="left", padx=1)
        self.zoom_fit_btn.pack(side="left", padx=(2, 0))

        # Display overlay toggles
        self.show_borders = tk.BooleanVar(value=False)
        self.show_crosshairs = tk.BooleanVar(value=False)
        self.show_eroded_quarter_patch = tk.BooleanVar(value=True)
        self.show_viterbi_curves = tk.BooleanVar(value=False)
        self.show_borders_checkbutton = ttk.Checkbutton(
            display_group,
            text="Borders (m)",
            onvalue=True,
            offvalue=False,
            variable=self.show_borders,
            command=self.draw_image_with_filters,
            style="Modern.TCheckbutton",
            takefocus=0,
        )
        self.show_crosshairs_checkbutton = ttk.Checkbutton(
            display_group,
            text="Crosshairs",
            onvalue=True,
            offvalue=False,
            variable=self.show_crosshairs,
            command=self.draw_image_with_filters,
            style="Modern.TCheckbutton",
            takefocus=0,
        )
        self.show_eroded_quarter_patch_checkbutton = ttk.Checkbutton(
            display_group,
            text="Eroded preview",
            onvalue=True,
            offvalue=False,
            variable=self.show_eroded_quarter_patch,
            command=self._clear_accidental_preview,
            style="Modern.TCheckbutton",
            takefocus=0,
        )
        ToolTip(
            self.show_eroded_quarter_patch_checkbutton,
            "Toggle the live eroded intersection image patch shown under the cursor "
            "when hovering with the Quarter Note tool."
        )

        # Build clickable visual tool palette pills
        self._build_tool_palette(palette_group)

        # Advanced scales collapse toggle (Note width %, Staff error, Threshold, Blackness hidden by default)
        self.show_advanced_scales = tk.BooleanVar(value=False)
        self.advanced_scales_btn = ttk.Button(
            params_group,
            text="Advanced ▸",
            command=self._toggle_advanced_scales,
            style="Compact.TButton",
            takefocus=0,
        )
        ToolTip(
            self.advanced_scales_btn,
            "Show or hide rarely used scales: Note width %, Staff error (px), Threshold %, and Blackness."
        )

        self.add_mode_label.pack(side="left", padx=(0, 3))
        self.add_mode_combobox.pack(side="left", padx=(0, 8))
        self.key_label.pack(side="left", padx=(0, 3))
        self.key_combobox.pack(side="left", padx=(0, 8))
        self.allow_note_to_be_auto_extended_check_button.pack(side="left", padx=(0, 8))
        self.auto_detect_line_or_space_check_button.pack(side="left", padx=(0, 2))
        self.show_borders_checkbutton.pack(side="left", padx=(0, 8))
        self.show_crosshairs_checkbutton.pack(side="left", padx=(0, 8))
        self.show_eroded_quarter_patch_checkbutton.pack(side="left", padx=(0, 2))

        self._update_advanced_scales_visibility()

    def _build_status_and_filter_banner(self):
        """Create the bottom status bar and active filter / error navigation banner."""
        self.status_bar_border = tk.Frame(self, height=1)
        self.status_bar_border.pack(side="bottom", fill="x")
        self.status_bar = ttk.Frame(self, style="Status.TFrame", padding=(8, 4))
        self.status_bar.pack(side="bottom", fill="x")
        ttk.Label(self.status_bar, textvariable=self.status_text, anchor="w", style="Status.TLabel").pack(side="left", padx=(0, 8))
        self.cursor_coords_pill = ttk.Label(self.status_bar, textvariable=self.cursor_coords_text, anchor="center", width=15, style="StatusPill.TLabel")
        self.cursor_coords_pill.pack(side="right", padx=(6, 0))
        self.feature_info_pill = ttk.Label(self.status_bar, textvariable=self.feature_info_text, anchor="e", style="StatusPill.TLabel")
        self.feature_info_pill.pack(side="right", padx=(8, 0))

        # Active filter banner & error navigator (packed directly above canvas when a filter is active)
        self._error_filter_types = ("chord_errors", "chord_errors_improved", "accidental_errors", "tie_errors")
        self._filter_display_names = {
            "a": "Notes: A",
            "b": "Notes: B",
            "c": "Notes: C",
            "d": "Notes: D",
            "e": "Notes: E",
            "f": "Notes: F",
            "g": "Notes: G",
            "on_line": "Notes on Line",
            "not_on_line": "Notes on Space",
            "undetermined": "Undetermined Line/Space",
            "chord_errors": "Chord Letter Errors",
            "chord_errors_improved": "Chord Letter Errors (Improved)",
            "accidental_errors": "Accidental Errors",
            "tie_errors": "Tie Errors",
        }
        self._filter_error_pages_cache = None
        self._current_error_clusters = []
        self._error_nav_index = -1
        self._last_active_filter_type = "none"
        self._error_focus_rect_id = None
        self._error_focus_bounds = None

        self.filter_banner = tk.Frame(self, bd=0, relief="flat", bg="#FFF3CD")
        self.filter_banner_text = tk.StringVar(value="")
        self.filter_banner_label = tk.Label(
            self.filter_banner,
            textvariable=self.filter_banner_text,
            bg="#FFF3CD",
            fg="#664D03",
            font=(self._ui_font_family, 9, "bold"),
            anchor="w",
        )
        self.filter_banner_label.pack(side="left", padx=(10, 8), pady=4)

        self.filter_banner_btns = tk.Frame(self.filter_banner, bg="#FFF3CD")
        self.filter_banner_btns.pack(side="right", padx=8, pady=3)
        self.prev_error_btn = ttk.Button(
            self.filter_banner_btns,
            text="◂ Prev Error",
            command=lambda: self.navigate_error(-1),
            style="Compact.TButton",
            takefocus=0,
        )
        self.next_error_btn = ttk.Button(
            self.filter_banner_btns,
            text="Next Error ▸",
            command=lambda: self.navigate_error(1),
            style="Compact.TButton",
            takefocus=0,
        )
        self.clear_filter_btn = ttk.Button(
            self.filter_banner_btns,
            text="Show All (Esc)",
            command=self.clear_note_filter,
            style="Compact.TButton",
            takefocus=0,
        )
        self.prev_error_btn.pack(side="left", padx=2)
        self.next_error_btn.pack(side="left", padx=2)
        self.clear_filter_btn.pack(side="left", padx=(6, 0))
        ToolTip(self.prev_error_btn, "Center canvas on the previous flagged error (wraps across pages with errors).")
        ToolTip(self.next_error_btn, "Center canvas on the next flagged error (wraps across pages with errors).")
        ToolTip(self.clear_filter_btn, "Clear the active filter and show all notes again (shortcut: Esc when nothing is selected).")

    def _build_canvas(self):
        """Create the scrollable image canvas with active-tool colored border."""
        init_feature_color = self.get_feature_color(self.current_feature_type)
        self.canvas = Canvas(
            self,
            bg=UI_THEMES["dark"]["canvas_bg"],
            highlightthickness=3,
            highlightbackground=init_feature_color,
            highlightcolor=init_feature_color,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self.vbar = ttk.Scrollbar(self.canvas, orient=tk.VERTICAL, command=self.canvas.yview, style="Modern.Vertical.TScrollbar")
        self.vbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.hbar = ttk.Scrollbar(self.canvas, orient=tk.HORIZONTAL, command=self.canvas.xview, style="Modern.Horizontal.TScrollbar")
        self.hbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.config(yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set)

    def _bind_events(self):
        """Attach all mouse, scroll, zoom, peek, and keyboard bindings."""
        self.canvas.bind("<ButtonPress-1>", self.on_button_press)
        self.canvas.bind("<Shift-ButtonPress-1>", self.on_shift_button_press)
        self.canvas.bind("<Control-ButtonPress-1>", self.on_control_button_press)
        self.canvas.bind("<Control-Shift-ButtonPress-1>", self.on_control_shift_button_press)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<Shift-B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_button_release)
        self.canvas.bind("<Shift-ButtonRelease-1>", self.on_button_release)
        self.canvas.bind("<Motion>", self.on_mouse_move)
        self.canvas.bind("<Leave>", self._on_canvas_leave)
        self.canvas.bind("<MouseWheel>", self.scroll_vertical)
        self.canvas.bind("<Control-MouseWheel>", self.on_ctrl_mousewheel)
        self.canvas.bind("<Alt-MouseWheel>", self.on_alt_mousewheel)

        # Scrolling and zooming on Linux
        self.canvas.bind("<Button-4>", self.scroll_vertical)
        self.canvas.bind("<Button-5>", self.scroll_vertical)
        self.canvas.bind("<Shift-Button-4>", self.scroll_horizontal)
        self.canvas.bind("<Shift-Button-5>", self.scroll_horizontal)
        self.canvas.bind("<Control-Button-4>", self.on_ctrl_mousewheel)
        self.canvas.bind("<Control-Button-5>", self.on_ctrl_mousewheel)
        self.canvas.bind("<Alt-Button-4>", self.on_alt_mousewheel)
        self.canvas.bind("<Alt-Button-5>", self.on_alt_mousewheel)
        self.bind("<KeyRelease-Alt_L>", self.on_alt_release)
        self.bind("<KeyRelease-Alt_R>", self.on_alt_release)
        self.bind("<KeyPress-grave>", self.on_grave_press)
        self.bind("<KeyRelease-grave>", self.on_grave_release)
        self.bind("<KeyPress-z>", self.on_magnifier_key_press)
        self.bind("<KeyPress-Z>", self.on_magnifier_key_press)

        # Middle-click drag panning & right-click delete
        self.canvas.bind("<ButtonPress-2>", self.on_pan_start)
        self.canvas.bind("<B2-Motion>", self.on_pan_move)
        self.canvas.bind("<Shift-MouseWheel>", self.scroll_horizontal)
        self.canvas.bind("<ButtonPress-3>", self.on_right_click)
        self.canvas.bind("<B3-Motion>", self.on_right_click_drag)
        self.canvas.bind("<ButtonRelease-3>", self.on_right_click_release)

        # Page switching / feature nudging / splice markers
        self.bind("<Left>", self.left_key_press)
        self.bind("<Right>", self.right_key_press)
        self.bind("<Up>", self.up_key_press)
        self.bind("<Down>", self.down_key_press)
        self.bind("<Shift-Left>", self.shift_left_key_press)
        self.bind("<Shift-Right>", self.shift_right_key_press)
        self.bind("<Shift-Up>", self.shift_up_key_press)
        self.bind("<Shift-Down>", self.shift_down_key_press)
        self.bind("<Control-Left>", self.ctrl_left_key_press)
        self.bind("<Control-Right>", self.ctrl_right_key_press)
        self.bind("<Control-Up>", self.ctrl_up_key_press)
        self.bind("<Control-Down>", self.ctrl_down_key_press)
        self.bind("<Alt-Left>", self.alt_left_key_press)
        self.bind("<Alt-Right>", self.alt_right_key_press)
        self.bind("<Alt-Up>", self.alt_up_key_press)
        self.bind("<Alt-Down>", self.alt_down_key_press)
        self.bind("<Alt-b>", self.on_alt_b_press)
        self.bind("<Alt-B>", self.on_alt_b_press)
        self.bind("<Alt-e>", self.on_alt_e_press)
        self.bind("<Alt-E>", self.on_alt_e_press)

        # Filtering which letters to show
        for ch, handler in (
            ("a", self.ctrl_a_key_press),
            ("b", self.ctrl_b_key_press),
            ("c", self.ctrl_c_key_press),
            ("d", self.ctrl_d_key_press),
            ("e", self.ctrl_e_key_press),
            ("f", self.ctrl_f_key_press),
            ("g", self.ctrl_g_key_press),
        ):
            self.bind(f"<Control-{ch}>", handler)
            self.bind(f"<Control-{ch.upper()}>", handler)

        # Filtering which features to show
        for ch, handler in (
            ("r", self.ctrl_r_key_press),
            ("t", self.ctrl_t_key_press),
            ("y", self.ctrl_y_key_press),
            ("s", self.ctrl_s_key_press),
            ("n", self.ctrl_n_key_press),
        ):
            self.bind(f"<Control-{ch}>", handler)
            self.bind(f"<Control-{ch.upper()}>", handler)
        self.bind("<Control-Key-1>", self.ctrl_1_key_press)
        self.bind("<Control-Key-2>", self.ctrl_2_key_press)
        self.bind("<Control-Key-3>", self.ctrl_3_key_press)
        self.bind("<Control-Key-4>", self.ctrl_4_key_press)
        self.bind("<Control-Key-5>", self.ctrl_5_key_press)

        # Filtering which images to show
        for ch, handler in (
            ("h", self.ctrl_h_key_press),
            ("j", self.ctrl_j_key_press),
            ("k", self.ctrl_k_key_press),
            ("l", self.ctrl_l_key_press),
        ):
            self.bind(f"<Control-{ch}>", handler)
            self.bind(f"<Control-{ch.upper()}>", handler)
        self.bind("<Control-semicolon>", self.ctrl_semi_colon_key_press)
        self.bind("<Control-apostrophe>", self.ctrl_single_quote_key_press)

        self.bind("<Control-Key-0>", self.ctrl_zero_key_press)
        self.bind("<Control-Key-9>", self.ctrl_nine_key_press)
        self.bind("<Control-Key-8>", self.ctrl_eight_key_press)
        self.bind("<Control-z>", self.undo)
        self.bind("<Control-Z>", self.redo)
        self.bind("<Control-Shift-Z>", self.redo)
        self.bind("<Control-Shift-z>", self.redo)
        self.bind("<Escape>", self.on_escape)
        self.bind("<Delete>", self.on_delete_key_press)

        self.bind("<Key>", self.keypress)
        self.bind("<F1>", self.on_f1_press)
        self.bind("<F2>", self.on_f2_press)
        self.bind("<F3>", self.on_f3_press)
        self.bind("<F4>", self.on_f4_press)
        self.bind("<F5>", self.on_f5_press)
        self.bind("<F6>", self.on_f6_press)
        self.bind("<F7>", self.on_f7_press)
        self.bind("<F9>", self.on_f9_press)
        self.bind("<F11>", self.on_f11_press)
        self.bind("<F12>", self.on_f12_press)
        self.bind("<Control-p>", self.take_screenshot)
        self.bind("<Control-P>", self.take_screenshot)

    def _build_menus(self):
        """Create the 9 workflow-ordered top menus."""
        self._monitors_cache = None
        self.bind_class("Menu", "<Map>", self._clamp_menu_to_monitor, add="+")
        self.menu = tk.Menu(self)
        self.config(menu=self.menu)

        # 1. File menu
        file_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="File", menu=file_menu)
        import_sub_menu = tk.Menu(file_menu, tearoff=0)
        import_sub_menu.add_command(label="Open PDF", command=self.open_pdf)
        import_sub_menu.add_command(label="Open folder of JPGs", command=self.open_jpg)
        file_menu.add_cascade(label="Open Images", menu=import_sub_menu)
        file_menu.add_command(label="Open Annotations (.cmusic / .pkl)", command=self.load_annotations)
        file_menu.add_separator()

        file_menu.add_command(label="Save Annotations (.cmusic)", command=self.save_cmusic)
        file_menu.add_command(
            label="Split Annotations using Alt-b and Alt-e",
            command=self.split_annotations_from_splice_ranges,
        )
        file_menu.add_command(label="Delete Current Page", command=self.delete_current_page)

        save_pdf_sub_menu = tk.Menu(file_menu, tearoff=0)
        save_pdf_sub_menu.add_command(label="Save PDF", command=self.save_pdf)
        save_pdf_sub_menu.add_command(label="Save PDF with cover page", command=self.save_pdf_with_cover_page)
        save_pdf_sub_menu.add_separator()
        save_pdf_sub_menu.add_command(label="Save as JPG", command=self.save_jpg)
        save_pdf_sub_menu.add_command(label="Save split JPG (4 sets of staff lines)", command=self.save_jpg_split_up)
        save_pdf_sub_menu.add_command(label="Save split JPG (2 sets of staff lines)", command=self.save_jpg_split_up_single)
        save_pdf_sub_menu.add_command(label="Save split JPG by region", command=self.save_jpg_split_up_by_region)
        save_pdf_sub_menu.add_command(label="Save split JPG by region (slices > 20% width)", command=self.save_jpg_split_up_by_region_fifths)
        save_pdf_sub_menu.add_separator()
        save_pdf_sub_menu.add_command(label="Save screenshot of current view (Ctrl+P)", command=self.take_screenshot)
        save_pdf_sub_menu.add_command(label="Save screenshot to 2nd region border (Shift+P)", command=self.take_first_grand_staff_screenshot)
        file_menu.add_cascade(label="Export", menu=save_pdf_sub_menu)
        file_menu.add_separator()

        batch_operations_sub_menu = tk.Menu(file_menu, tearoff=0)
        batch_operations_sub_menu.add_command(label="Convert .pkl folder to .cmusic", command=self.batch_convert_pkl_to_cmusic)
        batch_operations_sub_menu.add_separator()
        batch_operations_sub_menu.add_command(label="Open .cmusic/.pkl, save PDF", command=self.batch_save_pdf)
        batch_operations_sub_menu.add_command(label="Open .cmusic/.pkl, save JPG", command=self.batch_save_jpg)
        batch_operations_sub_menu.add_command(label="Open .cmusic/.pkl, save split JPG", command=self.batch_save_jpg_split_up)
        file_menu.add_cascade(label="Batch Operations", menu=batch_operations_sub_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_closing)

        # 2. Edit menu (Undo/Redo, Edit Selected Feature, Image Tools)
        edit_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Edit", menu=edit_menu)
        edit_menu.add_command(label="Undo (Ctrl+Z)", command=self.undo)
        edit_menu.add_command(label="Redo (Ctrl+Shift+Z)", command=self.redo)
        edit_menu.add_separator()

        self.edit_feature_menu = tk.Menu(edit_menu, tearoff=0, postcommand=self._update_edit_feature_menu_state)
        extend_border_menu = tk.Menu(self.edit_feature_menu, tearoff=0)
        extend_border_menu.add_command(label="Extend Left 1 px (Left)", command=lambda: self._nudge_feature(dx_tl=-1))
        extend_border_menu.add_command(label="Extend Right 1 px (Right)", command=lambda: self._nudge_feature(dx_br=1))
        extend_border_menu.add_command(label="Extend Up 1 px (Up)", command=lambda: self._nudge_feature(dy_tl=-1))
        extend_border_menu.add_command(label="Extend Down 1 px (Down)", command=lambda: self._nudge_feature(dy_br=1))
        extend_border_menu.add_separator()
        extend_border_menu.add_command(label="Extend Left 5 px (Alt+Left)", command=lambda: self._nudge_feature(dx_tl=-5))
        extend_border_menu.add_command(label="Extend Right 5 px (Alt+Right)", command=lambda: self._nudge_feature(dx_br=5))
        extend_border_menu.add_command(label="Extend Up 5 px (Alt+Up)", command=lambda: self._nudge_feature(dy_tl=-5))
        extend_border_menu.add_command(label="Extend Down 5 px (Alt+Down)", command=lambda: self._nudge_feature(dy_br=5))
        extend_border_menu.add_separator()
        extend_border_menu.add_command(label="Expand Left & Right 1 px (\\)", command=lambda: self._expand_current_feature_horizontal(1))
        extend_border_menu.add_command(label="Expand Left & Right 5 px (|)", command=lambda: self._expand_current_feature_horizontal(5))
        self.edit_feature_menu.add_cascade(label="Extend Border", menu=extend_border_menu)

        shrink_border_menu = tk.Menu(self.edit_feature_menu, tearoff=0)
        shrink_border_menu.add_command(label="Shrink Left Edge Inward (Shift+Right)", command=lambda: self._nudge_feature(dx_tl=1))
        shrink_border_menu.add_command(label="Shrink Right Edge Inward (Shift+Left)", command=lambda: self._nudge_feature(dx_br=-1))
        shrink_border_menu.add_command(label="Shrink Top Edge Inward (Shift+Down)", command=lambda: self._nudge_feature(dy_tl=1))
        shrink_border_menu.add_command(label="Shrink Bottom Edge Inward (Shift+Up)", command=lambda: self._nudge_feature(dy_br=-1))
        self.edit_feature_menu.add_cascade(label="Shrink Border", menu=shrink_border_menu)

        move_center_menu = tk.Menu(self.edit_feature_menu, tearoff=0)
        move_center_menu.add_command(label="Move Center Left (Ctrl+Left)", command=lambda: self._nudge_feature_center(-1, 0))
        move_center_menu.add_command(label="Move Center Right (Ctrl+Right)", command=lambda: self._nudge_feature_center(1, 0))
        move_center_menu.add_command(label="Move Center Up (Ctrl+Up)", command=lambda: self._nudge_feature_center(0, -1))
        move_center_menu.add_command(label="Move Center Down (Ctrl+Down)", command=lambda: self._nudge_feature_center(0, 1))
        self.edit_feature_menu.add_cascade(label="Move Center", menu=move_center_menu)

        self.edit_feature_menu.add_separator()
        set_letter_menu = tk.Menu(self.edit_feature_menu, tearoff=0)
        for let in ('A', 'B', 'C', 'D', 'E', 'F', 'G'):
            set_letter_menu.add_command(label=f"{let} ({let})", command=lambda l=let: self._set_current_feature_letter(l))
        self.edit_feature_menu.add_cascade(label="Set Letter (Notes & Accidentals)", menu=set_letter_menu)

        set_accidental_menu = tk.Menu(self.edit_feature_menu, tearoff=0)
        set_accidental_menu.add_command(label="Double Sharp (1)", command=lambda: self._set_current_feature_accidental("DOUBLE_SHARP"))
        set_accidental_menu.add_command(label="Sharp (2)", command=lambda: self._set_current_feature_accidental("SHARP"))
        set_accidental_menu.add_command(label="Natural (3)", command=lambda: self._set_current_feature_accidental("NATURAL"))
        set_accidental_menu.add_command(label="Flat (4)", command=lambda: self._set_current_feature_accidental("FLAT"))
        set_accidental_menu.add_command(label="Double Flat (5)", command=lambda: self._set_current_feature_accidental("DOUBLE_FLAT"))
        set_accidental_menu.add_command(label="None / Clear (6)", command=lambda: self._set_current_feature_accidental(""))
        self.edit_feature_menu.add_cascade(label="Set Accidental (Notes)", menu=set_accidental_menu)
        self.edit_feature_menu.add_command(label="Fill Holes in Quarter Note (V)", command=self.fill_holes_in_selected_quarter_note)

        self.edit_feature_menu.add_separator()
        self.edit_feature_menu.add_command(label="Delete Feature (Del)", command=self._delete_current_feature)
        edit_menu.add_cascade(label="Edit Selected Feature", menu=self.edit_feature_menu)

        edit_menu.add_separator()
        image_tools_sub_menu = tk.Menu(edit_menu, tearoff=0)
        image_tools_sub_menu.add_command(label="Regenerate images (F5)", command=self.regenerate_images)
        image_tools_sub_menu.add_command(label="Open current image in default .jpg editor (F6)", command=self.open_paint)
        image_tools_sub_menu.add_separator()
        image_tools_sub_menu.add_command(label="Reduce pixels by half (for very high-res PDFs)", command=self.reduce_image_size)
        edit_menu.add_cascade(label="Image Tools", menu=image_tools_sub_menu)

        # 3. View menu (purely display & review)
        view_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="Zoom In (i)", command=self.zoom_in)
        view_menu.add_command(label="Zoom Out (o)", command=self.zoom_out)
        view_menu.add_separator()

        self.eye_comfort_mode = tk.StringVar()
        self.eye_comfort_mode_values = ["none", '1', '2']
        self.eye_comfort_mode.set(self.eye_comfort_mode_values[2])
        eye_comfort_mode_sub_menu = tk.Menu(view_menu, tearoff=0)
        eye_comfort_mode_sub_menu.add_radiobutton(label="None", variable=self.eye_comfort_mode, value=self.eye_comfort_mode_values[0], command=self.draw_image_with_filters)
        eye_comfort_mode_sub_menu.add_radiobutton(label="Eye comfort mode 1", variable=self.eye_comfort_mode, value=self.eye_comfort_mode_values[1], command=self.draw_image_with_filters)
        eye_comfort_mode_sub_menu.add_radiobutton(label="Eye comfort mode 2", variable=self.eye_comfort_mode, value=self.eye_comfort_mode_values[2], command=self.draw_image_with_filters)
        view_menu.add_cascade(label="Eye Comfort Mode", menu=eye_comfort_mode_sub_menu)

        ui_theme_sub_menu = tk.Menu(view_menu, tearoff=0)
        ui_theme_sub_menu.add_radiobutton(label="Dark Theme", variable=self.ui_theme_var, value="dark", command=lambda: (self._apply_ui_theme("dark"), self.save_user_settings()))
        ui_theme_sub_menu.add_radiobutton(label="Light Theme", variable=self.ui_theme_var, value="light", command=lambda: (self._apply_ui_theme("light"), self.save_user_settings()))
        view_menu.add_cascade(label="UI Theme", menu=ui_theme_sub_menu)

        view_menu.add_checkbutton(
            label="Show advanced scales",
            variable=self.show_advanced_scales,
            command=self._update_advanced_scales_visibility,
        )
        view_menu.add_checkbutton(
            label="Show eroded patch on quarter-note hover",
            variable=self.show_eroded_quarter_patch,
            command=self._clear_accidental_preview,
        )
        self.hide_identified_features = tk.BooleanVar(value=False)
        view_menu.add_checkbutton(
            label="Hide identified features (find missing)",
            variable=self.hide_identified_features,
            command=self.draw_image_with_filters,
        )
        view_menu.add_separator()

        colors_sub_menu = tk.Menu(view_menu, tearoff=0)
        colors_sub_menu.add_command(label="Customize Note Colors...", command=self.open_color_editor_dialog)
        colors_sub_menu.add_command(label="Set to default colors", command=self.set_default_colors)
        colors_sub_menu.add_separator()
        colors_sub_menu.add_command(label="Open colors.txt", command=self.open_colors_text_file)
        colors_sub_menu.add_command(label="Read in colors from colors.txt", command=self.get_colors_from_text_file)
        colors_sub_menu.add_separator()
        colors_sub_menu.add_command(label="Shift colors up 1 letter (A becomes B)", command=lambda: self.shift_note_and_accidental_colors(1))
        colors_sub_menu.add_command(label="Shift colors down 1 letter (A becomes G)", command=lambda: self.shift_note_and_accidental_colors(-1))
        view_menu.add_cascade(label="Colors", menu=colors_sub_menu)
        view_menu.add_separator()

        self.view_mode = tk.StringVar()
        self.view_mode_values = ["color", "erode", "bw", "horizontal", "vertical", "only_vertical_erode"]
        self.view_mode.set(self.view_mode_values[0])
        view_mode_sub_menu = tk.Menu(view_menu, tearoff=0)
        view_mode_sub_menu.add_radiobutton(label="Color image (CTRL H)", variable=self.view_mode, value=self.view_mode_values[0], command=self.draw_image_with_filters)
        view_mode_sub_menu.add_radiobutton(label="Eroded intersection image (CTRL J)", variable=self.view_mode, value=self.view_mode_values[1], command=self.draw_image_with_filters)
        view_mode_sub_menu.add_radiobutton(label="Black and white image (CTRL K)", variable=self.view_mode, value=self.view_mode_values[2], command=self.draw_image_with_filters)
        view_mode_sub_menu.add_radiobutton(label="Horizontal image (CTRL L)", variable=self.view_mode, value=self.view_mode_values[3], command=self.draw_image_with_filters)
        view_mode_sub_menu.add_radiobutton(label="Vertical image (CTRL ;)", variable=self.view_mode, value=self.view_mode_values[4], command=self.draw_image_with_filters)
        view_mode_sub_menu.add_radiobutton(label="Only vertically eroded image (CTRL ')", variable=self.view_mode, value=self.view_mode_values[5], command=self.draw_image_with_filters)
        view_menu.add_cascade(label="Select Image to View", menu=view_mode_sub_menu)

        select_features_to_view_sub_menu = tk.Menu(view_menu, tearoff=0)
        select_features_to_view_sub_menu.add_checkbutton(label="Staff Lines (CTRL S)", onvalue=1, offvalue=0, variable=self.filter_list[0], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Bass Clefs (CTRL R)", onvalue=1, offvalue=0, variable=self.filter_list[2], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Treble Clefs (CTRL T)", onvalue=1, offvalue=0, variable=self.filter_list[3], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Barlines (CTRL Y)", onvalue=1, offvalue=0, variable=self.filter_list[4], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Notes (CTRL N)", onvalue=1, offvalue=0, variable=self.filter_list[5], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Accidentals (CTRL 1)", onvalue=1, offvalue=0, variable=self.filter_list[6], command=self.set_filter)
        select_features_to_view_sub_menu.add_checkbutton(label="Region Borders", onvalue=1, offvalue=0, variable=self.filter_list[7], command=self.set_filter)
        select_features_to_view_sub_menu.add_separator()
        select_features_to_view_sub_menu.add_checkbutton(
            label="Viterbi Staff Curves (Top & Bottom)",
            onvalue=True,
            offvalue=False,
            variable=self.show_viterbi_curves,
            command=self.draw_image_with_filters,
        )
        view_menu.add_cascade(label="Show / Hide Features", menu=select_features_to_view_sub_menu)
        view_menu.add_separator()

        self.only_show_this_note_type = tk.StringVar()
        self.only_show_this_note_type.set("none")
        select_color_to_view_sub_menu = tk.Menu(view_menu, tearoff=0)
        select_color_to_view_sub_menu.add_radiobutton(label="None (Show All)", variable=self.only_show_this_note_type, value='none', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_separator()
        for let in ('a', 'b', 'c', 'd', 'e', 'f', 'g'):
            select_color_to_view_sub_menu.add_radiobutton(label=f"{let.upper()} (CTRL {let})", variable=self.only_show_this_note_type, value=let, command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_separator()
        select_color_to_view_sub_menu.add_radiobutton(label="Notes on line", variable=self.only_show_this_note_type, value='on_line', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_radiobutton(label="Notes on space", variable=self.only_show_this_note_type, value='not_on_line', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_radiobutton(label="Undetermined line/space", variable=self.only_show_this_note_type, value='undetermined', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_separator()
        select_color_to_view_sub_menu.add_radiobutton(label="Detect chord letter errors", variable=self.only_show_this_note_type, value='chord_errors', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_radiobutton(label="Detect chord letter errors improved (CTRL 9)", variable=self.only_show_this_note_type, value='chord_errors_improved', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_radiobutton(label="Detect accidentals errors (CTRL 0)", variable=self.only_show_this_note_type, value='accidental_errors', command=self.draw_image_with_filters)
        select_color_to_view_sub_menu.add_radiobutton(label="Detect tie errors (CTRL 8)", variable=self.only_show_this_note_type, value='tie_errors', command=self.draw_image_with_filters)
        view_menu.add_cascade(label="Filter / Error Review", menu=select_color_to_view_sub_menu)

        # 4. Staves & Bars menu
        self.interpret_treble_as_alto = tk.BooleanVar(value=False)
        self.interpret_bass_as_tenor = tk.BooleanVar(value=False)
        self.auto_generate_staff_and_barlines_on_clef = tk.BooleanVar(value=True)
        self.treble_clef_margin = tk.BooleanVar(value=True)
        self.correct_staff_line_angles = tk.BooleanVar(value=False)
        staves_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Staves & Bars", menu=staves_menu)
        staves_menu.add_command(label="Generate staff lines — Primary (F1) (overwrites existing)", command=lambda: self.generate_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(override=True))
        staves_menu.add_command(label="Generate staff lines — Secondary (overwrites existing)", command=self.generate_staff_lines_diagonal_by_traversing_vertical_line)
        staves_menu.add_command(label="Generate barlines (preserves existing)", command=self.get_barlines)
        staves_menu.add_separator()
        staves_menu.add_command(label="Diagonal Staff Line tool (2 clicks)", command=lambda: self.set_feature_type("staff_line_diagonal"))
        staves_menu.add_separator()
        staves_menu.add_checkbutton(label="Auto-generate staves & barlines on clef match", variable=self.auto_generate_staff_and_barlines_on_clef)
        staves_menu.add_checkbutton(label="Correct contrary staff line angles", variable=self.correct_staff_line_angles)
        staves_menu.add_checkbutton(label="Add 20 pixel margin for treble clefs", variable=self.treble_clef_margin)
        staves_menu.add_separator()
        staves_menu.add_checkbutton(label="Interpret treble clef as alto clef", variable=self.interpret_treble_as_alto, command=self._sync_clef_interpretation)
        staves_menu.add_checkbutton(label="Interpret bass clef as tenor clef", variable=self.interpret_bass_as_tenor, command=self._sync_clef_interpretation)

        # 5. Notes menu
        self.auto_handle_half_quarter_overlap = tk.BooleanVar(value=True)
        self.use_note_width_pct_on_template_match = tk.BooleanVar(value=False)
        note_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Notes", menu=note_menu)

        note_menu.add_command(
            label="Standard sequence (Extend → Overlap → Remove → Letters)",
            command=lambda: self.standard_auto_extending_sequence(detect_line_or_space=False),
        )
        note_menu.add_separator()

        note_menu.add_command(label="Auto-extend notes (auto detect note width)", command=self.auto_extend_notes_auto)
        note_menu.add_command(label="Auto-extend notes using Note width % (F2)", command=self.auto_extend_notes)
        note_menu.add_checkbutton(
            label="Use Note width % after template match",
            variable=self.use_note_width_pct_on_template_match,
        )
        note_menu.add_command(label="Handle half/whole & quarter note overlap (F7)", command=self.handle_half_and_quarter_note_overlap)
        note_menu.add_checkbutton(
            label="Auto-handle half/quarter overlap when adding notes",
            variable=self.auto_handle_half_quarter_overlap,
        )
        note_menu.add_command(label="Remove unautosnapped notes", command=self.remove_unautosnapped_notes)
        note_menu.add_separator()

        non_computer_generated_sub_menu = tk.Menu(note_menu, tearoff=0)
        non_computer_generated_sub_menu.add_command(
            label="Standard sequence — Scanned (+ Detect line/space)",
            command=lambda: self.standard_auto_extending_sequence(detect_line_or_space=True),
        )
        non_computer_generated_sub_menu.add_separator()
        non_computer_generated_sub_menu.add_command(label="Fill in white spots", command=self.fill_in_white_spots_for_quarter_notes)
        non_computer_generated_sub_menu.add_command(label="Fill holes in identified quarter notes", command=self.fill_holes_in_page_quarter_notes)
        non_computer_generated_sub_menu.add_command(label="Fill holes in selected quarter note (V)", command=self.fill_holes_in_selected_quarter_note)
        non_computer_generated_sub_menu.add_separator()
        non_computer_generated_sub_menu.add_command(label="Draw on unautosnapped half/whole notes", command=self.draw_unautosnapped_half_notes_all_pages)
        non_computer_generated_sub_menu.add_separator()
        non_computer_generated_sub_menu.add_command(label="Detect line or space (Auto — no erode scale)", command=self.determine_if_notes_are_on_line_auto)
        non_computer_generated_sub_menu.add_command(label="Detect line or space (using Erode strength % scale)", command=self.determine_if_notes_are_on_line)
        note_menu.add_cascade(label="Scanned / Non-CG Images", menu=non_computer_generated_sub_menu)

        extend_notes_sub_menu = tk.Menu(note_menu, tearoff=0)
        extend_notes_sub_menu.add_command(label="Extend notes in all directions", command=self.extend_notes_all_directions)
        extend_notes_sub_menu.add_separator()
        extend_notes_sub_menu.add_command(label="Extend notes up", command=lambda: self.extend_notes(1, 0, 0, 0))
        extend_notes_sub_menu.add_command(label="Extend notes down", command=lambda: self.extend_notes(0, 1, 0, 0))
        extend_notes_sub_menu.add_separator()
        extend_notes_sub_menu.add_command(label="Extend notes left", command=lambda: self.extend_notes(0, 0, 1, 0))
        extend_notes_sub_menu.add_command(label="Extend notes right", command=lambda: self.extend_notes(0, 0, 0, 1))
        note_menu.add_cascade(label="Adjust Note Borders (1 px)", menu=extend_notes_sub_menu)

        # 6. Accidentals & Key menu
        acc_key_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Accidentals & Key", menu=acc_key_menu)

        review_acc_sub_menu = tk.Menu(acc_key_menu, tearoff=0)
        review_acc_sub_menu.add_command(label="Display Double Sharps (mark to delete)", command=lambda: self.review_accidentals_on_sheet("double_sharp"))
        review_acc_sub_menu.add_command(label="Display Sharps (mark to delete)", command=lambda: self.review_accidentals_on_sheet("sharp"))
        review_acc_sub_menu.add_command(label="Display Naturals (mark to delete)", command=lambda: self.review_accidentals_on_sheet("natural"))
        review_acc_sub_menu.add_command(label="Display Flats (mark to delete)", command=lambda: self.review_accidentals_on_sheet("flat"))
        review_acc_sub_menu.add_command(label="Display Double Flats (mark to delete)", command=lambda: self.review_accidentals_on_sheet("double_flat"))
        review_acc_sub_menu.add_separator()
        review_acc_sub_menu.add_command(label="Display All Accidentals (mark to delete)", command=lambda: self.review_accidentals_on_sheet(None))
        acc_key_menu.add_cascade(label="Review & Delete Accidentals on Sheet", menu=review_acc_sub_menu)
        acc_key_menu.add_separator()

        acc_key_menu.add_command(label="Set key for current page", command=self.set_key_for_current_page)
        key_sig_sub_menu = tk.Menu(acc_key_menu, tearoff=0)
        for kv in self.key_values:
            key_sig_sub_menu.add_radiobutton(label=kv, variable=self.key_type, value=kv)
        acc_key_menu.add_cascade(label="Select Key Signature", menu=key_sig_sub_menu)

        # 7. Calculate menu
        self.overwrite_regions = tk.BooleanVar(value=True)
        calculate_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Calculate", menu=calculate_menu)
        calculate_menu.add_checkbutton(label="Overwrite existing note & accidental letters", variable=self.overwrite_regions)
        calculate_menu.add_separator()
        calculate_menu.add_command(label="Calculate note letters (F3)", command=lambda: self.calculate_notes_for_regions_using_staff_lines(overwrite=self.overwrite_regions.get()))
        calculate_menu.add_command(
            label="Calculate letters — distorted (Viterbi Auto)",
            command=lambda: self.calculate_notes_for_distorted_staff_lines_viterbi(overwrite=self.overwrite_regions.get()),
        )
        calculate_menu.add_separator()
        calculate_menu.add_command(label="Calculate accidental letters (F4)", command=lambda: self.calculate_accidental_letter_by_finding_closest_note(overwrite=self.overwrite_regions.get()))
        calculate_menu.add_command(label="Calculate note accidentals (shade notes)", command=lambda: self.calculate_note_accidentals_for_regions(overwrite=self.overwrite_regions.get()))

        # 8. Reset menu
        reset_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Reset", menu=reset_menu)
        reset_menu.add_command(label="Staff lines", command=lambda: self.clear_feature("staff_line"))
        reset_menu.add_command(label="Treble clefs", command=lambda: self.clear_feature("treble_clef"))
        reset_menu.add_command(label="Bass clefs", command=lambda: self.clear_feature("bass_clef"))
        reset_menu.add_command(label="Barlines", command=lambda: self.clear_feature("barline"))
        reset_menu.add_command(label="Notes", command=lambda: self.clear_feature("note"))
        reset_menu.add_command(label="Accidentals", command=lambda: self.clear_feature("natural"))
        reset_menu.add_separator()
        reset_menu.add_command(label="Double Sharps", command=lambda: self.clear_accidental_type("double_sharp"))
        reset_menu.add_command(label="Sharps", command=lambda: self.clear_accidental_type("sharp"))
        reset_menu.add_command(label="Naturals", command=lambda: self.clear_accidental_type("natural"))
        reset_menu.add_command(label="Flats", command=lambda: self.clear_accidental_type("flat"))
        reset_menu.add_command(label="Double Flats", command=lambda: self.clear_accidental_type("double_flat"))
        reset_menu.add_separator()
        reset_menu.add_command(label="Quarter Notes", command=lambda: self.clear_note_type("quarter"))
        reset_menu.add_command(label="Half Notes", command=lambda: self.clear_note_type("half"))
        reset_menu.add_command(label="Whole Notes", command=lambda: self.clear_note_type("whole"))
        reset_menu.add_separator()
        reset_menu.add_command(label="Regions", command=lambda: self.clear_region())
        reset_menu.add_command(label="Reset note & accidental letters", command=self.reset_note_and_accidental_letters)
        reset_menu.add_command(label="Reset line/space for quarter notes", command=self.reset_note_is_on_line)
        reset_menu.add_command(label="Mark Half/Whole notes as unautoextended", command=self.mark_half_whole_notes_unautoextended)

        # 9. Info menu
        info_menu = tk.Menu(self.menu, tearoff=0)
        self.menu.add_cascade(label="Info", menu=info_menu)
        self.allow_small_template_matching = tk.BooleanVar(value=False)
        info_menu.add_checkbutton(label="Allow small/all-white template rectangles", variable=self.allow_small_template_matching)
        self.debugging = tk.BooleanVar(value=False)
        info_menu.add_checkbutton(label="Debugging", variable=self.debugging, command=self.on_toggle_debugging)
        self.erode_strength_multiplier = tk.IntVar(value=1)
        erode_strength_multiplier_menu = tk.Menu(info_menu, tearoff=0)
        erode_strength_multiplier_menu.add_radiobutton(label="1.0", variable=self.erode_strength_multiplier, value=1, command=self.draw_image_with_filters)
        erode_strength_multiplier_menu.add_radiobutton(label="2.0", variable=self.erode_strength_multiplier, value=2, command=self.draw_image_with_filters)
        erode_strength_multiplier_menu.add_radiobutton(label="3.0", variable=self.erode_strength_multiplier, value=3, command=self.draw_image_with_filters)
        info_menu.add_cascade(label="Erode strength multiplier", menu=erode_strength_multiplier_menu)
        info_menu.add_separator()
        info_menu.add_command(label="Keyboard Shortcuts...", command=self.show_keyboard_shortcuts)
        info_menu.add_command(label="Reset Settings to Defaults", command=self.reset_user_settings)
        info_menu.add_separator()
        info_menu.add_command(label="Print stats", command=self.print_stats)

    def _make_card(self, parent, title):
        """Create a modern flat bordered card frame with a subtle uppercase header."""
        outer = tk.Frame(parent, bd=0, padx=1, pady=1)
        inner = ttk.Frame(outer, style="Card.TFrame", padding=(8, 4))
        inner.pack(fill="both", expand=True)
        header = ttk.Label(inner, text=title, style="Section.TLabel")
        header.pack(side="top", anchor="w", pady=(0, 3))
        body = ttk.Frame(inner, style="Card.TFrame")
        body.pack(side="top", fill="both", expand=True)
        self._card_frames.append(outer)
        return outer, body

    def _build_tool_palette(self, parent):
        """Build a horizontal row of clickable color-coded tool pills."""
        self.selected_label.pack(side="left", padx=(0, 8), pady=1)
        ttk.Separator(parent, orient="vertical", style="Divider.TSeparator").pack(side="left", fill="y", padx=(0, 8), pady=1)
        self._tool_palette_container = ttk.Frame(parent, style="Card.TFrame")
        self._tool_palette_container.pack(side="left", fill="x", expand=True)
        for spec in self._tool_palette_specs:
            if spec is None:
                ttk.Separator(
                    self._tool_palette_container,
                    orient="vertical",
                    style="Divider.TSeparator",
                ).pack(side="left", fill="y", padx=6, pady=2)
                continue
            ftype, ntype, short_lbl, tip_text = spec
            key = (ftype, ntype)
            fcolor = self.get_feature_color(ftype)
            btn_wrap = tk.Frame(self._tool_palette_container, bd=0, padx=0, pady=0)
            btn_wrap.pack(side="left", padx=2, pady=1)
            btn = tk.Button(
                btn_wrap,
                text=short_lbl,
                font=(self._ui_font_family, 8, "bold"),
                relief="flat",
                bd=0,
                padx=7,
                pady=2,
                cursor="hand2",
                takefocus=0,
                highlightthickness=0,
                command=lambda ft=ftype, nt=ntype: self.set_feature_type(ft, nt),
            )
            btn.pack(side="top", fill="x")
            accent_bar = tk.Frame(btn_wrap, height=3, bg=fcolor)
            accent_bar.pack(side="bottom", fill="x")
            self._tool_palette_buttons[key] = (btn_wrap, btn, accent_bar, fcolor)
            self._tool_tooltips.append(ToolTip(btn, tip_text))
        self._update_tool_palette_highlight()

    def _update_tool_palette_highlight(self):
        """Highlight the active tool pill and color-code the active tool badge."""
        theme = UI_THEMES.get(self.ui_theme_var.get(), UI_THEMES["dark"])
        active_ft = self.current_feature_type
        active_nt = self.note_type.get() if active_ft == "note" else None
        active_color = self.get_feature_color(active_ft)

        # Update active tool pill badge with guaranteed readable contrast
        self.selected_label.config(
            bg=active_color,
            fg=_contrast_text_color(active_color),
        )

        # Update each palette button
        for (ft, nt), (wrap, btn, bar, fcolor) in getattr(self, "_tool_palette_buttons", {}).items():
            is_active = (ft == active_ft and nt == active_nt)
            if is_active:
                btn.config(
                    bg=fcolor,
                    fg=_contrast_text_color(fcolor),
                    activebackground=fcolor,
                    activeforeground=_contrast_text_color(fcolor),
                )
                wrap.config(bg=fcolor)
            else:
                btn.config(
                    bg=theme["btn_bg"],
                    fg=theme["fg"],
                    activebackground=theme["btn_hover"],
                    activeforeground=theme["fg"],
                )
                wrap.config(bg=theme["card_border"])
            bar.config(bg=fcolor)

    def _toggle_advanced_scales(self):
        self.show_advanced_scales.set(not self.show_advanced_scales.get())
        self._update_advanced_scales_visibility()

    def _on_toolbar_configure(self, event):
        """Reflow top toolbar cards automatically when resized (e.g. moving to a vertical monitor)."""
        w = getattr(event, "width", 0)
        if w <= 1:
            return
        want_compact = (w < 1200)
        if want_compact != self._compact_toolbar:
            self._apply_toolbar_layout(compact=want_compact)
            if "params_group" in self.__dict__:
                self._update_advanced_scales_visibility()

    def _apply_toolbar_layout(self, compact):
        """Arrange PAGE & ZOOM, MODE & KEY, and DISPLAY on 1 row (wide) or 2 rows (vertical/narrow)."""
        self._compact_toolbar = compact
        row0 = self._row0
        self._nav_card.grid_forget()
        self._tool_card.grid_forget()
        self._display_card.grid_forget()
        for c in range(3):
            row0.columnconfigure(c, weight=0)
        if compact:
            self._nav_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 4))
            self._display_card.grid(row=0, column=1, sticky="nsew", pady=(0, 4))
            self._tool_card.grid(row=1, column=0, columnspan=2, sticky="ew")
            row0.columnconfigure(1, weight=1)
        else:
            self._nav_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            self._tool_card.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
            self._display_card.grid(row=0, column=2, sticky="nsew")
            row0.columnconfigure(2, weight=1)

    def _update_advanced_scales_visibility(self):
        show = self.show_advanced_scales.get()
        self.advanced_scales_btn.config(text="Advanced ▾" if show else "Advanced ▸")
        all_scales = (
            self.erode_strength_scale,
            self.note_width_ratio_scale,
            self.note_width_ratio_lower_scale,
            self.staff_line_error_scale,
            self.threshold_scale,
            self.blackness_scale,
        )
        visible_scales = all_scales if show else (self.erode_strength_scale,)
        for s in all_scales:
            s.grid_forget()
        self.advanced_scales_btn.grid_forget()
        for col in range(7):
            self.params_group.columnconfigure(col, weight=0)
        if show and getattr(self, "_compact_toolbar", False):
            # 2 rows x 3 columns on narrow/vertical monitors so every slider stays readable
            for idx, s in enumerate(visible_scales):
                r, c = divmod(idx, 3)
                s.grid(row=r, column=c, sticky="ew", padx=4, pady=(0, 2 if r == 0 else 0))
                self.params_group.columnconfigure(c, weight=1)
            self.advanced_scales_btn.grid(row=0, column=3, rowspan=2, sticky="e", padx=(6, 2))
        else:
            for col, s in enumerate(visible_scales):
                s.grid(row=0, column=col, sticky="ew", padx=4)
                self.params_group.columnconfigure(col, weight=1)
            self.advanced_scales_btn.grid(row=0, column=len(visible_scales), sticky="e", padx=(6, 2))

    def _get_monitor_bounds_for_point(self, px, py):
        """Return (x, y, w, h) of the monitor containing (px, py) on multi-monitor setups."""
        if self._monitors_cache is None:
            monitors = []
            if platform.system() == "Linux":
                try:
                    out = subprocess.check_output(
                        ["xrandr", "--query"], stderr=subprocess.DEVNULL, text=True, timeout=1.5
                    )
                    for m in re.finditer(r"\bconnected\b[^\n]*?(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", out):
                        mw, mh, mx, my = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
                        if mw > 0 and mh > 0:
                            monitors.append((mx, my, mw, mh))
                except Exception:
                    monitors = []
            self._monitors_cache = monitors

        for mx, my, mw, mh in self._monitors_cache:
            if mx <= px < mx + mw and my <= py < my + mh:
                return (mx, my, mw, mh)
        if self._monitors_cache:
            # Pick monitor containing the main window center
            wx = self.winfo_rootx() + self.winfo_width() // 2
            wy = self.winfo_rooty() + self.winfo_height() // 2
            for mx, my, mw, mh in self._monitors_cache:
                if mx <= wx < mx + mw and my <= wy < my + mh:
                    return (mx, my, mw, mh)
        # Fallback to current window bounds / screen bounds
        return (0, 0, self.winfo_screenwidth(), self.winfo_screenheight())

    def _clamp_menu_to_monitor(self, event):
        """Keep dropdown and cascade menus inside the active monitor (prevents clipping on vertical + horizontal setups)."""
        menu = event.widget
        if not isinstance(menu, tk.Menu):
            return
        try:
            if menu.cget("type") == "menubar":
                return
        except tk.TclError:
            return

        def _adjust():
            try:
                if not menu.winfo_exists() or not menu.winfo_ismapped():
                    return
                menu.update_idletasks()
                mx = menu.winfo_rootx()
                my = menu.winfo_rooty()
                mw = max(menu.winfo_width(), menu.winfo_reqwidth())
                mh = max(menu.winfo_height(), menu.winfo_reqheight())

                # Determine the monitor from the main window center (where the user is working)
                ref_x = self.winfo_rootx() + self.winfo_width() // 2
                ref_y = self.winfo_rooty() + self.winfo_height() // 2
                mon_x, mon_y, mon_w, mon_h = self._get_monitor_bounds_for_point(ref_x, ref_y)
                mon_right = mon_x + mon_w
                mon_bottom = mon_y + mon_h

                new_x, new_y = mx, my
                if mx + mw > mon_right:
                    # If this is a cascade submenu, flip it to the left of its parent menu
                    parent_name = menu.winfo_parent()
                    parent = self.nametowidget(parent_name) if parent_name else None
                    if isinstance(parent, tk.Menu) and parent.winfo_ismapped() and parent.cget("type") != "menubar":
                        px = parent.winfo_rootx()
                        if px - mw >= mon_x:
                            new_x = px - mw
                        else:
                            new_x = max(mon_x, mon_right - mw)
                    else:
                        new_x = max(mon_x, mon_right - mw)
                elif mx < mon_x:
                    new_x = mon_x

                if my + mh > mon_bottom:
                    new_y = max(mon_y, mon_bottom - mh)
                elif my < mon_y:
                    new_y = mon_y

                if new_x != mx or new_y != my:
                    self.tk.call("wm", "geometry", menu._w, f"+{int(new_x)}+{int(new_y)}")
            except tk.TclError:
                pass

        self.after_idle(_adjust)

    def _update_edit_feature_menu_state(self):
        f = self.current_feature if self._has_pages() else None
        has_feature = f is not None
        can_letter = has_feature and (isinstance(f, Note) or f.is_accidental())
        can_accidental = has_feature and isinstance(f, Note)
        can_fill_quarter_holes = can_accidental and getattr(f, "note_type", "") == "quarter"

        base_state = "normal" if has_feature else "disabled"
        letter_state = "normal" if can_letter else "disabled"
        acc_state = "normal" if can_accidental else "disabled"
        fill_holes_state = "normal" if can_fill_quarter_holes else "disabled"

        for label in ("Extend Border", "Shrink Border", "Move Center", "Delete Feature (Del)"):
            self.edit_feature_menu.entryconfig(label, state=base_state)
        self.edit_feature_menu.entryconfig("Set Letter (Notes & Accidentals)", state=letter_state)
        self.edit_feature_menu.entryconfig("Set Accidental (Notes)", state=acc_state)
        self.edit_feature_menu.entryconfig("Fill Holes in Quarter Note (V)", state=fill_holes_state)
