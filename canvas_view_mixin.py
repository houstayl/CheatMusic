import tkinter as tk
from tkinter import ttk
import cv2 as cv
from PIL import Image, ImageTk


class CanvasViewMixin:
    """Viewport rendering, zoom/pan/scroll, page switching, hover previews, peek, and magnifier."""

    def bgr_to_hex(self, bgr):
        """Convert a BGR color tuple to a hex color string."""
        return "#{:02x}{:02x}{:02x}".format(bgr[2], bgr[1], bgr[0])

    def _render_unscaled_view(self):
        """Render the current page and view mode at native 1.0 scale into a NumPy array."""
        mode = self.view_mode.get()
        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        if mode == self.view_mode_values[0]:
            bgr = self.image_processor.draw_image_without_writing(
                self.filter_list,
                self.image_index,
                self.show_borders.get(),
                self.show_crosshairs.get(),
                self.eye_comfort_mode.get(),
                None,
                1,
                self.only_show_this_note_type.get(),
                show_viterbi_curves=self.show_viterbi_curves.get(),
                staff_line_error=self.staff_line_error_scale.get(),
                hide_all_features=self.hide_identified_features.get(),
            )
            return cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        elif mode == self.view_mode_values[1]:
            return self.image_processor.get_intersection_image(self.image_index, erode_strength, draw_notes=True)
        elif mode == self.view_mode_values[2]:
            return self.image_processor.bw_images[self.image_index]
        elif mode == self.view_mode_values[3]:
            return self.image_processor.get_horizontal_image(self.image_index, erode_strength, draw_notes=True)
        elif mode == self.view_mode_values[4]:
            return self.image_processor.get_vertical_image(self.image_index, erode_strength, draw_notes=True)
        elif mode == self.view_mode_values[5]:
            return self.image_processor.get_keep_only_vertical_erode_image(self.image_index, 5)
        return None

    def _display_cached_image(self):
        """Scale and paint self._cached_rgb onto the single reused canvas image item."""
        if self._cached_rgb is None:
            return
        h, w = self._cached_rgb.shape[:2]
        if self.scale == 1.0:
            scaled = self._cached_rgb
        else:
            interp = cv.INTER_AREA if self.scale < 1.0 else cv.INTER_LINEAR
            scaled = cv.resize(self._cached_rgb, (max(1, int(w * self.scale)), max(1, int(h * self.scale))), interpolation=interp)
        self.image = Image.fromarray(scaled)
        self.photo = ImageTk.PhotoImage(self.image)
        if self.canvas_image_id is None:
            self.canvas_image_id = self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        else:
            self.canvas.itemconfig(self.canvas_image_id, image=self.photo)
        self.canvas.tag_lower(self.canvas_image_id)
        self.zoom_indicator.set(f"{round(self.scale * 100)}%")
        self.canvas.config(scrollregion=self.canvas.bbox(tk.ALL))
        self._update_current_feature_rect()
        self._draw_error_focus_rect()
        self._clear_hover_highlight()

    def draw_image_with_filters(self):
        if not self._has_pages():
            self.page_indicator.set("Page: 0/0")
            self._update_filter_banner()
            return
        self.page_indicator.set(f"Page: {self.image_index}/{self.num_pages - 1}")
        self._cached_rgb = self._render_unscaled_view()
        self._display_cached_image()
        self._update_filter_banner()

    def reload_image(self):
        if not self._has_pages():
            return
        self._cached_rgb = self._render_unscaled_view()
        h, w = self._cached_rgb.shape[:2]
        if self.scale == 1.0:
            scaled = self._cached_rgb
        else:
            interp = cv.INTER_AREA if self.scale < 1.0 else cv.INTER_LINEAR
            scaled = cv.resize(self._cached_rgb, (max(1, int(w * self.scale)), max(1, int(h * self.scale))), interpolation=interp)
        self.image = Image.fromarray(scaled)
        self.photo = ImageTk.PhotoImage(self.image)

    def on_blackness_scale_change(self, value):
        pass

    def on_erode_scale_change(self, value):
        if not self._has_pages():
            return
        if self._erode_after_id is not None:
            self.after_cancel(self._erode_after_id)
        self._erode_after_id = self.after(60, self._apply_erode_preview)

    def _apply_erode_preview(self):
        self._erode_after_id = None
        if not self._has_pages():
            return
        mode = self.view_mode.get()
        if mode in (self.view_mode_values[1], self.view_mode_values[3], self.view_mode_values[4]):
            self.draw_image_with_filters()

    def go_to_page(self, page_index):
        if not self._has_pages():
            return
        self._clear_current_feature()
        self._clear_error_focus_rect()
        self._error_nav_index = -1
        self.staff_line_diagonal_coordinates = []
        self.image_index = max(0, min(page_index, self.num_pages - 1))
        self.draw_image_with_filters()
        self._set_status(f"Page {self.image_index} of {self.num_pages - 1}")

    def next_image(self):
        if not self._has_pages():
            return
        filter_type = self.only_show_this_note_type.get()
        if filter_type in ("chord_errors", "chord_errors_improved", "accidental_errors", "tie_errors"):
            target = self._find_next_error_page(1, filter_type)
            if target is not None:
                self.go_to_page(target)
            elif self.image_processor.page_has_filter_errors(self.image_index, filter_type):
                self._set_status(f"No other pages have errors ({filter_type})")
            else:
                self._set_status(f"No pages have errors ({filter_type})")
            return
        self.go_to_page((self.image_index + 1) % self.num_pages)

    def previous_image(self):
        if not self._has_pages():
            return
        filter_type = self.only_show_this_note_type.get()
        if filter_type in ("chord_errors", "chord_errors_improved", "accidental_errors", "tie_errors"):
            target = self._find_next_error_page(-1, filter_type)
            if target is not None:
                self.go_to_page(target)
            elif self.image_processor.page_has_filter_errors(self.image_index, filter_type):
                self._set_status(f"No other pages have errors ({filter_type})")
            else:
                self._set_status(f"No pages have errors ({filter_type})")
            return
        self.go_to_page((self.image_index - 1) % self.num_pages)

    def _zoom_at(self, factor, canvas_x=None, canvas_y=None):
        if not self._has_pages() or self._cached_rgb is None:
            return
        if self.current_feature is not None:
            self._clear_current_feature()
        new_scale = max(0.1, min(5.0, self.scale * factor))
        if abs(new_scale - self.scale) < 1e-6:
            return
        old_scale = self.scale
        # Preserve viewport focus point during zoom
        if canvas_x is None or canvas_y is None:
            cx = (self.canvas.xview()[0] + self.canvas.xview()[1]) / 2
            cy = (self.canvas.yview()[0] + self.canvas.yview()[1]) / 2
            img_x = cx * self._cached_rgb.shape[1]
            img_y = cy * self._cached_rgb.shape[0]
            vx = self.canvas.winfo_width() / 2
            vy = self.canvas.winfo_height() / 2
        else:
            img_x = self.canvas.canvasx(canvas_x) / old_scale
            img_y = self.canvas.canvasy(canvas_y) / old_scale
            vx = canvas_x
            vy = canvas_y

        self.scale = new_scale
        self._display_cached_image()
        new_w = max(1, int(self._cached_rgb.shape[1] * self.scale))
        new_h = max(1, int(self._cached_rgb.shape[0] * self.scale))
        self.canvas.xview_moveto(max(0.0, (img_x * self.scale - vx) / new_w))
        self.canvas.yview_moveto(max(0.0, (img_y * self.scale - vy) / new_h))

    def zoom_in(self):
        self._zoom_at(1.1)

    def zoom_out(self):
        self._zoom_at(1.0 / 1.1)

    def zoom_reset(self):
        if not self._has_pages():
            return
        self._zoom_at(1.0 / self.scale)

    def zoom_fit(self):
        if not self._has_pages() or self._cached_rgb is None:
            return
        if self.current_feature is not None:
            self._clear_current_feature()
        canvas_w = max(1, self.canvas.winfo_width() - 20)
        img_w = self._cached_rgb.shape[1]
        if img_w > 0:
            self.scale = max(0.1, min(5.0, canvas_w / img_w))
            self._display_cached_image()
            self.canvas.xview_moveto(0.0)
            self.canvas.yview_moveto(0.0)

    def scroll_vertical(self, event):
        if self.current_feature is not None:
            self._clear_current_feature()
        if event.num == 4:
            direction = -1
        elif event.num == 5:
            direction = 1
        else:
            direction = int(-1 * (event.delta / 120))
        self.canvas.yview_scroll(direction, "units")

    def scroll_horizontal(self, event):
        if self.current_feature is not None:
            self._clear_current_feature()
        if event.num == 4:
            direction = -1
        elif event.num == 5:
            direction = 1
        else:
            direction = int(-1 * (event.delta / 120))
        self.canvas.xview_scroll(direction, "units")

    def on_pan_start(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def on_pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def on_ctrl_mousewheel(self, event):
        if not self._has_pages():
            return
        if event.num == 4 or getattr(event, "delta", 0) > 0:
            self._zoom_at(1.1, event.x, event.y)
        elif event.num == 5 or getattr(event, "delta", 0) < 0:
            self._zoom_at(1.0 / 1.1, event.x, event.y)

    def _clear_accidental_preview(self):
        if getattr(self, "accidental_preview_rect", None) is not None:
            self.canvas.delete(self.accidental_preview_rect)
            self.accidental_preview_rect = None
        for rid in getattr(self, "_preview_rect_ids", []):
            try:
                self.canvas.delete(rid)
            except tk.TclError:
                pass
        self._preview_rect_ids = []
        if getattr(self, "_quarter_loupe_id", None) is not None:
            try:
                self.canvas.delete(self._quarter_loupe_id)
            except tk.TclError:
                pass
            self._quarter_loupe_id = None
            self._quarter_loupe_photo = None
        if getattr(self, "_quarter_loupe_border_id", None) is not None:
            try:
                self.canvas.delete(self._quarter_loupe_border_id)
            except tk.TclError:
                pass
            self._quarter_loupe_border_id = None

    def _update_accidental_preview(self, x_img, y_img):
        preview_types = ("barline", "double_flat", "flat", "natural", "sharp", "double_sharp")
        is_quarter_preview = (
            self.current_feature_type == "note"
            and self.note_type.get() == "quarter"
        )
        is_half_preview = (
            self.current_feature_type == "note"
            and self.note_type.get() in ("half", "whole")
        )
        if (
            not self._has_pages()
            or (self.current_feature_type not in preview_types and not is_quarter_preview and not is_half_preview)
            or self.rect is not None
            or self.current_feature is not None
        ):
            self._clear_accidental_preview()
            return

        ip = self.image_processor
        img_w = ip.image_widths[self.image_index]
        img_h = ip.image_heights[self.image_index]
        if not (0 <= x_img < img_w and 0 <= y_img < img_h):
            self._clear_accidental_preview()
            return

        ftype = self.current_feature_type
        color = self.get_feature_color(ftype)

        if is_quarter_preview or is_half_preview:
            # If hovering directly over an existing note, clicking selects it instead of adding
            if ip.find_closest_feature("note", self.image_index, x_img, y_img, error=1) is not None:
                self._clear_accidental_preview()
                return
            if is_quarter_preview:
                erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
                intersection, _labels, _stats, note_height, _est_w = ip._get_cached_intersection_components(
                    self.image_index, erode_strength
                )
                boxes = ip.preview_quarter_notes_at_click(self.image_index, x_img, y_img, erode_strength)
                # Clear old box overlays (keep loupe updated in place for flicker-free motion)
                for rid in self._preview_rect_ids:
                    try:
                        self.canvas.delete(rid)
                    except tk.TclError:
                        pass
                self._preview_rect_ids = []
                if self.accidental_preview_rect is not None:
                    self.canvas.delete(self.accidental_preview_rect)
                    self.accidental_preview_rect = None

                # Patch in the local eroded intersection image only when cursor is over a white pixel
                cursor_on_white = (intersection is not None and intersection[y_img, x_img] > 0)
                if self.show_eroded_quarter_patch.get() and self.view_mode.get() != "erode" and cursor_on_white:
                    rad = max(28, int(round(note_height * 2.4)))
                    px0 = max(0, x_img - rad)
                    py0 = max(0, y_img - rad)
                    px1 = min(img_w, x_img + rad)
                    py1 = min(img_h, y_img + rad)
                    if boxes:
                        px0 = max(0, min(px0, min(b[0] for b in boxes) - 8))
                        py0 = max(0, min(py0, min(b[1] for b in boxes) - 8))
                        px1 = min(img_w, max(px1, max(b[2] for b in boxes) + 8))
                        py1 = min(img_h, max(py1, max(b[3] for b in boxes) + 8))
                    if px1 > px0 and py1 > py0:
                        patch = intersection[py0:py1, px0:px1]
                        sw = max(1, int(round((px1 - px0) * self.scale)))
                        sh = max(1, int(round((py1 - py0) * self.scale)))
                        if self.scale != 1.0:
                            patch = cv.resize(patch, (sw, sh), interpolation=cv.INTER_NEAREST)
                        photo = ImageTk.PhotoImage(Image.fromarray(patch))
                        self._quarter_loupe_photo = photo
                        sx0 = px0 * self.scale
                        sy0 = py0 * self.scale
                        if self._quarter_loupe_id is not None:
                            self.canvas.coords(self._quarter_loupe_id, sx0, sy0)
                            self.canvas.itemconfig(self._quarter_loupe_id, image=photo)
                            self.canvas.tag_raise(self._quarter_loupe_id)
                        else:
                            self._quarter_loupe_id = self.canvas.create_image(sx0, sy0, image=photo, anchor="nw")
                        if self._quarter_loupe_border_id is not None:
                            self.canvas.coords(self._quarter_loupe_border_id, sx0, sy0, sx0 + sw, sy0 + sh)
                            self.canvas.tag_raise(self._quarter_loupe_border_id)
                        else:
                            self._quarter_loupe_border_id = self.canvas.create_rectangle(
                                sx0, sy0, sx0 + sw, sy0 + sh, outline="#3B82F6", width=1
                            )
                else:
                    if self._quarter_loupe_id is not None:
                        self.canvas.delete(self._quarter_loupe_id)
                        self._quarter_loupe_id = None
                        self._quarter_loupe_photo = None
                    if self._quarter_loupe_border_id is not None:
                        self.canvas.delete(self._quarter_loupe_border_id)
                        self._quarter_loupe_border_id = None

                # Draw quarter-note preview box(es) on top of the eroded patch
                for bx0, by0, bx1, by1 in boxes:
                    rid = self.canvas.create_rectangle(
                        max(0, bx0) * self.scale,
                        max(0, by0) * self.scale,
                        min(img_w - 1, bx1) * self.scale,
                        min(img_h - 1, by1) * self.scale,
                        outline=color,
                        width=2,
                        dash=(4, 2) if len(boxes) > 1 else (),
                    )
                    self._preview_rect_ids.append(rid)
                return
            else:
                status, box = ip.preview_half_note_at_click(self.image_index, x_img, y_img, self.note_type.get())
                boxes = [box] if (status == "ok" and box is not None) else []
                if not boxes:
                    self._clear_accidental_preview()
                    return
                self._clear_accidental_preview()
                for bx0, by0, bx1, by1 in boxes:
                    rid = self.canvas.create_rectangle(
                        max(0, bx0) * self.scale,
                        max(0, by0) * self.scale,
                        min(img_w - 1, bx1) * self.scale,
                        min(img_h - 1, by1) * self.scale,
                        outline=color,
                        width=2,
                    )
                    self._preview_rect_ids.append(rid)
                return

        if ftype == "barline":
            bounds = ip.get_barline_bounds_at_click(self.image_index, x_img, y_img)
            if bounds is None:
                self._clear_accidental_preview()
                return
            top, bottom = bounds
            x0, y0 = x_img, top
            x1, y1 = min(img_w - 1, x_img + 4), bottom
        else:
            sl = ip.staff_lines[self.image_index]
            if ip.is_list_iterable(sl) and len(sl) > 4:
                mid = int(img_w / 2)
                nh = int(abs(sl[4].calculate_y(mid) - sl[0].calculate_y(mid)) / 4) + 2
            else:
                nh = 7

            if ftype == "flat":
                x0, y0 = x_img - nh // 2, y_img - (nh * 3) // 2
                x1, y1 = x_img + nh // 2, y_img + nh // 2
            elif ftype == "double_flat":
                x0, y0 = x_img - nh, y_img - (nh * 3) // 2
                x1, y1 = x_img + nh, y_img + nh // 2
            elif ftype == "double_sharp":
                x0, y0 = x_img - nh // 2, y_img - nh // 2
                x1, y1 = x_img + nh // 2, y_img + nh // 2
            else:  # sharp, natural
                x0, y0 = x_img - nh // 2, y_img - nh
                x1, y1 = x_img + nh // 2, y_img + nh

        x0 = max(0, x0) * self.scale
        y0 = max(0, y0) * self.scale
        x1 = min(img_w - 1, x1) * self.scale
        y1 = min(img_h - 1, y1) * self.scale

        if self._preview_rect_ids:
            for rid in self._preview_rect_ids:
                try:
                    self.canvas.delete(rid)
                except tk.TclError:
                    pass
            self._preview_rect_ids = []

        if self.accidental_preview_rect is not None:
            self.canvas.coords(self.accidental_preview_rect, x0, y0, x1, y1)
            self.canvas.itemconfig(self.accidental_preview_rect, outline=color)
            self.canvas.tag_raise(self.accidental_preview_rect)
        else:
            self.accidental_preview_rect = self.canvas.create_rectangle(
                x0, y0, x1, y1, outline=color, width=2
            )

    def _refresh_cursor_preview(self):
        """Immediately refresh hover highlight and placement preview at the current cursor position."""
        if not self._has_pages() or not hasattr(self, "canvas"):
            return
        try:
            cx = self.canvas.winfo_pointerx() - self.canvas.winfo_rootx()
            cy = self.canvas.winfo_pointery() - self.canvas.winfo_rooty()
            cw = self.canvas.winfo_width()
            ch = self.canvas.winfo_height()
        except tk.TclError:
            return
        if 0 <= cx < cw and 0 <= cy < ch:
            x_img = int(self.canvas.canvasx(cx) / self.scale)
            y_img = int(self.canvas.canvasy(cy) / self.scale)
            self._clear_accidental_preview()
            self._clear_hover_highlight()
            if not self._update_hover_highlight(x_img, y_img):
                self._update_accidental_preview(x_img, y_img)
        else:
            self._clear_accidental_preview()
            self._clear_hover_highlight()

    def _on_canvas_leave(self, _event=None):
        self._clear_accidental_preview()
        self._clear_hover_highlight()
        self._clear_magnifier_loupe()

    def _clear_hover_highlight(self):
        for rid in getattr(self, "_hover_feature_rects", []):
            try:
                self.canvas.delete(rid)
            except tk.TclError:
                pass
        self._hover_feature_rects = []
        self._hover_feature = None
        if getattr(self, "_hover_cursor_active", False):
            self._hover_cursor_active = False
            self.set_cursor()

    def _get_selectable_feature_at(self, x_img, y_img):
        if self.current_feature_type in ("staff_line", "staff_line_diagonal", "key"):
            return None
        return self.image_processor.find_closest_feature(
            self.current_feature_type, self.image_index, x_img, y_img, error=1
        )

    def _update_hover_highlight(self, x_img, y_img, is_shift=False):
        if not self._has_pages() or self.rect is not None or is_shift:
            self._clear_hover_highlight()
            return False
        ip = self.image_processor
        img_w = ip.image_widths[self.image_index]
        img_h = ip.image_heights[self.image_index]
        if not (0 <= x_img < img_w and 0 <= y_img < img_h):
            self._clear_hover_highlight()
            return False

        feature = self._get_selectable_feature_at(x_img, y_img)
        if feature is None:
            self._clear_hover_highlight()
            return False

        # Hovering over a selectable feature: hide any add preview and show pointer + dashed outline
        self._clear_accidental_preview()
        if not getattr(self, "_hover_cursor_active", False):
            self._hover_cursor_active = True
            self.canvas.config(cursor="hand2")

        pad = 2
        x0 = max(0.0, feature.topleft[0] * self.scale - pad)
        y0 = max(0.0, feature.topleft[1] * self.scale - pad)
        x1 = min(img_w * self.scale, feature.bottomright[0] * self.scale + pad)
        y1 = min(img_h * self.scale, feature.bottomright[1] * self.scale + pad)

        if self._hover_feature is feature and len(self._hover_feature_rects) == 2:
            for rid in self._hover_feature_rects:
                self.canvas.coords(rid, x0, y0, x1, y1)
                self.canvas.tag_raise(rid)
        else:
            for rid in getattr(self, "_hover_feature_rects", []):
                try:
                    self.canvas.delete(rid)
                except tk.TclError:
                    pass
            # Two-layer dashed outline (white halo + black dashes) for contrast over both ink & colored notes
            halo_id = self.canvas.create_rectangle(x0, y0, x1, y1, outline="#FFFFFF", width=3)
            dash_id = self.canvas.create_rectangle(x0, y0, x1, y1, outline="#000000", width=2, dash=(4, 3))
            self._hover_feature_rects = [halo_id, dash_id]
            self._hover_feature = feature
        return True

    def on_mouse_move(self, event):
        if not self._has_pages():
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        x_img = int(cx / self.scale)
        y_img = int(cy / self.scale)
        self.cursor_coords_text.set(f"x: {x_img}, y: {y_img}")
        is_shift = bool(getattr(event, "state", 0) & 0x0001)
        if not self._update_hover_highlight(x_img, y_img, is_shift=is_shift):
            self._update_accidental_preview(x_img, y_img)
        if getattr(self, "_magnifier_active", False):
            self._update_magnifier_loupe(cx, cy)

    def _show_eroded_peek_frame(self):
        """Render the eroded intersection image directly onto the canvas without changing view_mode."""
        if not self._has_pages():
            return
        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        inter = self.image_processor.get_intersection_image(self.image_index, erode_strength, draw_notes=True)
        self._cached_rgb = cv.cvtColor(inter, cv.COLOR_GRAY2RGB) if inter.ndim == 2 else inter
        self._display_cached_image()

    def on_alt_mousewheel(self, event):
        """Alt + Scroll: adjust Erode strength % by +/-10% while peeking at the eroded intersection image."""
        if not self._has_pages():
            return
        if event.num == 4 or getattr(event, "delta", 0) > 0:
            step = 10
        elif event.num == 5 or getattr(event, "delta", 0) < 0:
            step = -10
        else:
            return

        new_val = max(50, min(300, int(self.erode_strength_scale.get()) + step))
        self.erode_strength_scale.set(new_val, invoke_command=False)
        self._erode_peek_active = True
        self._clear_accidental_preview()
        self._show_eroded_peek_frame()
        self._set_status(f"Erode strength: {new_val}% (release Alt to return)")

        if self._erode_peek_after_id is not None:
            try:
                self.after_cancel(self._erode_peek_after_id)
            except tk.TclError:
                pass
        self._erode_peek_after_id = self.after(650, self._end_erode_scroll_peek)

    def _end_erode_scroll_peek(self):
        if self._erode_peek_after_id is not None:
            try:
                self.after_cancel(self._erode_peek_after_id)
            except tk.TclError:
                pass
            self._erode_peek_after_id = None
        if not self._erode_peek_active:
            return
        self._erode_peek_active = False
        if not self._grave_peeking and self._has_pages():
            self.draw_image_with_filters()
            self._set_status(f"Erode strength set to {self.erode_strength_scale.get()}%")

    def on_alt_release(self, _event=None):
        if self._erode_peek_active:
            self._end_erode_scroll_peek()

    def on_grave_press(self, event=None):
        """Hold ` (backtick) to peek at the eroded intersection image."""
        if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if not self._has_pages():
            return
        if self._grave_release_after_id is not None:
            try:
                self.after_cancel(self._grave_release_after_id)
            except tk.TclError:
                pass
            self._grave_release_after_id = None
        if not self._grave_peeking:
            self._grave_peeking = True
            self._clear_accidental_preview()
            self._show_eroded_peek_frame()
            self._set_status("Peeking at eroded intersection image (release ` to return)")

    def on_grave_release(self, event=None):
        if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if not self._grave_peeking:
            return
        # Short 40ms debounce avoids X11 auto-repeat flicker while holding the key down
        if self._grave_release_after_id is not None:
            try:
                self.after_cancel(self._grave_release_after_id)
            except tk.TclError:
                pass
        self._grave_release_after_id = self.after(40, self._end_grave_peek)

    def _end_grave_peek(self):
        self._grave_release_after_id = None
        if not self._grave_peeking:
            return
        self._grave_peeking = False
        if not self._erode_peek_active and self._has_pages():
            self.draw_image_with_filters()
            self._set_status("Returned to page view")

    def on_magnifier_key_press(self, event=None):
        """Toggle the 3.5x native-resolution magnifying glass loupe on/off with Z."""
        if event is not None:
            if isinstance(event.widget, (tk.Entry, ttk.Entry)):
                return
            # Ignore Ctrl+Z / Ctrl+Shift+Z (Undo/Redo) and Alt+Z
            if (getattr(event, "state", 0) & 0x0004) or self._is_alt_pressed(event):
                return
        if not self._has_pages() or self._cached_rgb is None:
            return
        if self._magnifier_active:
            self._magnifier_active = False
            self._clear_magnifier_loupe()
            self._set_status("Magnifier OFF")
        else:
            self._magnifier_active = True
            self._refresh_magnifier_at_pointer()
            self._set_status("Magnifier ON (press Z to turn off)")

    def _clear_magnifier_loupe(self):
        for attr in ("_magnifier_img_id", "_magnifier_border_id"):
            cid = getattr(self, attr, None)
            if cid is not None:
                try:
                    self.canvas.delete(cid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        self._magnifier_photo = None

    def _refresh_magnifier_at_pointer(self):
        if not getattr(self, "_magnifier_active", False) or not self._has_pages() or self._cached_rgb is None:
            return
        try:
            vx = self.canvas.winfo_pointerx() - self.canvas.winfo_rootx()
            vy = self.canvas.winfo_pointery() - self.canvas.winfo_rooty()
            cw = self.canvas.winfo_width()
            ch = self.canvas.winfo_height()
        except tk.TclError:
            return
        if 0 <= vx < cw and 0 <= vy < ch:
            self._update_magnifier_loupe(self.canvas.canvasx(vx), self.canvas.canvasy(vy))
        else:
            self._clear_magnifier_loupe()

    def _update_magnifier_loupe(self, canvas_x, canvas_y):
        """Render a native-resolution zoomed patch centered on the cursor, with live drag-box edges."""
        rgb = self._cached_rgb
        if rgb is None or not self._has_pages():
            self._clear_magnifier_loupe()
            return
        if rgb.ndim == 2:
            rgb = cv.cvtColor(rgb, cv.COLOR_GRAY2RGB)
        img_h, img_w = rgb.shape[:2]
        x_img = int(canvas_x / self.scale)
        y_img = int(canvas_y / self.scale)
        if not (0 <= x_img < img_w and 0 <= y_img < img_h):
            self._clear_magnifier_loupe()
            return

        half = 27  # 55x55 native px window
        mag = 3.5
        win_sz = 2 * half + 1
        loupe_sz = int(round(win_sz * mag))

        # Extract native patch with white/edge padding near page borders
        x0 = x_img - half
        y0 = y_img - half
        x1 = x_img + half + 1
        y1 = y_img + half + 1
        pad_l = max(0, -x0)
        pad_t = max(0, -y0)
        pad_r = max(0, x1 - img_w)
        pad_b = max(0, y1 - img_h)
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1, sy1 = min(img_w, x1), min(img_h, y1)
        patch = rgb[sy0:sy1, sx0:sx1]
        if pad_l or pad_t or pad_r or pad_b:
            patch = cv.copyMakeBorder(
                patch, pad_t, pad_b, pad_l, pad_r, cv.BORDER_CONSTANT, value=(245, 245, 245)
            )
        zoomed = cv.resize(patch, (loupe_sz, loupe_sz), interpolation=cv.INTER_NEAREST)

        # Draw live drag rectangle inside the loupe if currently dragging
        if self.rect is not None and self.rect_start is not None:
            rx0_img = int(self.rect_start[0] / self.scale)
            ry0_img = int(self.rect_start[1] / self.scale)
            bx0 = min(rx0_img, x_img)
            by0 = min(ry0_img, y_img)
            bx1 = max(rx0_img, x_img)
            by1 = max(ry0_img, y_img)
            lx0 = int(round((bx0 - x0) * mag))
            ly0 = int(round((by0 - y0) * mag))
            lx1 = int(round((bx1 - x0) * mag))
            ly1 = int(round((by1 - y0) * mag))
            hex_col = self.get_feature_color(self.current_feature_type).lstrip("#")
            if len(hex_col) == 6:
                col_rgb = (int(hex_col[0:2], 16), int(hex_col[2:4], 16), int(hex_col[4:6], 16))
            else:
                col_rgb = (59, 130, 246)
            cv.rectangle(zoomed, (lx0, ly0), (lx1, ly1), col_rgb, 2)

        # Draw crisp center crosshair with a small open gap around the exact center pixel
        c = loupe_sz // 2
        gap = max(3, int(round(mag)))
        cross_col = (239, 68, 68)  # high-contrast red hairline
        cv.line(zoomed, (0, c), (c - gap, c), cross_col, 1)
        cv.line(zoomed, (c + gap, c), (loupe_sz - 1, c), cross_col, 1)
        cv.line(zoomed, (c, 0), (c, c - gap), cross_col, 1)
        cv.line(zoomed, (c, c + gap), (c, loupe_sz - 1), cross_col, 1)

        photo = ImageTk.PhotoImage(Image.fromarray(zoomed))
        self._magnifier_photo = photo

        # Position loupe offset from cursor, staying inside the visible canvas viewport
        view_l = self.canvas.canvasx(0)
        view_t = self.canvas.canvasy(0)
        view_r = view_l + max(loupe_sz + 20, self.canvas.winfo_width())
        view_b = view_t + max(loupe_sz + 20, self.canvas.winfo_height())
        offset = 22
        lx = canvas_x + offset
        ly = canvas_y - loupe_sz - offset
        if lx + loupe_sz > view_r - 8:
            lx = canvas_x - loupe_sz - offset
        if lx < view_l + 8:
            lx = view_l + 8
        if ly < view_t + 8:
            ly = canvas_y + offset
        if ly + loupe_sz > view_b - 8:
            ly = max(view_t + 8, view_b - loupe_sz - 8)

        if self._magnifier_img_id is not None:
            self.canvas.coords(self._magnifier_img_id, lx, ly)
            self.canvas.itemconfig(self._magnifier_img_id, image=photo)
            self.canvas.tag_raise(self._magnifier_img_id)
        else:
            self._magnifier_img_id = self.canvas.create_image(lx, ly, image=photo, anchor="nw")

        if self._magnifier_border_id is not None:
            self.canvas.coords(self._magnifier_border_id, lx, ly, lx + loupe_sz, ly + loupe_sz)
            self.canvas.tag_raise(self._magnifier_border_id)
        else:
            self._magnifier_border_id = self.canvas.create_rectangle(
                lx, ly, lx + loupe_sz, ly + loupe_sz, outline="#3B82F6", width=2
            )
