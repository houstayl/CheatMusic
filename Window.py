import argparse
import multiprocessing
import os
import shutil
import sys
import tkinter as tk
from tkinter import messagebox

from Note import Note
from settings_manager import load_settings
from ui_components import UI_THEMES
from cmusic_format import combine_cmusic_files, split_cmusic_from_csv, generate_files_from_cmusic, count_cmusic_pages
from ui_builder_mixin import UIBuilderMixin
from theme_and_colors_mixin import ThemeAndColorsMixin
from processing_actions_mixin import ProcessingActionsMixin
from error_navigation_mixin import ErrorNavigationMixin
from canvas_view_mixin import CanvasViewMixin
from keyboard_shortcuts_mixin import KeyboardShortcutsMixin
from canvas_interaction_mixin import CanvasInteractionMixin
from undo_mixin import UndoMixin
from export_mixin import ExportMixin


def parse_cli_args(argv=None):
    """Parse CLI arguments safely before initializing Tk (supports Open With bare file paths)."""
    parser = argparse.ArgumentParser(description="CheatMusic Sheet Music Annotator")
    parser.add_argument(
        "file",
        nargs="*",
        default=[],
        help="Optional .cmusic, .pkl, or .pdf file(s) to open (2+ .cmusic files will be combined)",
    )
    parser.add_argument("--pdf", type=str, help="Name of pdf file to open")
    parser.add_argument("--cmusic", type=str, help="Name of the .cmusic file to open")
    parser.add_argument(
        "--combine_cmusic",
        nargs="+",
        help="Combine multiple .cmusic files in order and save as <first>_combined.cmusic",
    )
    parser.add_argument(
        "--split_cmusic_csv",
        type=str,
        help="CSV/TSV file (.cmusic, pages, new filename) to split .cmusic files into individual scores",
    )
    parser.add_argument(
        "--generate_files",
        type=str,
        help="Folder of .cmusic files to sync adjacent 'CheatMusic PDFs' and 'CheatMusic Cover Images' folders",
    )
    parser.add_argument(
        "--page_count",
        type=str,
        help="Folder of .cmusic files to count pages (reads only annotations.json without loading images)",
    )
    parser.add_argument("--pkl", type=str, help="Name of the pkl file to open")
    parser.add_argument("--pkl_to_cmusic", type=str, help="Folder with .pkl files to convert to .cmusic")
    parser.add_argument("--pkl_to_pdf", type=str, help="Folder with .cmusic/.pkl files to save as pdfs")
    parser.add_argument("--pkl_to_pdf_with_cover_page", type=str, help="Folder with .cmusic/.pkl files to save as pdfs")
    parser.add_argument("--pkl_to_split_jpg", type=str, help="Folder with .cmusic/.pkl files to save as split up jpgs")
    parser.add_argument("--pkl_to_compressed", type=str, help="Folder with pkl files to save as compressed pkl")
    parser.add_argument("--pkl_open_test", type=str, help="Testing to see if PKL files are working")
    parser.add_argument("--cmusic_open_test", type=str, help="Testing to see if .cmusic files are working")
    parser.add_argument("--pkl_open_csv", type=str, help="Count notes and store as csv")
    parser.add_argument("--pkl_list_to_pdf_with_cover_page", type=str, help="Pass a list of pkl files and save as pdf with cover page")
    parser.add_argument("--pkl_to_first_grand_staff_jpg", type=str, help="Folder with pkl files to save first page cropped to bottom of second region (first grand staff) as jpg")
    args, _unknown = parser.parse_known_args(argv)
    return args


