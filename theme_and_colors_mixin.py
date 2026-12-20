import os
import platform
import re
import subprocess
import tkinter as tk
from tkinter import colorchooser, font as tkfont, messagebox, ttk
from settings_manager import (
    DEFAULT_SETTINGS,
    get_colors_file_path,
    get_work_dir,
    save_settings,
)
from ui_components import (
    UI_THEMES,
    _contrast_text_color,
    ToolTip,
    open_keyboard_shortcuts_dialog,
)


class ThemeAndColorsMixin:
    """UI theming, menu styling, user settings persistence, and note/accidental color editors."""

    def _init_ui_typography_and_style(self):
        """Configure clean sans-serif typography and base ttk clam theme."""
        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except tk.TclError:
            pass
        available = set(tkfont.families(self))
        preferred = ("Noto Sans", "Segoe UI", "Ubuntu", "Cantarell", "DejaVu Sans", "Liberation Sans")
        self._ui_font_family = next((f for f in preferred if f in available), "TkDefaultFont")
        mono_preferred = ("DejaVu Sans Mono", "Ubuntu Mono", "Consolas", "Liberation Mono")
        self._mono_font_family = next((f for f in mono_preferred if f in available), "TkFixedFont")
        ToolTip.FONT_FAMILY = self._ui_font_family
        self._card_frames = []

    def _enhance_menu_checkboxes(self, menu_widget):
        """Give every menu checkbutton an explicit ☐ / ☑ box prefix so unchecked options stand out."""
        try:
            end = menu_widget.index("end")
            if end is None:
                return
            checkbox_items = []
            for idx in range(end + 1):
                item_type = menu_widget.type(idx)
                if item_type == "checkbutton":
                    base_label = str(menu_widget.entrycget(idx, "label"))
                    var_name = str(menu_widget.entrycget(idx, "variable"))
                    onval = str(menu_widget.entrycget(idx, "onvalue"))
                    menu_widget.entryconfigure(idx, indicatoron=False)
                    checkbox_items.append((idx, base_label, var_name, onval))
                elif item_type == "cascade":
                    sub_name = menu_widget.entrycget(idx, "menu")
                    if sub_name:
                        sub = menu_widget.nametowidget(sub_name)
                        self._enhance_menu_checkboxes(sub)

            if checkbox_items:
                prev_post = menu_widget.cget("postcommand")

                def _sync_checkbox_labels(m=menu_widget, items=checkbox_items, prev=prev_post):
                    if prev:
                        try:
                            m.tk.call(prev)
                        except tk.TclError:
                            pass
                    for idx, base_label, var_name, onval in items:
                        try:
                            val = self.getvar(var_name)
                            if onval.lower() in ("1", "true"):
                                is_on = str(val).lower() in ("1", "true")
                            else:
                                is_on = (str(val) == onval)
                            prefix = "☑  " if is_on else "☐  "
                            m.entryconfigure(idx, label=prefix + base_label)
                        except tk.TclError:
                            pass

                menu_widget.configure(postcommand=_sync_checkbox_labels)
                _sync_checkbox_labels()
        except tk.TclError:
            pass

    def _style_menu_recursive(self, menu_widget, theme, preserve_item_fg=False):
        try:
            menu_widget.configure(
                bg=theme["menu_bg"],
                fg=theme["menu_fg"],
                activebackground=theme["menu_active_bg"],
                activeforeground=theme["menu_active_fg"],
                selectcolor=theme["accent"],
                relief="flat",
                bd=1,
            )
            end = menu_widget.index("end")
            if end is not None:
                for idx in range(end + 1):
                    if menu_widget.type(idx) == "cascade":
                        sub_name = menu_widget.entrycget(idx, "menu")
                        if sub_name:
                            sub = menu_widget.nametowidget(sub_name)
                            self._style_menu_recursive(sub, theme, preserve_item_fg=preserve_item_fg)
        except tk.TclError:
            pass

    def _apply_ui_theme(self, theme_name="dark"):
        """Apply cohesive flat modern styling across all ttk and tk widgets."""
        t = UI_THEMES.get(theme_name, UI_THEMES["dark"])
        s = self._style
        ff = self._ui_font_family
        mf = self._mono_font_family

        self.configure(bg=t["bg"])
        ToolTip.BG = t["tip_bg"]
        ToolTip.FG = t["tip_fg"]
        ToolTip.BORDER = t["tip_border"]

        # Base frames & separators
        s.configure("Toolbar.TFrame", background=t["bg"])
        s.configure("Card.TFrame", background=t["card"])
        s.configure("Status.TFrame", background=t["status_bg"])
        s.configure("Divider.TSeparator", background=t["card_border"])

        # Labels
        s.configure("Section.TLabel", background=t["card"], foreground=t["muted"], font=(ff, 7, "bold"))
        s.configure("Card.TLabel", background=t["card"], foreground=t["fg"], font=(ff, 9))
        s.configure("Muted.TLabel", background=t["card"], foreground=t["muted"], font=(ff, 8))
        s.configure("SliderTitle.TLabel", background=t["card"], foreground=t["muted"], font=(ff, 8))
        s.configure("SliderValue.TLabel", background=t["card"], foreground=t["accent_hover"], font=(mf, 8, "bold"))
        s.configure("Status.TLabel", background=t["status_bg"], foreground=t["fg"], font=(ff, 9))
        s.configure("StatusPill.TLabel", background=t["pill_bg"], foreground=t["fg"], font=(mf, 8), padding=(8, 2))

        # Flat modern buttons
        s.configure(
            "Modern.TButton",
            background=t["btn_bg"],
            foreground=t["fg"],
            bordercolor=t["btn_border"],
            lightcolor=t["btn_bg"],
            darkcolor=t["btn_bg"],
            borderwidth=1,
            relief="flat",
            padding=(8, 4),
            font=(ff, 9),
        )
        s.map(
            "Modern.TButton",
            background=[("disabled", t["card"]), ("pressed", t["btn_active"]), ("active", t["btn_hover"])],
            foreground=[("disabled", t["muted"])],
            bordercolor=[("active", t["accent"])],
        )
        s.configure(
            "Compact.TButton",
            background=t["btn_bg"],
            foreground=t["fg"],
            bordercolor=t["btn_border"],
            lightcolor=t["btn_bg"],
            darkcolor=t["btn_bg"],
            borderwidth=1,
            relief="flat",
            padding=(6, 2),
            font=(ff, 9),
        )
        s.map(
            "Compact.TButton",
            background=[("disabled", t["card"]), ("pressed", t["btn_active"]), ("active", t["btn_hover"])],
            foreground=[("disabled", t["muted"])],
            bordercolor=[("active", t["accent"])],
        )

        # Checkbuttons
        s.configure(
            "Modern.TCheckbutton",
            background=t["card"],
            foreground=t["fg"],
            indicatorcolor=t["entry_bg"],
            indicatorrelief="flat",
            font=(ff, 9),
        )
        s.map(
            "Modern.TCheckbutton",
            background=[("active", t["card"])],
            indicatorcolor=[("selected", t["accent"]), ("active", t["btn_hover"])],
        )

        # Combobox & Entry
        s.configure(
            "Modern.TCombobox",
            fieldbackground=t["entry_bg"],
            background=t["btn_bg"],
            foreground=t["entry_fg"],
            arrowcolor=t["fg"],
            bordercolor=t["btn_border"],
            lightcolor=t["entry_bg"],
            darkcolor=t["entry_bg"],
            padding=(4, 2),
            font=(ff, 9),
        )
        s.map(
            "Modern.TCombobox",
            fieldbackground=[("readonly", t["entry_bg"])],
            foreground=[("readonly", t["entry_fg"])],
            selectbackground=[("readonly", t["entry_bg"])],
            selectforeground=[("readonly", t["entry_fg"])],
            bordercolor=[("focus", t["accent"]), ("hover", t["accent"])],
        )
        # Combobox dropdown listbox colors
        self.option_add("*TCombobox*Listbox.background", t["entry_bg"])
        self.option_add("*TCombobox*Listbox.foreground", t["entry_fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", t["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", t["accent_fg"])

        s.configure(
            "Modern.TEntry",
            fieldbackground=t["entry_bg"],
            foreground=t["entry_fg"],
            insertcolor=t["fg"],
            bordercolor=t["btn_border"],
            lightcolor=t["entry_bg"],
            darkcolor=t["entry_bg"],
            padding=(4, 2),
            font=(ff, 9),
        )
        s.map("Modern.TEntry", bordercolor=[("focus", t["accent"])])

        # Scales
        s.configure(
            "Modern.Horizontal.TScale",
            background=t["card"],
            troughcolor=t["trough"],
            bordercolor=t["card_border"],
            lightcolor=t["slider_thumb"],
            darkcolor=t["slider_thumb"],
            sliderlength=16,
            sliderthickness=14,
        )
        s.map(
            "Modern.Horizontal.TScale",
            background=[("active", t["accent"])],
            lightcolor=[("active", t["slider_thumb_hover"])],
            darkcolor=[("active", t["slider_thumb_hover"])],
        )

        # Scrollbars
        for orient in ("Vertical", "Horizontal"):
            s.configure(
                f"Modern.{orient}.TScrollbar",
                background=t["btn_bg"],
                troughcolor=t["status_bg"],
                bordercolor=t["status_bg"],
                arrowcolor=t["muted"],
                lightcolor=t["btn_bg"],
                darkcolor=t["btn_bg"],
                relief="flat",
                width=12,
            )
            s.map(
                f"Modern.{orient}.TScrollbar",
                background=[("pressed", t["accent"]), ("active", t["btn_hover"])],
                arrowcolor=[("active", t["fg"])],
            )

        # Card borders, status hairline, canvas backdrop, theme toggle label
        for card in getattr(self, "_card_frames", []):
            card.configure(bg=t["card_border"])
        if hasattr(self, "status_bar_border"):
            self.status_bar_border.configure(bg=t["card_border"])
        if hasattr(self, "canvas"):
            self.canvas.configure(bg=t["canvas_bg"])
        if hasattr(self, "menu"):
            self._style_menu_recursive(self.menu, t)
        self._update_tool_palette_highlight()

    def show_keyboard_shortcuts(self):
        theme = UI_THEMES.get(self.ui_theme_var.get(), UI_THEMES["dark"])
        open_keyboard_shortcuts_dialog(self, theme, font_family=getattr(self, "_ui_font_family", "TkDefaultFont"))

    def _get_initial_dir(self, fallback=None):
        settings = self.__dict__.get("_settings")
        last_dir = settings.get("last_dir", "") if isinstance(settings, dict) else ""
        if last_dir and os.path.isdir(last_dir):
            return last_dir
        if fallback and os.path.isdir(fallback):
            return fallback
        return self.__dict__.get("dirname", ".")

    def _remember_dir(self, path):
        if not path:
            return
        folder = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
        if folder and os.path.isdir(folder):
            settings = self.__dict__.get("_settings")
            if not isinstance(settings, dict):
                settings = dict(DEFAULT_SETTINGS)
                self._settings = settings
            settings["last_dir"] = folder
            self.save_user_settings()

    def collect_user_settings(self):
        settings = self.__dict__.get("_settings")
        return {
            "ui_theme": self.ui_theme_var.get(),
            "last_dir": settings.get("last_dir", "") if isinstance(settings, dict) else "",
            "eye_comfort_mode": self.eye_comfort_mode.get(),
        }

    def save_user_settings(self):
        try:
            self._settings = self.collect_user_settings()
            save_settings(self._settings)
        except Exception as e:
            print(f"Warning: could not persist user settings: {e}")

    def reset_user_settings(self):
        if not messagebox.askyesno("Reset Settings", "Reset saved UI theme, Eye Comfort mode, and last folder to defaults?"):
            return
        self._settings = dict(DEFAULT_SETTINGS)
        save_settings(self._settings)
        self.ui_theme_var.set(DEFAULT_SETTINGS["ui_theme"])
        self.eye_comfort_mode.set(DEFAULT_SETTINGS["eye_comfort_mode"])
        self._apply_ui_theme(DEFAULT_SETTINGS["ui_theme"])
        if self._has_pages():
            self.draw_image_with_filters()
        self._set_status("Settings reset to defaults")

    @staticmethod
    def _get_app_dir():
        """Return a writable working directory (script dir in dev; per-user AppData/config when frozen)."""
        return get_work_dir(__file__)

    def _get_colors_file_path(self):
        """Return the persistent path to colors.txt, migrating an existing local colors.txt on first run."""
        return get_colors_file_path(self.dirname)

    def shift_note_and_accidental_colors(self, direction):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Shift colors" + str(direction) + "\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Shift colors", message):
                print("canceled")
                return
        self._push_undo_state("Shift colors", pages=loop)
        for i in loop:
            print("Colors shifted", direction, "on page", i)
            self.image_processor.shift_note_and_accidental_colors(i, direction)
        self.draw_image_with_filters()

    def set_default_colors(self):
        if not self._has_pages():
            return
        self._push_undo_state("Default colors", pages=[], include_colors=True)
        print("Default colors")
        self.image_processor.letter_colors = {
            'a': (182, 58, 103),
            'b': (160, 66, 216),
            'c': (62, 47, 246),
            'd': (41, 152, 254),
            'e': (1, 224, 255),
            'f': (52, 202, 119),
            'g': (136, 151, 1)
        }
        self.draw_image_with_filters()

    def save_colors_to_text_file(self):
        if self.image_processor is None:
            return
        file_path = self._get_colors_file_path()
        ordered = [self.image_processor.letter_colors[l] for l in ('a', 'b', 'c', 'd', 'e', 'f', 'g')]
        content = ", ".join(f"({int(b)}, {int(g)}, {int(r)})" for (b, g, r) in ordered)
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            self._set_status(f"Saved colors to {file_path}")
        except IOError as e:
            messagebox.showerror("Save Colors Error", f"Could not write colors.txt:\n{e}")

    def open_color_editor_dialog(self):
        if not self._has_pages():
            messagebox.showinfo("Note Colors", "Load a PDF, PKL, or JPG folder first to edit note colors.")
            return

        # Reuse existing dialog if already open
        existing = getattr(self, "_color_editor_win", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            existing.focus_force()
            return

        win = tk.Toplevel(self)
        win.title("Customize Note Colors (A–G)")
        win.resizable(False, False)
        win.transient(self)
        t = UI_THEMES.get(self.ui_theme_var.get(), UI_THEMES["dark"])
        win.configure(bg=t["bg"])
        self._color_editor_win = win

        outer_pad = ttk.Frame(win, style="Toolbar.TFrame", padding=12)
        outer_pad.pack(fill="both", expand=True)

        card_border = tk.Frame(outer_pad, bg=t["card_border"], padx=1, pady=1)
        card_border.pack(fill="both", expand=True)
        card = ttk.Frame(card_border, style="Card.TFrame", padding=12)
        card.pack(fill="both", expand=True)

        header = ttk.Label(
            card,
            text="Click any color swatch or 'Pick…' to change a note letter's color.\nChanges preview live on the canvas.",
            justify="left",
            style="Muted.TLabel",
        )
        header.pack(fill="x", pady=(0, 10))

        grid_frame = ttk.Frame(card, style="Card.TFrame")
        grid_frame.pack(fill="both", expand=True)

        swatches = {}
        info_labels = {}

        def refresh_rows():
            for let in ('a', 'b', 'c', 'd', 'e', 'f', 'g'):
                b, g, r = self.image_processor.letter_colors[let]
                hx = self.bgr_to_hex((b, g, r))
                swatches[let].config(bg=hx, activebackground=hx, fg=_contrast_text_color(hx))
                info_labels[let].config(text=f"{hx.upper()}   RGB({r:3d}, {g:3d}, {b:3d})")

        def pick_letter_color(let):
            b, g, r = self.image_processor.letter_colors[let]
            initial_hex = self.bgr_to_hex((b, g, r))
            chosen = colorchooser.askcolor(color=initial_hex, title=f"Choose color for note {let.upper()}", parent=win)
            if chosen is None or chosen[0] is None:
                return
            nr, ng, nb = [int(round(v)) for v in chosen[0]]
            self._push_undo_state(f"Change color {let.upper()}", pages=[], include_colors=True)
            self.image_processor.letter_colors[let] = (nb, ng, nr)
            refresh_rows()
            self.draw_image_with_filters()
            self._set_status(f"Updated color for note {let.upper()} to {self.bgr_to_hex((nb, ng, nr)).upper()}")

        for row_idx, let in enumerate(('a', 'b', 'c', 'd', 'e', 'f', 'g')):
            tk.Label(
                grid_frame,
                text=let.upper(),
                font=(self._ui_font_family, 11, "bold"),
                bg=t["card"],
                fg=t["fg"],
                width=3,
                anchor="w",
            ).grid(row=row_idx, column=0, padx=(0, 8), pady=4, sticky="w")
            swatch_wrap = tk.Frame(grid_frame, bg=t["card_border"], padx=1, pady=1)
            swatch_wrap.grid(row=row_idx, column=1, padx=4, pady=4)
            swatch = tk.Button(
                swatch_wrap,
                text=let.upper(),
                font=(self._ui_font_family, 9, "bold"),
                width=6,
                height=1,
                relief="flat",
                bd=0,
                highlightthickness=0,
                command=lambda l=let: pick_letter_color(l),
                cursor="hand2",
            )
            swatch.pack()
            swatches[let] = swatch

            info_lbl = tk.Label(
                grid_frame,
                font=(self._mono_font_family, 9),
                bg=t["card"],
                fg=t["fg"],
                width=26,
                anchor="w",
            )
            info_lbl.grid(row=row_idx, column=2, padx=10, pady=4, sticky="w")
            info_labels[let] = info_lbl

            ttk.Button(
                grid_frame,
                text="Pick…",
                width=7,
                style="Compact.TButton",
                command=lambda l=let: pick_letter_color(l),
            ).grid(row=row_idx, column=3, padx=(4, 0), pady=4)

        refresh_rows()

        ttk.Separator(card, orient="horizontal", style="Divider.TSeparator").pack(fill="x", pady=(10, 8))

        # Shift & file actions
        shift_frame = ttk.Frame(card, style="Card.TFrame")
        shift_frame.pack(fill="x", pady=(0, 8))
        ttk.Button(
            shift_frame,
            text="Shift Up (A → B)",
            style="Compact.TButton",
            command=lambda: self.shift_note_and_accidental_colors(1),
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            shift_frame,
            text="Shift Down (A → G)",
            style="Compact.TButton",
            command=lambda: self.shift_note_and_accidental_colors(-1),
        ).pack(side="left")

        btn_frame = ttk.Frame(card, style="Card.TFrame")
        btn_frame.pack(fill="x")

        def on_reset():
            self.set_default_colors()
            refresh_rows()

        def on_reload_txt():
            self.get_colors_from_text_file()
            refresh_rows()

        ttk.Button(btn_frame, text="Save colors.txt", style="Modern.TButton", command=self.save_colors_to_text_file).pack(side="left", padx=(0, 6))
        ttk.Button(btn_frame, text="Load colors.txt", style="Modern.TButton", command=on_reload_txt).pack(side="left", padx=(0, 6))
        ttk.Button(btn_frame, text="Reset Defaults", style="Modern.TButton", command=on_reset).pack(side="left", padx=(0, 6))
        ttk.Button(btn_frame, text="Close", style="Modern.TButton", command=win.destroy).pack(side="right")

    def get_colors_from_text_file(self, record_undo=True):

        file_path = self._get_colors_file_path()
        #if text file does not exit, create one
        if not os.path.exists(file_path):
            try:
                with open(file_path, 'w') as file:
                    content = "(182, 58, 103), (160, 66, 216), (62, 47, 246), (41, 152, 254), (1, 224, 255), (52, 202, 119), (136, 151, 1)"
                    file.write(content)
                print(f"File '{file_path}' created successfully.")
            except IOError as e:
                print(f"An error occurred: {e}")
        if self.image_processor is None:
            print("No image is loaded")
            return
        #Read in text file
        try:
            with open(file_path, 'r', encoding='utf-8') as file:
                content = file.read()
                #print(content)
                numbers = re.findall(r'\d+', content)
                numbers = [int(n) for n in numbers]
                for n in numbers:
                    if n < 0 or n > 255:
                        print("Number out of range", n)
                        return
                rgb_tuples = [tuple(numbers[i:i+3]) for i in range(0, len(numbers), 3)]
                print("Parsed colors.txt:", rgb_tuples)
                if len(rgb_tuples) == 7:
                    if record_undo:
                        self._push_undo_state("Load colors.txt", pages=[], include_colors=True)
                    self.image_processor.letter_colors['a'] = rgb_tuples[0]
                    self.image_processor.letter_colors['b'] = rgb_tuples[1]
                    self.image_processor.letter_colors['c'] = rgb_tuples[2]
                    self.image_processor.letter_colors['d'] = rgb_tuples[3]
                    self.image_processor.letter_colors['e'] = rgb_tuples[4]
                    self.image_processor.letter_colors['f'] = rgb_tuples[5]
                    self.image_processor.letter_colors['g'] = rgb_tuples[6]
        except FileNotFoundError:
            print(f"Error: The file '{file_path}' was not found.")
        except Exception as e:
            print(f"An error occurred: {e}")
        self.draw_image_with_filters()

    def open_colors_text_file(self):
        file_path = self._get_colors_file_path()
        if not os.path.exists(file_path):
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write("(182, 58, 103), (160, 66, 216), (62, 47, 246), (41, 152, 254), (1, 224, 255), (52, 202, 119), (136, 151, 1)")
            except IOError as e:
                print(f"An error occurred: {e}")
        try:
            if platform.system() == "Windows":
                os.startfile(file_path)
            elif platform.system() == "Darwin":
                subprocess.run(['open', file_path], check=True)
            else:#for linux
               subprocess.run(['xdg-open', file_path], check=True)
        except subprocess.CalledProcessError as e:
            print(f"Error opening image: {e}")
        except FileNotFoundError:
            print("xdg-open not found. Ensure you are on a Linux desktop environment.")
