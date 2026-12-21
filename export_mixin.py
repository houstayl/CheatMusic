import os
import pickle
from concurrent.futures import ThreadPoolExecutor, as_completed
import cv2 as cv
from PIL import Image
from tkinter import filedialog, messagebox
import PDFtoImages
from ImageProcces import ImageProcessing
from settings_manager import get_bundled_asset_path
from cmusic_format import (
    save_cmusic as _save_cmusic_file,
    save_cmusic_page_ranges as _save_cmusic_page_ranges,
    load_cmusic as _load_cmusic_file,
    convert_pkl_to_cmusic as _convert_pkl_to_cmusic,
)


class ExportMixin:
    """File open/save, PDF/JPG/split-JPG exports, screenshots, batch operations, and PKL serialization."""

    def _run_parallel_pages(self, pages, worker_fn, max_workers=None):
        """Execute worker_fn(page_index) across pages in parallel when >1 page, preserving order."""
        page_list = list(pages)
        if not page_list:
            return []
        if len(page_list) == 1:
            return [worker_fn(page_list[0])]
        if getattr(self, "image_processor", None) is not None and hasattr(self.image_processor, "_ensure_caches"):
            self.image_processor._ensure_caches()
        orig_cv_threads = cv.getNumThreads()
        cv.setNumThreads(1)
        try:
            workers = max_workers or min(len(page_list), max(2, (os.cpu_count() or 4)))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                return list(executor.map(worker_fn, page_list))
        finally:
            cv.setNumThreads(orig_cv_threads)

    def _dialog_initial_dir(self, fallback=None):
        getter = getattr(self, "_get_initial_dir", None)
        if callable(getter):
            return getter(fallback)
        return fallback or getattr(self, "dirname", ".")

    def _note_dialog_path(self, path):
        remember = getattr(self, "_remember_dir", None)
        if callable(remember) and path:
            remember(path)

    def open_pdf(self, file_path=""):
        if not file_path:
            file_path = filedialog.askopenfilename(
                title="Open PDF File",
                initialdir=self._dialog_initial_dir("/media/huey/Windows/Cheat music updates"),
                filetypes=[("PDF Files", "*.pdf")],
            )
        if file_path:
            self._note_dialog_path(file_path)
            self.config(cursor="watch")
            self._set_status("Loading PDF...")
            self.update_idletasks()
            try:
                self.file_name = os.path.splitext(os.path.basename(file_path))[0]
                self.current_file_path = os.path.abspath(file_path)
                self._reset_splice_marks()
                print("Filename: ", self.file_name)
                self.num_pages = PDFtoImages.filename_to_images(self.dirname, file_path)
                self.image_processor = ImageProcessing(self.dirname, file_path, self.num_pages)
                self.image_index = 0
                self._clear_current_feature()
                self._clear_undo_history()
                self._prompted_quarter_line_space = False
                self.get_colors_from_text_file(record_undo=False)
                self.draw_image_with_filters()
                self._set_status(f"Loaded {self.file_name}.pdf ({self.num_pages} pages)")
            finally:
                self.config(cursor="")
        else:
            print("no file selected")

    def save_pdf(self, pdf_path=""):
        if not self._has_pages():
            return
        if not pdf_path:
            pdf_path = filedialog.asksaveasfilename(
                initialdir=self._dialog_initial_dir(),
                filetypes=[("PDF", "*.pdf")],
                defaultextension=[("PDF", "*.pdf")],
                initialfile=self.file_name + "_cheatmusic.pdf",
            )
        if not pdf_path:
            print("no pdf selected")
            return
        self._note_dialog_path(pdf_path)
        filter_list = self._export_filter_flags()
        self.config(cursor="watch")
        self._set_status(f"Exporting {self.num_pages} PDF page(s) in parallel...")
        self.update_idletasks()
        try:
            def _render_page(i):
                bgr = self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1)
                return Image.fromarray(cv.cvtColor(bgr, cv.COLOR_BGR2RGB))

            images = self._run_parallel_pages(range(self.num_pages), _render_page)
            if images:
                images[0].save(pdf_path, "PDF", resolution=100.0, save_all=True, append_images=images[1:])
                self._set_status(f"PDF saved: {pdf_path}")
        finally:
            self.config(cursor="")

    def save_pdf_with_cover_page(self, pdf_path=""):
        if not self._has_pages():
            return
        if not pdf_path:
            pdf_path = filedialog.asksaveasfilename(
                initialdir=self._dialog_initial_dir(),
                filetypes=[("PDF", "*.pdf")],
                defaultextension=[("PDF", "*.pdf")],
                initialfile=self.file_name + "_cheatmusic.pdf",
            )
        if not pdf_path:
            print("no pdf selected")
            return
        self._note_dialog_path(pdf_path)
        images = []
        filter_list = self._export_filter_flags()
        cover_path = get_bundled_asset_path("cover_page.jpg", self.dirname)
        if cover_path and os.path.isfile(cover_path):
            try:
                with Image.open(cover_path) as cov:
                    cov_rgb = cov.convert("RGB").resize(
                        (self.image_processor.image_widths[0], self.image_processor.image_heights[0]),
                        Image.Resampling.LANCZOS,
                    )
                    images.append(cov_rgb)
            except Exception as e:
                print(f"Warning: could not load cover_page.jpg from {cover_path}: {e}")
        else:
            print(f"Warning: cover_page.jpg not found (checked {cover_path}); exporting PDF without cover page")
        self.config(cursor="watch")
        self._set_status(f"Exporting {self.num_pages} PDF page(s) in parallel...")
        self.update_idletasks()
        try:
            def _render_page(i):
                bgr = self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1)
                return Image.fromarray(cv.cvtColor(bgr, cv.COLOR_BGR2RGB))

            images.extend(self._run_parallel_pages(range(self.num_pages), _render_page))
            if images:
                images[0].save(pdf_path, "PDF", resolution=100.0, save_all=True, append_images=images[1:])
                self._set_status(f"PDF saved: {pdf_path}")
        finally:
            self.config(cursor="")

    def open_jpg(self, folder_path=""):
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Open Folder of JPG", initialdir=self._dialog_initial_dir(self.dirname))
        if folder_path:
            self._note_dialog_path(folder_path)
            self.file_name = os.path.basename(os.path.normpath(folder_path))
            self.current_file_path = os.path.abspath(folder_path)
            self._reset_splice_marks()
            print("Folder name: ", self.file_name)
            jpg_files = [fn for fn in os.listdir(folder_path) if fn.lower().endswith(".jpg")]
            jpg_files.sort()
            self.num_pages = len(jpg_files)
            if len(jpg_files) == 0:
                self._set_status("No .jpg files found in folder")
                return
            self.config(cursor="watch")
            self._set_status(f"Loading {self.num_pages} JPG pages...")
            self.update_idletasks()
            try:
                os.makedirs(os.path.join(self.dirname, 'SheetsMusic'), exist_ok=True)
                def _copy_jpg(i):
                    src_jpg = os.path.join(folder_path, jpg_files[i])
                    dst_jpg = os.path.join(self.dirname, 'SheetsMusic', 'page' + str(i) + '.jpg')
                    with Image.open(src_jpg) as pil_img:
                        pil_img.convert("RGB").save(dst_jpg, "JPEG", quality=95)
                self._run_parallel_pages(range(self.num_pages), _copy_jpg)
                self.image_processor = ImageProcessing(self.dirname, folder_path, self.num_pages)
                self.image_index = 0
                self._clear_current_feature()
                self._clear_undo_history()
                self._prompted_quarter_line_space = False
                self.get_colors_from_text_file(record_undo=False)
                self.draw_image_with_filters()
                self._set_status(f"Loaded {self.num_pages} JPG pages from {self.file_name}")
            finally:
                self.config(cursor="")
        else:
            print("no folder selected")

    def save_jpg(self, folder_path=""):
        if not self._has_pages():
            return
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Select a Folder", initialdir=self._dialog_initial_dir())
        if not folder_path:
            print("no folder selected")
            return
        self._note_dialog_path(folder_path)
        os.makedirs(folder_path, exist_ok=True)
        filter_list = self._export_filter_flags()
        self.config(cursor="watch")
        self._set_status(f"Saving {self.num_pages} JPG page(s) in parallel...")
        self.update_idletasks()
        try:
            def _save_page(i):
                image = cv.cvtColor(self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1), cv.COLOR_BGR2RGB)
                file_path = os.path.join(folder_path, f"{self.file_name}_{i}.jpg")
                Image.fromarray(image).convert("RGB").save(file_path, "JPEG", quality=100)
            self._run_parallel_pages(range(self.num_pages), _save_page)
            self._set_status(f"JPGs saved to {folder_path}")
        finally:
            self.config(cursor="")

    def take_screenshot(self, event=None):
        """Crop the full-resolution color image to match the current viewport and save as <filename>_<count>.jpg."""
        if not self._has_pages():
            return
        base_name = self.file_name.strip() if self.file_name else "screenshot"
        if base_name != self._screenshot_file_name:
            self._screenshot_file_name = base_name
            self.screenshot_count = 0

        filter_list = self._export_filter_flags()
        bgr = self.image_processor.draw_image_without_writing(
            filter_list,
            self.image_index,
            False,
            False,
            self.eye_comfort_mode.get(),
            None,
            1,
        )
        rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        scale = self.scale if self.scale > 0 else 1.0
        view_w = self.canvas.winfo_width()
        view_h = self.canvas.winfo_height()
        cx0 = self.canvas.canvasx(0)
        cy0 = self.canvas.canvasy(0)
        cx1 = self.canvas.canvasx(view_w)
        cy1 = self.canvas.canvasy(view_h)
        x0 = max(0, min(w, int(round(cx0 / scale))))
        y0 = max(0, min(h, int(round(cy0 / scale))))
        x1 = max(0, min(w, int(round(cx1 / scale))))
        y1 = max(0, min(h, int(round(cy1 / scale))))
        if x1 <= x0 or y1 <= y0:
            x0, y0, x1, y1 = 0, 0, w, h

        cropped = rgb[y0:y1, x0:x1]
        out_dir = os.path.join(self.dirname, "Screenshots")
        os.makedirs(out_dir, exist_ok=True)
        file_path = os.path.join(out_dir, f"{base_name}_{self.screenshot_count}.jpg")
        Image.fromarray(cropped).convert("RGB").save(file_path, "JPEG", quality=100)
        print(f"Saved screenshot: {file_path} (crop: [{x0}:{x1}, {y0}:{y1}])")
        self._set_status(f"Saved screenshot: {os.path.basename(file_path)}")
        self.screenshot_count += 1

    def take_first_grand_staff_screenshot(self, event=None):
        """Crop the current page's color image from y=0 down to the bottom of the 2nd region border and save as Screenshots/<filename>.jpg."""
        if not self._has_pages():
            return
        page_idx = self.image_index
        regions = self.image_processor.regions[page_idx]
        if not regions:
            self.generate_regions_keeping_staff_line_groups(page_idx)
            regions = self.image_processor.regions[page_idx] or []

        filter_list = self._export_filter_flags()
        bgr = self.image_processor.draw_image_without_writing(
            filter_list,
            page_idx,
            False,
            False,
            self.eye_comfort_mode.get(),
            None,
            1,
        )
        rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]

        distinct_bottoms = sorted({r.bottomright[1] for r in regions})
        if len(distinct_bottoms) >= 2:
            crop_bottom = distinct_bottoms[1]
        elif len(distinct_bottoms) == 1:
            crop_bottom = distinct_bottoms[0]
        else:
            print(f"Warning: no regions found on page {page_idx}; saving full page height")
            crop_bottom = h
        crop_bottom = max(1, min(h, int(crop_bottom)))

        base_name = self.file_name.strip() if self.file_name else "screenshot"
        if base_name != self._screenshot_file_name:
            self._screenshot_file_name = base_name
            self.screenshot_count = 0
        out_dir = os.path.join(self.dirname, "Screenshots")
        os.makedirs(out_dir, exist_ok=True)
        file_path = os.path.join(out_dir, f"{base_name}_{self.screenshot_count}.jpg")
        Image.fromarray(rgb[:crop_bottom, :w]).convert("RGB").save(file_path, "JPEG", quality=100)
        print(f"Saved screenshot ({w}x{crop_bottom}): {file_path}")
        self._set_status(f"Saved screenshot: {os.path.basename(file_path)}")
        self.screenshot_count += 1

    @staticmethod
    def _clamp_crop_box(x1, y1, x2, y2, img_w, img_h):
        """Return a valid integer Pillow crop box (left, upper, right, lower) or None if empty/inverted."""
        lx = max(0, min(img_w, int(round(x1))))
        ty = max(0, min(img_h, int(round(y1))))
        rx = max(0, min(img_w, int(round(x2))))
        by = max(0, min(img_h, int(round(y2))))
        if rx <= lx or by <= ty:
            return None
        return (lx, ty, rx, by)

    def _get_region_barlines_and_ysplits(self, page_index):
        """Return (barlines_rows, y_split_values) for by-region JPG splitting, safely sorted and clamped."""
        ip = self.image_processor
        img_h = ip.image_heights[page_index]
        if ip.is_list_iterable(ip.barlines[page_index]):
            ip.sort_barlines(page_index)
        raw_rows = ip.barlines_2d[page_index] or []
        barlines = [sorted(row, key=lambda b: b.center[0]) for row in raw_rows if row]
        if not barlines:
            return [], []

        top, bottom = self._get_page_note_bounds(page_index)
        first_row_top = min(b.topleft[1] for b in barlines[0])
        last_row_bottom = max(b.bottomright[1] for b in barlines[-1])
        top = max(0, min(top, first_row_top))
        bottom = min(img_h, max(bottom, last_row_bottom))

        y_split_values = [top]
        for j in range(len(barlines) - 1):
            y_cur = sum(b.center[1] for b in barlines[j]) / len(barlines[j])
            y_nxt = sum(b.center[1] for b in barlines[j + 1]) / len(barlines[j + 1])
            y_mid = (y_cur + y_nxt) / 2.0
            y_split_values.append(max(y_split_values[-1], min(img_h, y_mid)))
        y_split_values.append(max(y_split_values[-1], bottom))
        return barlines, y_split_values

    def save_jpg_split_up(self, folder_path=""):
        if not self._has_pages():
            return
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Select a Folder", initialdir=self._dialog_initial_dir())
        if not folder_path:
            print("no folder selected")
            return
        self._note_dialog_path(folder_path)
        os.makedirs(folder_path, exist_ok=True)
        filter_list = self._export_filter_flags()

        def _process_page(i):
            print("save jpg page", i)
            staff_lines = self.image_processor.staff_lines[i]
            if not staff_lines:
                print("No staff lines on page", i)
                return
            image = cv.cvtColor(self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1), cv.COLOR_BGR2RGB)
            img = Image.fromarray(image).convert("RGB")
            img_w, img_h = img.size
            mid_x = img_w / 2
            ordered_sl = sorted(staff_lines, key=lambda sl: sl.calculate_y(mid_x))
            y_split_values = [0]
            for j in range(19, len(ordered_sl) - 1, 20):
                y = (ordered_sl[j].calculate_y(mid_x) + ordered_sl[j + 1].calculate_y(mid_x)) / 2
                y_split_values.append(max(y_split_values[-1], min(img_h, y)))
            y_split_values.append(img_h)
            for j in range(len(y_split_values) - 1):
                box = self._clamp_crop_box(0, y_split_values[j], img_w, y_split_values[j + 1], img_w, img_h)
                if box is None:
                    continue
                file_path = os.path.join(folder_path, f"{self.file_name}_{i}_{j}.jpg")
                img.crop(box).save(file_path, "JPEG", quality=100)

        self._run_parallel_pages(range(self.num_pages), _process_page)
        self._set_status(f"Split JPGs saved to {folder_path}")

    def save_jpg_split_up_single(self, folder_path=""):
        if not self._has_pages():
            return
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Select a Folder", initialdir=self._dialog_initial_dir())
        if not folder_path:
            print("no folder selected")
            return
        self._note_dialog_path(folder_path)
        os.makedirs(folder_path, exist_ok=True)
        filter_list = self._export_filter_flags()

        def _process_page(i):
            print("save jpg page", i)
            staff_lines = self.image_processor.staff_lines[i]
            if not staff_lines:
                print("No staff lines on page", i)
                return
            image = cv.cvtColor(self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1), cv.COLOR_BGR2RGB)
            img = Image.fromarray(image).convert("RGB")
            img_w, img_h = img.size
            top, bottom = self._get_page_note_bounds(i)

            mid_x = img_w / 2
            ordered_sl = sorted(staff_lines, key=lambda sl: sl.calculate_y(mid_x))
            first_y = ordered_sl[0].calculate_y(mid_x)
            last_y = ordered_sl[-1].calculate_y(mid_x)
            if top > first_y:
                top = first_y
            padding = 20
            top = max(0, top - padding)
            y_split_values = [top]
            for j in range(9, len(ordered_sl) - 1, 10):
                y = (ordered_sl[j].calculate_y(mid_x) + ordered_sl[j + 1].calculate_y(mid_x)) / 2
                y_split_values.append(max(y_split_values[-1], min(img_h, y)))
            if bottom < last_y:
                bottom = last_y
            bottom = min(img_h, bottom + padding)
            y_split_values.append(max(y_split_values[-1], bottom))

            for j in range(len(y_split_values) - 1):
                box = self._clamp_crop_box(0, y_split_values[j], img_w, y_split_values[j + 1], img_w, img_h)
                if box is None:
                    continue
                file_path = os.path.join(folder_path, f"{self.file_name}_{i}_{j}.jpg")
                img.crop(box).save(file_path, "JPEG", quality=100)

        self._run_parallel_pages(range(self.num_pages), _process_page)
        self._set_status(f"Split JPGs saved to {folder_path}")

    def save_jpg_split_up_by_region(self, folder_path=""):
        if not self._has_pages():
            return
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Select a Folder", initialdir=self._dialog_initial_dir())
        if not folder_path:
            print("no folder selected")
            return
        self._note_dialog_path(folder_path)
        os.makedirs(folder_path, exist_ok=True)
        filter_list = self._export_filter_flags()

        def _process_page(i):
            print("save jpg page", i)
            barlines, y_split_values = self._get_region_barlines_and_ysplits(i)
            if not barlines:
                print("No barlines on page", i)
                return
            image = cv.cvtColor(self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1), cv.COLOR_BGR2RGB)
            img = Image.fromarray(image).convert("RGB")
            img_w, img_h = img.size

            regions = []
            for j in range(len(barlines)):
                x_start = 0
                for k in range(len(barlines[j])):
                    x1, y1 = x_start, y_split_values[j]
                    x2, y2 = barlines[j][k].center[0], y_split_values[j + 1]
                    if x2 <= x1:
                        continue
                    x_start = x2
                    regions.append([x1, y1, x2, y2])

            saved_idx = 0
            for x1, y1, x2, y2 in regions:
                box = self._clamp_crop_box(x1, y1, x2, y2, img_w, img_h)
                if box is None:
                    continue
                file_path = os.path.join(folder_path, f"{self.file_name}_{i}_{saved_idx}.jpg")
                img.crop(box).save(file_path, "JPEG", quality=100)
                saved_idx += 1

        self._run_parallel_pages(range(self.num_pages), _process_page)
        self._set_status(f"Region JPGs saved to {folder_path}")

    def save_jpg_split_up_by_region_fifths(self, folder_path=""):
        if not self._has_pages():
            return
        if not folder_path:
            folder_path = filedialog.askdirectory(title="Select a Folder", initialdir=self._dialog_initial_dir())
        if not folder_path:
            print("no folder selected")
            return
        self._note_dialog_path(folder_path)
        os.makedirs(folder_path, exist_ok=True)
        filter_list = self._export_filter_flags()

        def _process_page(i):
            print("save jpg page", i)
            barlines, y_split_values = self._get_region_barlines_and_ysplits(i)
            if not barlines:
                print("No barlines on page", i)
                return
            image = cv.cvtColor(self.image_processor.draw_image_without_writing(filter_list, i, False, False, False, None, 1), cv.COLOR_BGR2RGB)
            img = Image.fromarray(image).convert("RGB")
            img_w, img_h = img.size

            regions = []
            for j in range(len(barlines)):
                x_start = 0
                for k in range(len(barlines[j])):
                    x1, y1 = x_start, y_split_values[j]
                    x2, y2 = barlines[j][k].center[0], y_split_values[j + 1]
                    if x2 <= x1:
                        continue
                    if (x2 - x_start) / img_w < 0.20 and k < len(barlines[j]) - 1:
                        continue
                    x_start = x2
                    regions.append([x1, y1, x2, y2])

            saved_idx = 0
            for x1, y1, x2, y2 in regions:
                box = self._clamp_crop_box(x1, y1, x2, y2, img_w, img_h)
                if box is None:
                    continue
                file_path = os.path.join(folder_path, f"{self.file_name}_{i}_{saved_idx}.jpg")
                img.crop(box).save(file_path, "JPEG", quality=100)
                saved_idx += 1

        self._run_parallel_pages(range(self.num_pages), _process_page)
        self._set_status(f"Region JPGs saved to {folder_path}")


    def batch_save_pdf(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic / .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic / .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                low = filename.lower()
                if low.endswith('.cmusic') or low.endswith('.pkl'):
                    ann_path = os.path.join(dirpath, filename)
                    self.load_annotations(ann_path)

                    stem = os.path.splitext(filename)[0]
                    pdf_path = os.path.join(dirpath, stem + "_cheatmusic.pdf")
                    self.save_pdf(pdf_path)

    def batch_save_pdf_with_cover_page(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic / .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic / .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                low = filename.lower()
                if low.endswith('.cmusic') or low.endswith('.pkl'):
                    ann_path = os.path.join(dirpath, filename)
                    self.load_annotations(ann_path)

                    stem = os.path.splitext(filename)[0]
                    pdf_path = os.path.join(dirpath, stem + "_cheatmusic.pdf")
                    self.save_pdf_with_cover_page(pdf_path)


    def batch_save_jpg(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic / .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic / .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                low = filename.lower()
                if low.endswith('.cmusic') or low.endswith('.pkl'):
                    ann_path = os.path.join(dirpath, filename)
                    self.load_annotations(ann_path)

                    stem = os.path.splitext(filename)[0]
                    folder_name = os.path.join(dirpath, stem)
                    os.makedirs(folder_name, exist_ok=True)
                    self.save_jpg(folder_name)

    def batch_save_jpg_split_up(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic / .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic / .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                low = filename.lower()
                if low.endswith('.cmusic') or low.endswith('.pkl'):
                    ann_path = os.path.join(dirpath, filename)
                    self.load_annotations(ann_path)

                    stem = os.path.splitext(filename)[0]
                    folder_name = os.path.join(dirpath, stem)
                    os.makedirs(folder_name, exist_ok=True)
                    self.save_jpg_split_up(folder_name)

    def batch_convert_pkl_to_cmusic(self, root_dir=""):
        """Recursively convert all .pkl files in root_dir to .cmusic archives."""
        if root_dir == "":
            root_dir = filedialog.askdirectory(
                title="Select Root Folder to convert .pkl files to .cmusic",
                initialdir=self._dialog_initial_dir(),
            )
            if not root_dir:
                print("Folder selection cancelled.")
                return
        self._note_dialog_path(root_dir)
        pkl_files = []
        for dirpath, _dirnames, filenames in os.walk(root_dir):
            for filename in sorted(filenames):
                if filename.lower().endswith(".pkl"):
                    pkl_files.append(os.path.join(dirpath, filename))
        if not pkl_files:
            self._set_status("No .pkl files found in selected folder")
            messagebox.showinfo("Convert .pkl to .cmusic", "No .pkl files were found in the selected folder.")
            return

        self.config(cursor="watch")
        converted = 0
        errors = []
        try:
            total = len(pkl_files)
            for idx, pkl_path in enumerate(pkl_files, start=1):
                self._set_status(f"Converting {idx}/{total}: {os.path.basename(pkl_path)}...")
                self.update_idletasks()
                try:
                    out_path = _convert_pkl_to_cmusic(pkl_path)
                    print(f"Converted: {pkl_path} -> {out_path}")
                    converted += 1
                except Exception as exc:
                    print(f"Failed to convert {pkl_path}: {exc}")
                    errors.append((pkl_path, str(exc)))
            summary = f"Converted {converted}/{total} .pkl file(s) to .cmusic."
            if errors:
                summary += f"\n\n{len(errors)} file(s) failed (see console for details)."
            self._set_status(f"Converted {converted}/{total} .pkl file(s) to .cmusic")
            messagebox.showinfo("Convert .pkl to .cmusic", summary)
        finally:
            self.config(cursor="")

    def batch_save_first_grand_staff_jpg(self, root_dir=""):
        """
        Walk root_dir for .cmusic / .pkl files, open each one, crop page 0 from the top
        down to the bottom of the second vertical region border (first grand staff),
        and save as <current_filename>.jpg in the same folder.
        """
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic / .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic / .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return

        saved_count = 0
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in sorted(filenames):
                low = filename.lower()
                if not (low.endswith('.cmusic') or low.endswith('.pkl')):
                    continue
                ann_path = os.path.join(dirpath, filename)
                self.load_annotations(ann_path)
                if not self._has_pages():
                    print(f"Skipping {ann_path}: no pages loaded")
                    continue

                regions = self.image_processor.regions[0]
                if not regions:
                    self.generate_regions_keeping_staff_line_groups(0)
                    regions = self.image_processor.regions[0] or []

                filter_list = self._export_filter_flags()
                bgr = self.image_processor.draw_image_without_writing(
                    filter_list, 0, False, False, False, None, 1
                )
                rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
                h, w = rgb.shape[:2]

                distinct_bottoms = sorted({r.bottomright[1] for r in regions})
                if len(distinct_bottoms) >= 2:
                    crop_bottom = distinct_bottoms[1]
                elif len(distinct_bottoms) == 1:
                    crop_bottom = distinct_bottoms[0]
                else:
                    print(f"Warning: no regions found on page 0 of {ann_path}; saving full page height")
                    crop_bottom = h
                crop_bottom = max(1, min(h, int(crop_bottom)))

                base_name = self.file_name.strip() if self.file_name else os.path.splitext(filename)[0]
                out_path = os.path.join(dirpath, f"{base_name}.jpg")
                Image.fromarray(rgb[:crop_bottom, :w]).convert("RGB").save(out_path, "JPEG", quality=100)
                print(f"Saved first grand staff ({w}x{crop_bottom}): {out_path}")
                saved_count += 1
        print(f"Batch complete: saved {saved_count} first-grand-staff JPG(s)")
        self._set_status(f"Saved {saved_count} first-grand-staff JPG(s)")

    def batch_open_pkl_test(self, root_dir=""):
        #Stats todo
        #Note distrubtion
        #Note to barline ratio
        #Accidentals
        if root_dir == "":
            print("Please select the root folder to scan for .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        counts = {}
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                if filename.lower().endswith('.pkl'):
                    pkl_path = os.path.join(dirpath, filename)
                    print("pkl path", pkl_path)
                    self.load_binary(pkl_path)
                    for i in range(self.num_pages):
                        notes = self.image_processor.notes[i]
                        if self.image_processor.is_list_iterable(notes):
                            for note in notes:
                                letter = note.letter.lower() + note.accidental.lower()
                                if "natural" in letter:#remove naturals
                                    letter = letter[:1]
                                if letter in counts.keys():
                                    counts.update({letter: counts.get(letter) + 1})
                                else:
                                    counts.update({letter: 1})
                    print(counts)
                            
                    print("All pages loaded successfully")

    def batch_open_cmusic_test(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .cmusic files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .cmusic files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        counts = {}
        for dirpath, dirnames, filenames in os.walk(root_dir):
            for filename in filenames:
                if filename.lower().endswith('.cmusic'):
                    cmusic_path = os.path.join(dirpath, filename)
                    print("cmusic path", cmusic_path)
                    self.load_cmusic(cmusic_path)
                    for i in range(self.num_pages):
                        notes = self.image_processor.notes[i]
                        if self.image_processor.is_list_iterable(notes):
                            for note in notes:
                                letter = note.letter.lower() + note.accidental.lower()
                                if "natural" in letter:
                                    letter = letter[:1]
                                counts[letter] = counts.get(letter, 0) + 1
                    print(counts)
                    print("All pages loaded successfully")
    
    def batch_open_pkl_to_csv(self, outer_root_dir):
        #Stats todo
        #Note distrubtion
        #Note to barline ratio
        #Accidentals
        #if root_dir == "":
        #    print("Please select the root folder to scan for .pkl files")
        #    root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .pkl files")
        #    if not root_dir:
        #        print("\nFolder selection cancelled. Exiting.")
        #        return
        
        subdirectories = [entry.path for entry in os.scandir(outer_root_dir) if entry.is_dir()]
        print(subdirectories)
        for root_dir in subdirectories:
        #root_dir = outer_root_dir
            name = root_dir.split(' ')[-4].replace("compressed/", "")
            counts = {}
            for dirpath, dirnames, filenames in os.walk(root_dir):
            # dirpath: The path to the current directory
            # filenames: A list of files in the current directory
                for filename in filenames:
                    # Check if the file is a PKL (case-insensitive)
                    if filename.lower().endswith('.pkl'):
                        pkl_path = os.path.join(dirpath, filename)
                        print("pkl path", pkl_path)
                        self.load_binary(pkl_path)
                        for i in range(self.num_pages):
                            notes = self.image_processor.notes[i]
                            if self.image_processor.is_list_iterable(notes):
                                for note in notes:
                                    letter = note.letter.lower() + note.accidental.lower()
                                    if "natural" in letter:#remove naturals
                                        letter = letter[:1]
                                    if letter in counts.keys():
                                        counts.update({letter: counts.get(letter) + 1})
                                    else:
                                        counts.update({letter: 1})
                        #print(counts)
                                
                        print("All pages loaded successfully")
            self.to_csv(counts, root_dir, name)

    def pkl_list_to_pdf_with_cover_page(self, pkl_list):
        file_names = [line.strip() for line in pkl_list.splitlines() if line.strip()]
        print(file_names)
        for f in file_names:
            self.load_binary(f)
            out_dir = os.path.dirname(os.path.abspath(f))
            path = os.path.join(out_dir, self.file_name + "_cheatmusic.pdf")
            self.save_pdf_with_cover_page(path)

    
    def batch_save_compressed_pkl(self, root_dir=""):
        if root_dir == "":
            print("Please select the root folder to scan for .pkl files")
            root_dir = filedialog.askdirectory(title="Select Root Folder to scan for .pkl files")
            if not root_dir:
                print("\nFolder selection cancelled. Exiting.")
                return
        for dirpath, dirnames, filenames in os.walk(root_dir):
        # dirpath: The path to the current directory
        # filenames: A list of files in the current directory
            for filename in filenames:
                # Check if the file is a PDF (case-insensitive)
                if filename.lower().endswith('.pkl'):
                    pkl_path = os.path.join(dirpath, filename)
                    if "compressed" in filename:
                        print(pkl_path, "contains \"compressed\" in filename. skipping")
                        continue
                    self.load_binary(pkl_path)
                    #self.refresh_bw_images()#TODO remove this line
                    pkl_path = pkl_path[:-4] + "_compressed.pkl"
                    self.save_binary_without_gray_images_and_compress(pkl_path)
                    #self.save_binary_without_images(pkl_path)
                    self.load_binary(pkl_path)
                    print("Succesfully reloaded compressed pkl")


    def save_binary_without_gray_images_and_compress(self, path=""):
        if not self._has_pages():
            return
        if not path:
            path = filedialog.asksaveasfilename(
                initialdir=self._dialog_initial_dir(),
                filetypes=[("pkl", "*.pkl")],
                defaultextension=[("pkl", "*.pkl")],
                initialfile=self.file_name,
            )
        if not path:
            print("no filename")
            return
        self._note_dialog_path(path)
        color_images = list(self.image_processor.images)
        gray_images = list(self.image_processor.gray_images)
        bw_images = list(self.image_processor.bw_images)
        self.config(cursor="watch")
        self._set_status(f"Compressing {self.num_pages} page(s)...")
        self.update_idletasks()
        try:
            encode_param = [int(cv.IMWRITE_PNG_COMPRESSION), 3]

            def _encode_page(page_idx):
                _, enc_color = cv.imencode('.png', color_images[page_idx], encode_param)
                _, enc_bw = cv.imencode('.png', bw_images[page_idx], encode_param)
                return page_idx, enc_color, enc_bw

            encoded_color = [None] * self.num_pages
            encoded_bw = [None] * self.num_pages
            completed = 0
            with ThreadPoolExecutor() as executor:
                futures = [executor.submit(_encode_page, i) for i in range(self.num_pages)]
                for fut in as_completed(futures):
                    idx, enc_c, enc_b = fut.result()
                    encoded_color[idx] = enc_c
                    encoded_bw[idx] = enc_b
                    completed += 1
                    self._set_status(f"Compressing page {completed}/{self.num_pages}...")
                    self.update_idletasks()

            self.image_processor.images = encoded_color
            self.image_processor.gray_images = [None] * self.num_pages
            self.image_processor.bw_images = encoded_bw

            with open(path, "wb") as file:
                pickle.dump(self.image_processor, file)
                pickle.dump(self.file_name, file)
            self._set_status(f"Saved compressed: {path}")
        finally:
            self.image_processor.images = color_images
            self.image_processor.gray_images = gray_images
            self.image_processor.bw_images = bw_images
            self.config(cursor="")


    def save_cmusic(self, path=""):
        """Save annotations and page images to a portable .cmusic ZIP archive."""
        if not self._has_pages():
            return
        if not path:
            base = self.file_name or "untitled"
            initialfile = base if base.lower().endswith(".cmusic") else base + ".cmusic"
            path = filedialog.asksaveasfilename(
                initialdir=self._dialog_initial_dir(),
                filetypes=[("CheatMusic (.cmusic)", "*.cmusic")],
                defaultextension=".cmusic",
                initialfile=initialfile,
            )
        if not path:
            print("no filename")
            return
        if not path.lower().endswith(".cmusic"):
            path += ".cmusic"
        base_name = os.path.basename(path)
        self.file_name = base_name[:-7] if base_name.lower().endswith(".cmusic") else os.path.splitext(base_name)[0]
        self._note_dialog_path(path)
        self.config(cursor="watch")
        self._set_status(f"Saving {self.num_pages} page(s) to .cmusic...")
        self.update_idletasks()
        try:
            def _progress(completed, total):
                self._set_status(f"Saving page {completed}/{total}...")
                self.update_idletasks()

            _save_cmusic_file(path, self.image_processor, self.file_name, progress_cb=_progress)
            self.current_file_path = os.path.abspath(path)
            self._set_status(f"Saved: {os.path.basename(path)}")
        finally:
            self.config(cursor="")

    @staticmethod
    def _format_page_list(pages):
        """Format a sorted list of 0-based page indices into compact spans like '0-2, 5, 7-8'."""
        if not pages:
            return ""
        spans = []
        start = prev = pages[0]
        for p in pages[1:]:
            if p == prev + 1:
                prev = p
            else:
                spans.append(f"{start}" if start == prev else f"{start}-{prev}")
                start = prev = p
        spans.append(f"{start}" if start == prev else f"{start}-{prev}")
        return ", ".join(spans)

    @staticmethod
    def _find_range_coverage_issues(ranges, num_pages):
        """Return (missing_pages, overlapping_pages) across 0..num_pages-1."""
        page_counts = [0] * num_pages
        for start, end in ranges:
            s, e = (start, end) if start <= end else (end, start)
            for p in range(s, e + 1):
                page_counts[p] += 1
        missing = [p for p, c in enumerate(page_counts) if c == 0]
        overlapping = [p for p, c in enumerate(page_counts) if c > 1]
        return missing, overlapping

    def split_annotations_from_splice_ranges(self, parent_dir=""):
        """Split the current annotations into multiple .cmusic files using marked Alt+B / Alt+E ranges."""
        if not self._has_pages():
            messagebox.showinfo("Split Annotations", "No document is currently loaded.")
            return
        ranges = list(getattr(self, "_splice_ranges", None) or [])
        if not ranges:
            messagebox.showinfo(
                "Split Annotations",
                "No Alt+B / Alt+E ranges have been marked yet.\n\n"
                "Press Alt+B on the start page and Alt+E on the end page for each section you want to split.",
            )
            return
        pending_start = getattr(self, "_splice_start_page", None)
        if pending_start is not None:
            proceed = messagebox.askyesno(
                "Unfinished Splice Mark",
                f"You pressed Alt+B on page {pending_start} without a matching Alt+E.\n\n"
                f"Continue splitting with the {len(ranges)} completed range(s)?",
            )
            if not proceed:
                return

        for start, end in ranges:
            if start < 0 or end < 0 or start >= self.num_pages or end >= self.num_pages:
                messagebox.showerror(
                    "Invalid Splice Range",
                    f"Range {start}-{end} is out of bounds for this {self.num_pages}-page document.",
                )
                return

        missing_pages, overlapping_pages = self._find_range_coverage_issues(ranges, self.num_pages)
        if missing_pages or overlapping_pages:
            issue_lines = []
            if missing_pages:
                issue_lines.append(
                    f"Missing page(s) ({len(missing_pages)}): {self._format_page_list(missing_pages)}"
                )
            if overlapping_pages:
                issue_lines.append(
                    f"Overlapping page(s) ({len(overlapping_pages)}): {self._format_page_list(overlapping_pages)}"
                )
            proceed = messagebox.askyesno(
                "Page Interval Warning",
                "The marked Alt+B / Alt+E page intervals have coverage issues:\n\n"
                + "\n".join(issue_lines)
                + "\n\nContinue splitting anyway?",
                icon="warning",
            )
            if not proceed:
                return

        if not parent_dir:
            parent_dir = filedialog.askdirectory(
                title="Select Folder to Save Split Annotations",
                initialdir=self._dialog_initial_dir(),
            )
        if not parent_dir:
            print("no folder selected")
            return
        self._note_dialog_path(parent_dir)

        raw_name = (self.file_name or "untitled").strip()
        if raw_name.lower().endswith(".cmusic"):
            raw_name = raw_name[:-7]
        folder_name = "".join("_" if ch in '\\/:*?"<>|' else ch for ch in raw_name).strip(".") or "untitled"
        out_dir = os.path.join(parent_dir, folder_name)

        self.config(cursor="watch")
        self._set_status(f"Splitting into {len(ranges)} .cmusic file(s)...")
        self.update_idletasks()
        try:
            def _progress(completed, total):
                self._set_status(f"Encoding page {completed}/{total} for split...")
                self.update_idletasks()

            saved_paths = _save_cmusic_page_ranges(
                self.image_processor,
                ranges,
                out_dir,
                folder_name,
                progress_cb=_progress,
            )
            for p in saved_paths:
                print(f"Saved split .cmusic: {p}")
            self._set_status(f"Saved {len(saved_paths)} split .cmusic file(s) to {out_dir}")
            messagebox.showinfo(
                "Split Annotations Complete",
                f"Saved {len(saved_paths)} split .cmusic file(s) to:\n{out_dir}",
            )
        except Exception as exc:
            print(f"Error splitting annotations: {exc}")
            messagebox.showerror("Split Annotations Failed", str(exc))
        finally:
            self.config(cursor="")

    def load_cmusic(self, file_path=""):
        """Open a .cmusic ZIP archive."""
        if not file_path:
            file_path = filedialog.askopenfilename(
                title="Open CheatMusic File",
                initialdir=self._dialog_initial_dir(),
                filetypes=[("CheatMusic (.cmusic)", "*.cmusic"), ("All Files", "*.*")],
            )
        if not file_path:
            print("no file selected")
            return
        self._note_dialog_path(file_path)
        print("filepath", file_path)
        self.config(cursor="watch")
        self._set_status(f"Loading {os.path.basename(file_path)}...")
        self.update_idletasks()
        try:
            self.dirname = self._get_app_dir()
            ip, file_name = _load_cmusic_file(file_path, self.dirname, write_sheet_jpgs=True)
            self.image_processor = ip
            self.file_name = file_name
            self.current_file_path = os.path.abspath(file_path)
            self._reset_splice_marks()
            self.num_pages = ip.num_pages
            self.image_index = 0
            self._prompted_quarter_line_space = False
            self.image_processor.invalidate_page_cache()
            self._clear_current_feature()
            self._clear_undo_history()
            self.get_colors_from_text_file(record_undo=False)
            self.draw_image_with_filters()
            self._set_status(f"Loaded {os.path.basename(file_path)} ({self.num_pages} pages)")
        finally:
            self.config(cursor="")

    def load_annotations(self, file_path=""):
        """Open either a .cmusic archive or a legacy .pkl annotation file."""
        if not file_path:
            file_path = filedialog.askopenfilename(
                title="Open Annotations (.cmusic / .pkl)",
                initialdir=self._dialog_initial_dir(),
                filetypes=[
                    ("CheatMusic Files", "*.cmusic *.pkl"),
                    ("CheatMusic (.cmusic)", "*.cmusic"),
                    ("Legacy PKL (.pkl)", "*.pkl"),
                ],
            )
        if not file_path:
            print("no file selected")
            return
        if file_path.lower().endswith(".cmusic"):
            self.load_cmusic(file_path)
        else:
            self.load_binary(file_path)

    def load_binary(self, file_path=""):
        if not file_path:
            file_path = filedialog.askopenfilename(
                title="Open pkl File",
                initialdir=self._dialog_initial_dir("/media/huey/Windows/Cheat music updates"),
                filetypes=[("pkl files", "*.pkl")],
            )
        if not file_path:
            print("no file selected")
            return
        self._note_dialog_path(file_path)
        print("filepath", file_path)
        self.config(cursor="watch")
        self._set_status(f"Loading {os.path.basename(file_path)}...")
        self.update_idletasks()
        try:
            with open(file_path, "rb") as file:
                print("open", file_path)
                self.image_processor = pickle.load(file)
                load_images = "None"
                if not self.image_processor.images or self.image_processor.images[0] is None:#if there are no images in the pkl file
                    load_images = "All"
                elif not self.image_processor.gray_images or self.image_processor.gray_images[0] is None:#if there are color images but no gray images
                    load_images = "gray"
                self.file_name = pickle.load(file)
                self.current_file_path = os.path.abspath(file_path)
                self._reset_splice_marks()
                self.num_pages = self.image_processor.num_pages
                self.image_index = 0
                self._prompted_quarter_line_space = False
                self.dirname = self._get_app_dir()
                self.image_processor.dirname = self.dirname
                self.image_processor.images_filenames = []
                self.image_processor.annotated_images_filenames = []
                if load_images == "All":#pkl file does not contain any images
                    print("Pkl file does not contain any images")
                    for i in range(self.num_pages):
                        self.image_processor.images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'page' + str(i) + '.jpg'))
                        self.image_processor.annotated_images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'Annotated', 'annotated' + str(i) + '.png'))
                        self.image_processor.images[i] = cv.imread(self.image_processor.images_filenames[i], cv.IMREAD_COLOR)
                        height, width = self.image_processor.images[i].shape[:2]
                        if height != self.image_processor.image_heights[i] or width != self.image_processor.image_widths[i]:
                            print("Error. Image dimensions do not match")
                        self.image_processor.gray_images[i] = cv.cvtColor(self.image_processor.images[i], cv.COLOR_BGR2GRAY)
                        self.image_processor.bw_images[i] = cv.threshold(self.image_processor.gray_images[i], 210, 255, cv.THRESH_BINARY)[1]

                elif load_images == "gray":#pkl file only contains the color and bw image both compressed, but not the gray image
                    print("Pkl file has compressed color image and bw image, but not gray images")
                    os.makedirs(os.path.join(self.dirname, 'SheetsMusic', 'Annotated'), exist_ok=True)
                    for i in range(self.num_pages):
                        self.image_processor.images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'page' + str(i) + '.jpg'))
                        self.image_processor.annotated_images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'Annotated', 'annotated' + str(i) + '.png'))
                    if not self.image_processor.gray_images or len(self.image_processor.gray_images) < self.num_pages:
                        self.image_processor.gray_images = [None] * self.num_pages

                    def _decode_page(i):
                        img = cv.imdecode(self.image_processor.images[i], cv.IMREAD_COLOR)
                        gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
                        bw = cv.imdecode(self.image_processor.bw_images[i], cv.IMREAD_GRAYSCALE)
                        cv.imwrite(self.image_processor.images_filenames[i], img)
                        self.image_processor.images[i] = img
                        self.image_processor.gray_images[i] = gray
                        self.image_processor.bw_images[i] = bw

                    self._run_parallel_pages(range(self.num_pages), _decode_page)
                else:#pkl file contains all images. For old .pkl files
                    print("Pkl file contains all images")
                    for i in range(self.num_pages):
                        self.image_processor.images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'page' + str(i) + '.jpg'))
                        self.image_processor.annotated_images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'Annotated', 'annotated' + str(i) + '.png'))
                        cv.imwrite(self.image_processor.images_filenames[i], self.image_processor.images[i])

                self.image_processor.invalidate_page_cache()
                self._clear_current_feature()
                self._clear_undo_history()
                self.get_colors_from_text_file(record_undo=False)
                self.draw_image_with_filters()
                self._set_status(f"Loaded {os.path.basename(file_path)} ({self.num_pages} pages)")
        finally:
            self.config(cursor="")

   
    '''
    def load_binary_without_images(self):
        if file_path == "":
            file_path = filedialog.askopenfilename(title="Open pkl File", initialdir=self.dirname, filetypes=[("pkl files", "*.pkl")])  # TODO initialdir
        if file_path == "":
            print("no file selected")
            return
        with open(file_path, "rb") as file:
            print("open", file_path)
            self.image_processor = pickle.load(file)
            self.file_name = pickle.load(file)
            self.num_pages = self.image_processor.num_pages
            self.image_index = 0
            self.dirname = self._get_app_dir()
            self.image_processor.dirname = self.dirname
            self.image_processor.images_filenames = []
            self.image_processor.annotated_images_filenames = []
            # Read the images
            for i in range(self.num_pages):
                self.image_processor.images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'page' + str(i) + '.jpg'))
                self.image_processor.annotated_images_filenames.append(os.path.join(self.dirname, 'SheetsMusic', 'Annotated', 'annotated' + str(i) + '.png'))
                self.image_processor.images[i] = cv.imread(self.image_processor.images_filenames[i], cv.IMREAD_COLOR)
            self.get_colors_from_text_file()
            self.draw_image_with_filters()
    '''
