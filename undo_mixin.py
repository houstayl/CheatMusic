import gc
import os
import pickle
import tkinter as tk
from tkinter import ttk
import cv2 as cv


class UndoMixin:
    """Comprehensive multi-step undo/redo history for ImageEditor."""

    def _clear_undo_history(self):
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._filter_error_pages_cache = None
        self._current_error_clusters = []
        self._error_nav_index = -1
        self._clear_error_focus_rect()

    def _get_selected_feature_ref(self):
        if self.current_feature is None or not self._has_pages():
            return None
        f = self.current_feature
        arr_map = self.image_processor.array_types_dict
        if f.type in arr_map:
            page_list = arr_map[f.type][self.image_index]
            if page_list:
                for idx, item in enumerate(page_list):
                    if item is f:
                        return (self.image_index, f.type, idx)
        return None

    def _capture_undo_snapshot(self, label, pages, include_images=False, include_colors=False):
        ip = self.image_processor
        norm_pages = sorted({int(p) for p in pages if 0 <= int(p) < self.num_pages})
        page_blobs = {}
        page_images = {}
        page_images_bytes = 0
        for p in norm_pages:
            # Pickle all 9 page lists together so shared object identity (notes/accidentals <-> regions) is preserved
            page_blobs[p] = pickle.dumps(
                (
                    ip.staff_lines[p],
                    ip.treble_clefs[p],
                    ip.bass_clefs[p],
                    ip.all_clefs[p],
                    ip.barlines[p],
                    ip.barlines_2d[p],
                    ip.accidentals[p],
                    ip.notes[p],
                    ip.regions[p],
                ),
                protocol=pickle.HIGHEST_PROTOCOL,
            )
            if include_images:
                img_c = ip.images[p].copy() if ip.images[p] is not None else None
                img_g = ip.gray_images[p].copy() if ip.gray_images[p] is not None else None
                img_b = ip.bw_images[p].copy() if ip.bw_images[p] is not None else None
                page_images[p] = (
                    img_c,
                    img_g,
                    img_b,
                    ip.image_widths[p],
                    ip.image_heights[p],
                )
                for arr in (img_c, img_g, img_b):
                    if arr is not None and hasattr(arr, "nbytes"):
                        page_images_bytes += int(arr.nbytes)
        blob_bytes = sum(len(b) for b in page_blobs.values())
        return {
            "label": label,
            "pages": norm_pages,
            "include_images": include_images,
            "include_colors": include_colors,
            "page_blobs": page_blobs,
            "page_images": page_images if include_images else None,
            "image_bytes": page_images_bytes,
            "blob_bytes": blob_bytes,
            "colors": dict(ip.letter_colors) if include_colors else None,
            "page_index": self.image_index,
            "selected_ref": self._get_selected_feature_ref(),
        }

    def _push_undo_state(self, label, pages=None, include_images=False, include_colors=False):
        if not self._has_pages():
            return
        if pages is None:
            pages = [self.image_index]
        if len(pages) > 1 or self.only_show_this_note_type.get() == "tie_errors":
            self._filter_error_pages_cache = None
        snap = self._capture_undo_snapshot(label, pages, include_images=include_images, include_colors=include_colors)
        self._undo_stack.append(snap)
        self._redo_stack.clear()
        evicted_bytes = 0
        if len(self._undo_stack) > self._max_undo_steps:
            old = self._undo_stack.pop(0)
            evicted_bytes += old.get("image_bytes", 0)
        if include_images:
            # Enforce both count and 256 MB total RAM budget across image undo snapshots
            # (always keep at least the newest 1).
            max_img_ram = getattr(self, "_max_image_undo_bytes", 256 * 1024 * 1024)
            while True:
                img_indices = [idx for idx, s in enumerate(self._undo_stack) if s["include_images"]]
                total_img_bytes = sum(self._undo_stack[idx].get("image_bytes", 0) for idx in img_indices)
                if len(img_indices) <= 1:
                    break
                if len(img_indices) <= self._max_image_undo_steps and total_img_bytes <= max_img_ram:
                    break
                old = self._undo_stack.pop(img_indices[0])
                evicted_bytes += old.get("image_bytes", 0)
        # Enforce 128 MB total RAM budget across pickled feature snapshots (always keep newest 1).
        max_blob_ram = getattr(self, "_max_blob_undo_bytes", 128 * 1024 * 1024)
        while len(self._undo_stack) > 1 and sum(s.get("blob_bytes", 0) for s in self._undo_stack) > max_blob_ram:
            old = self._undo_stack.pop(0)
            evicted_bytes += old.get("image_bytes", 0)
        if evicted_bytes >= 50 * 1024 * 1024:
            gc.collect()

    def _restore_undo_snapshot(self, snap):
        ip = self.image_processor
        for p, blob in snap["page_blobs"].items():
            (
                ip.staff_lines[p],
                ip.treble_clefs[p],
                ip.bass_clefs[p],
                ip.all_clefs[p],
                ip.barlines[p],
                ip.barlines_2d[p],
                ip.accidentals[p],
                ip.notes[p],
                ip.regions[p],
            ) = pickle.loads(blob)
        if snap["include_images"] and snap["page_images"]:
            for p, (img, gray, bw, w, h) in snap["page_images"].items():
                ip.images[p] = img.copy() if img is not None else None
                ip.gray_images[p] = gray.copy() if gray is not None else None
                ip.bw_images[p] = bw.copy() if bw is not None else None
                ip.image_widths[p] = w
                ip.image_heights[p] = h
                if img is not None and p < len(ip.images_filenames):
                    fname = ip.images_filenames[p]
                    if fname and os.path.isdir(os.path.dirname(fname)):
                        cv.imwrite(fname, ip.images[p])
                ip.invalidate_page_cache(p)
        if snap["include_colors"] and snap["colors"] is not None:
            ip.letter_colors = dict(snap["colors"])

        self.image_index = max(0, min(snap["page_index"], self.num_pages - 1))
        self._clear_current_feature()
        sel_ref = snap.get("selected_ref")
        if sel_ref is not None:
            sel_page, sel_type, sel_idx = sel_ref
            if sel_page == self.image_index and sel_type in ip.array_types_dict:
                page_list = ip.array_types_dict[sel_type][sel_page]
                if page_list and 0 <= sel_idx < len(page_list):
                    self.current_feature = page_list[sel_idx]

        self._filter_error_pages_cache = None
        self.draw_image_with_filters()
        if self.current_feature is not None:
            self._update_current_feature_rect()

    def undo(self, event=None):
        if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if not self._has_pages():
            return
        if not self._undo_stack:
            self._set_status("Nothing to undo")
            return
        snap = self._undo_stack.pop()
        redo_snap = self._capture_undo_snapshot(
            snap["label"],
            snap["pages"],
            include_images=snap["include_images"],
            include_colors=snap["include_colors"],
        )
        self._redo_stack.append(redo_snap)
        self._restore_undo_snapshot(snap)
        self._set_status(f"Undid: {snap['label']} ({len(self._undo_stack)} left)")

    def redo(self, event=None):
        if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if not self._has_pages():
            return
        if not self._redo_stack:
            self._set_status("Nothing to redo")
            return
        snap = self._redo_stack.pop()
        undo_snap = self._capture_undo_snapshot(
            snap["label"],
            snap["pages"],
            include_images=snap["include_images"],
            include_colors=snap["include_colors"],
        )
        self._undo_stack.append(undo_snap)
        self._restore_undo_snapshot(snap)
        self._set_status(f"Redid: {snap['label']} ({len(self._redo_stack)} redo left)")