class ImageEditor(
    tk.Tk,
    UIBuilderMixin,
    ThemeAndColorsMixin,
    ProcessingActionsMixin,
    ErrorNavigationMixin,
    CanvasViewMixin,
    KeyboardShortcutsMixin,
    CanvasInteractionMixin,
    UndoMixin,
    ExportMixin,
):
    def __init__(self, cli_args=None):
        super().__init__()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.title("CheatMusic")
        self.geometry("1320x880")
        self._settings = load_settings()
        self.dirname = self._get_app_dir()
        self.file_name = ""
        self.current_file_path = ""
        self._splice_start_page = None
        self._splice_ranges = []
        self.screenshot_count = 0
        self._screenshot_file_name = ""

        # Reset workspace SheetsMusic/Annotated directory on startup
        directory = os.path.join(self.dirname, "SheetsMusic")
        if os.path.isdir(directory):
            shutil.rmtree(directory, ignore_errors=True)
        os.makedirs(os.path.join(directory, "Annotated"), exist_ok=True)

        # Undo/Redo state (multi-step comprehensive history)
        self._undo_stack = []
        self._redo_stack = []
        self._max_undo_steps = 50
        self._max_image_undo_steps = 8

        # Document, viewport, and interaction state
        self.image_processor = None
        self.num_pages = 0
        self.image = None
        self.image_index = 0
        self.photo = None
        self.canvas_image_id = None
        self.rect = None
        self.rect_start = None
        self.current_feature_rect = None
        self._hover_feature = None
        self._hover_feature_rects = []
        self._hover_cursor_active = False
        self.accidental_preview_rect = None
        self._preview_rect_ids = []
        self._quarter_loupe_id = None
        self._quarter_loupe_border_id = None
        self._quarter_loupe_photo = None
        self._shift_drag_active = False
        self.scale = 1.0
        self._cached_rgb = None
        self._erode_after_id = None
        self._erode_peek_active = False
        self._erode_peek_after_id = None
        self._grave_peeking = False
        self._grave_release_after_id = None
        self._magnifier_active = False
        self._magnifier_release_after_id = None
        self._magnifier_img_id = None
        self._magnifier_border_id = None
        self._magnifier_photo = None
        self._prompted_quarter_line_space = False
        self._drag_threshold = 4

        # Initialize ttk style & build UI chrome
        saved_theme = self._settings.get("ui_theme", "dark")
        if saved_theme not in UI_THEMES:
            saved_theme = "dark"
        self.ui_theme_var = tk.StringVar(value=saved_theme)
        self._init_ui_typography_and_style()

        self._build_toolbar()
        self._build_status_and_filter_banner()
        self._build_canvas()
        self._bind_events()
        self._build_menus()

        saved_eye = str(self._settings.get("eye_comfort_mode", "0"))
        if saved_eye in self.eye_comfort_mode_values:
            self.eye_comfort_mode.set(saved_eye)
        self._enhance_menu_checkboxes(self.menu)
        self._apply_ui_theme(self.ui_theme_var.get())
        if cli_args is not None:
            self.after(50, lambda: self.system_arguments(cli_args))

    def system_arguments(self, args=None):
        if args is None:
            args = parse_cli_args()
        files = getattr(args, "file", None) or []
        if isinstance(files, str):
            files = [files]
        if len(files) >= 2 and all(f.lower().endswith(".cmusic") for f in files):
            out_path = combine_cmusic_files(files)
            print("Saved combined .cmusic:", out_path)
            self.load_cmusic(out_path)
            self._set_status(f"Combined {len(files)} files -> {os.path.basename(out_path)}")
        elif len(files) >= 1:
            low = files[0].lower()
            if low.endswith(".cmusic"):
                self.load_cmusic(files[0])
            elif low.endswith(".pkl"):
                self.load_binary(files[0])
            elif low.endswith(".pdf"):
                self.open_pdf(files[0])
        if getattr(args, "combine_cmusic", None):
            c_files = args.combine_cmusic
            if len(c_files) >= 2:
                out_path = combine_cmusic_files(c_files)
                print("Saved combined .cmusic:", out_path)
                self.load_cmusic(out_path)
                self._set_status(f"Combined {len(c_files)} files -> {os.path.basename(out_path)}")
            else:
                print("--combine_cmusic requires at least 2 .cmusic files")
        if args.pdf:
            self.open_pdf(args.pdf)
        if getattr(args, "cmusic", None):
            self.load_cmusic(args.cmusic)
        if args.pkl:
            self.load_binary(args.pkl)
        if getattr(args, "pkl_to_cmusic", None):
            self.batch_convert_pkl_to_cmusic(args.pkl_to_cmusic)
        if args.pkl_to_pdf:
            self.batch_save_pdf(args.pkl_to_pdf)
        if args.pkl_to_pdf_with_cover_page:
            self.batch_save_pdf_with_cover_page(args.pkl_to_pdf_with_cover_page)
        if args.pkl_to_split_jpg:
            self.batch_save_jpg_split_up(args.pkl_to_split_jpg)
        if args.pkl_to_compressed:
            self.batch_save_compressed_pkl(args.pkl_to_compressed)
        if args.pkl_open_test:
            self.batch_open_pkl_test(args.pkl_open_test)
        if getattr(args, "cmusic_open_test", None):
            self.batch_open_cmusic_test(args.cmusic_open_test)
        if args.pkl_open_csv:
            self.batch_open_pkl_to_csv(args.pkl_open_csv)
        if args.pkl_list_to_pdf_with_cover_page:
            self.pkl_list_to_pdf_with_cover_page(args.pkl_list_to_pdf_with_cover_page)
        if args.pkl_to_first_grand_staff_jpg:
            self.batch_save_first_grand_staff_jpg(args.pkl_to_first_grand_staff_jpg)

    def on_closing(self):
        if messagebox.askokcancel("Quit", "Do you really want to quit?"):
            self.save_user_settings()
            self.destroy()

    def on_toggle_debugging(self):
        if self.debugging.get():
            self.add_mode_combobox.set("This Page Only")

    def _has_pages(self):
        return self.image_processor is not None and self.num_pages > 0

    def _set_status(self, message):
        self.status_text.set(message)
        print(message)

    def _clear_drag_rect(self):
        if self.rect:
            self.canvas.delete(self.rect)
            self.rect = None

    def _clear_current_feature(self):
        self.current_feature = None
        if self.current_feature_rect:
            self.canvas.delete(self.current_feature_rect)
            self.current_feature_rect = None
        self.feature_info_text.set("No feature selected")

    def _update_feature_info(self):
        f = self.current_feature
        if f is None:
            self.feature_info_text.set("No feature selected")
            return
        parts = [f.type]
        if isinstance(f, Note):
            parts.append(str(f.note_type))
            if f.is_on_line is not None:
                parts.append("line" if f.is_on_line else "space")
        if f.letter:
            parts.append(f"letter={f.letter}")
        if f.accidental:
            parts.append(f"acc={f.accidental}")
        parts.append(f"[{f.topleft[0]},{f.topleft[1]}..{f.bottomright[0]},{f.bottomright[1]}]")
        self.feature_info_text.set(" | ".join(parts))

    def _update_current_feature_rect(self):
        if self.current_feature_rect:
            self.canvas.delete(self.current_feature_rect)
            self.current_feature_rect = None
        if self.current_feature is not None:
            tl = self.current_feature.topleft
            br = self.current_feature.bottomright
            x = int(tl[0] * self.scale)
            y = int(tl[1] * self.scale)
            x1 = int(br[0] * self.scale)
            y1 = int(br[1] * self.scale)
            self.current_feature_rect = self.canvas.create_rectangle(x, y, x1, y1, outline='black', width=2)
        self._update_feature_info()

    def _export_filter_flags(self):
        # Show only notes (5) and accidentals (6)
        return [0, 0, 0, 0, 0, 1, 1, 0]

    def _get_page_note_bounds(self, page_index):
        notes = self.image_processor.notes[page_index]
        if self.image_processor.is_list_iterable(notes):
            top = min(n.topleft[1] for n in notes)
            bottom = max(n.bottomright[1] for n in notes)
            return top, bottom
        return 0, self.image_processor.image_heights[page_index] - 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(errors="replace")
            except Exception:
                pass
    cli_args = parse_cli_args()
    if getattr(cli_args, "split_cmusic_csv", None):
        split_cmusic_from_csv(cli_args.split_cmusic_csv)
        sys.exit(0)
    if getattr(cli_args, "generate_files", None):
        result = generate_files_from_cmusic(cli_args.generate_files)
        sys.exit(1 if result.get("errors") else 0)
    if getattr(cli_args, "page_count", None):
        result = count_cmusic_pages(cli_args.page_count)
        sys.exit(1 if result.get("errors") else 0)
    app = ImageEditor(cli_args=cli_args)
    app.mainloop()
