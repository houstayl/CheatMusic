from concurrent.futures import ThreadPoolExecutor
import os
from tkinter import messagebox
import cv2 as cv
import numpy as np
from FeatureObject import Feature
from Note import Note
from StaffLine import StaffLine


class CanvasInteractionMixin:
    """Mouse clicks/drags, right-click deletion, template matching, and open-half-note editing."""

    def on_right_click(self, event):
        if not self._has_pages():
            return
        self._clear_current_feature()
        if self.image is not None:
            self.rect_start = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
            self._clear_drag_rect()

    def on_right_click_drag(self, event):
        if self.rect_start is None:
            return
        curX, curY = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if self.rect:
            self.canvas.coords(self.rect, self.rect_start[0], self.rect_start[1], curX, curY)
        elif abs(curX - self.rect_start[0]) >= self._drag_threshold or abs(curY - self.rect_start[1]) >= self._drag_threshold:
            self.rect = self.canvas.create_rectangle(self.rect_start[0], self.rect_start[1], curX, curY, outline='red')

    def on_right_click_release(self, event):
        if not self._has_pages() or self.rect_start is None:
            self._clear_drag_rect()
            return
        was_drag = self.rect is not None
        self._clear_drag_rect()
        curX, curY = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        x0, y0 = self.rect_start
        x1, y1 = curX, curY
        self.rect_start = None

        x0_img = int(x0 / self.scale)
        y0_img = int(y0 / self.scale)
        x1_img = int(x1 / self.scale)
        y1_img = int(y1 / self.scale)
        if x1_img < x0_img:
            x0_img, x1_img = x1_img, x0_img
        if y1_img < y0_img:
            y0_img, y1_img = y1_img, y0_img

        if was_drag:
            if "staff_line" in self.current_feature_type:
                staff_lines = self.image_processor.staff_lines[self.image_index]
                if staff_lines:
                    mid_x = int((x0_img + x1_img) / 2)
                    to_remove = [line for line in staff_lines if y0_img < line.calculate_y(mid_x) < y1_img]
                    if to_remove:
                        self._push_undo_state("Delete staff lines in area")
                        for line in to_remove:
                            staff_lines.remove(line)
            else:
                features = self.image_processor.array_types_dict[self.current_feature_type][self.image_index]
                if features:
                    to_remove = [
                        f for f in features
                        if x0_img < f.topleft[0] < x1_img and x0_img < f.bottomright[0] < x1_img
                        and y0_img < f.topleft[1] < y1_img and y0_img < f.bottomright[1] < y1_img
                    ]
                    if to_remove:
                        self._push_undo_state(f"Delete {len(to_remove)} {self.current_feature_type}(s)")
                        for f in to_remove:
                            features.remove(f)
        else:
            if "staff_line" in self.current_feature_type:
                if self.image_processor.staff_lines[self.image_index]:
                    closest_line = self.image_processor.find_closest_staff_line(self.image_index, [x1_img, y1_img])
                    if closest_line is not None:
                        self._push_undo_state("Delete staff line")
                        self.image_processor.staff_lines[self.image_index].remove(closest_line)
                        self._set_status(f"Removed staff line at y={closest_line.calculate_y(x1_img)}")
                    else:
                        self._set_status("No staff line found near click")
            else:
                feature = self.image_processor.find_closest_feature(self.current_feature_type, self.image_index, x1_img, y1_img)
                if feature is not None:
                    self._push_undo_state(f"Delete {feature.type}")
                    self.image_processor.remove_feature(feature, self.image_index)
                    self._set_status(f"Removed {feature.type}")
                else:
                    self._set_status("No feature in right-click area")
        self.draw_image_with_filters()

    def on_control_button_press(self, event):
        if not self._has_pages():
            return
        y_img = int(self.canvas.canvasy(event.y) / self.scale)
        x_img = int(self.canvas.canvasx(event.x) / self.scale)
        if self.current_feature is not None:
            self._push_undo_state("Move feature center")
            self.current_feature.set_center([x_img, y_img])
            self.draw_image_with_filters()

    def on_control_shift_button_press(self, event):
        if not self._has_pages():
            return
        y_img = int(self.canvas.canvasy(event.y) / self.scale)
        x_img = int(self.canvas.canvasx(event.x) / self.scale)
        h = self.image_processor.image_heights[self.image_index]
        w = self.image_processor.image_widths[self.image_index]
        if 0 <= y_img < h and 0 <= x_img < w:
            self._push_undo_state("Erase pixel", pages=[self.image_index], include_images=True)
            self.image_processor.images[self.image_index][y_img][x_img] = (255, 255, 255)
            self.image_processor.invalidate_page_cache(self.image_index)
            cv.imwrite(self.image_processor.images_filenames[self.image_index], self.image_processor.images[self.image_index])
            self.draw_image_with_filters()

    def on_button_press(self, event):
        self._shift_drag_active = False
        self.clear_combobox(event)
        self.canvas.focus_set()
        if self.image is not None:
            self.rect_start = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
            self._clear_drag_rect()

    def on_shift_button_press(self, event):
        self._shift_drag_active = True
        self.clear_combobox(event)
        self.canvas.focus_set()
        if self.image is not None:
            self.rect_start = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
            self._clear_drag_rect()

    def on_mouse_drag(self, event):
        if self.rect_start is None:
            return
        curX, curY = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if self.rect:
            self.canvas.coords(self.rect, self.rect_start[0], self.rect_start[1], curX, curY)
        elif abs(curX - self.rect_start[0]) >= self._drag_threshold or abs(curY - self.rect_start[1]) >= self._drag_threshold:
            self._clear_accidental_preview()
            color = self.get_feature_color(self.current_feature_type)
            if getattr(self, "_shift_drag_active", False):
                self.rect = self.canvas.create_rectangle(
                    self.rect_start[0], self.rect_start[1], curX, curY,
                    outline=color, width=2, dash=(6, 3)
                )
            else:
                self.rect = self.canvas.create_rectangle(self.rect_start[0], self.rect_start[1], curX, curY, outline=color)
        if getattr(self, "_magnifier_active", False):
            self._update_magnifier_loupe(curX, curY)

    def on_button_release(self, event):
        is_shift = getattr(self, "_shift_drag_active", False)
        self._shift_drag_active = False
        if not self._has_pages() or self.rect_start is None:
            self._clear_drag_rect()
            return
        was_drag = self.rect is not None
        if not was_drag:
            self._clear_drag_rect()
        curX, curY = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        x0, y0 = self.rect_start
        self.rect_start = None

        if was_drag:
            self._clear_magnifier_loupe()
            try:
                self._handle_drag_release(x0, y0, curX, curY, manual_single=is_shift)
            finally:
                self._clear_drag_rect()
                if getattr(self, "_magnifier_active", False):
                    self._refresh_magnifier_at_pointer()
            return

        x_img = int(curX / self.scale)
        y_img = int(curY / self.scale)

        if self.current_feature_type in ("staff_line", "staff_line_diagonal", "key"):
            if self.current_feature is not None:
                self._clear_current_feature()
                self._set_status("Selection cleared")
                return

        if self.current_feature_type == "staff_line":
            self._push_undo_state("Add staff line")
            staff_line = StaffLine([0, y_img], [self.image_processor.image_widths[self.image_index] - 1, y_img], self.image_processor.image_widths[self.image_index], self.image_processor.image_heights[self.image_index])
            self.image_processor.add_staff_line(self.image_index, staff_line)
            self.draw_image_with_filters()
        elif self.current_feature_type == "staff_line_diagonal":
            self.staff_line_diagonal_coordinates.append([x_img, y_img])
            if len(self.staff_line_diagonal_coordinates) >= 2:
                if self.staff_line_diagonal_coordinates[0][0] != self.staff_line_diagonal_coordinates[1][0]:
                    if self.staff_line_diagonal_coordinates[0][0] > self.staff_line_diagonal_coordinates[1][0]:
                        self.staff_line_diagonal_coordinates[0], self.staff_line_diagonal_coordinates[1] = self.staff_line_diagonal_coordinates[1], self.staff_line_diagonal_coordinates[0]
                    self._push_undo_state("Add diagonal staff line")
                    staff_line = StaffLine(self.staff_line_diagonal_coordinates[0], self.staff_line_diagonal_coordinates[1], self.image_processor.image_widths[self.image_index], self.image_processor.image_heights[self.image_index])
                    self.image_processor.add_staff_line(self.image_index, staff_line)
                self.staff_line_diagonal_coordinates = []
                self.draw_image_with_filters()
            else:
                self._set_status(f"Diagonal staff line click #{len(self.staff_line_diagonal_coordinates)}/2")
        elif self.current_feature_type == "key":
            self._set_status("Drag a rectangle to set key")
        else:
            feature = None if is_shift else self.image_processor.find_closest_feature(self.current_feature_type, self.image_index, x_img, y_img, error=1)
            if feature is not None:
                self.current_feature = feature
                # Fast path: only update the canvas selection box without re-rendering the page
                self._clear_hover_highlight()
                self._update_current_feature_rect()
                self._clear_accidental_preview()
                self._set_status(f"Selected {feature.type}")
            elif self.current_feature is not None and not is_shift:
                # Left-clicking empty space deselects first instead of immediately placing a new feature
                self._clear_current_feature()
                self._update_accidental_preview(x_img, y_img)
                self._set_status("Selection cleared")
            else:
                if is_shift and self.current_feature is not None:
                    self._clear_current_feature()
                added = False
                if self.current_feature_type in ["double_flat", "flat", "natural", "sharp", "double_sharp"]:
                    self._push_undo_state(f"Add {self.current_feature_type}")
                    self.image_processor.add_feature_on_click(self.image_index, x_img, y_img, self.current_feature_type)
                    self.image_processor.calculate_accidental_letter_by_finding_closest_note(self.image_index, overwrite=False)
                    added = True
                elif self.current_feature_type == "barline":
                    self._push_undo_state("Add barline")
                    self.image_processor.add_barline_on_click(self.image_index, x_img, y_img)
                    added = True
                elif self.current_feature_type == "note" and self.note_type.get() == "quarter":
                    self._maybe_prompt_quarter_note_line_space()
                    erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
                    if is_shift:
                        # Shift + Click: raw flood-fill without dimension check or cluster splitting
                        self._push_undo_state("Add quarter note (flood fill)")
                        new_notes = self.image_processor.add_quarter_note_raw_flood_fill(self.image_index, x_img, y_img, erode_strength)
                        if new_notes:
                            self._maybe_handle_overlap_for_notes(self.image_index, new_notes)
                            self.image_processor.determine_if_notes_are_on_line_auto(self.image_index)
                            self.calculate_notes_for_regions_using_staff_lines_single_page(overwrite=False, page_index=self.image_index)
                            self._clear_accidental_preview()
                            added = True
                            self._set_status("Added 1 quarter note (raw flood fill)")
                        else:
                            if self._undo_stack:
                                self._undo_stack.pop()
                            self._set_status("No quarter note found at click")
                    else:
                        # Single Click: flood-fill + dimension check / cluster splitting
                        preview_boxes = self.image_processor.preview_quarter_notes_at_click(self.image_index, x_img, y_img, erode_strength)
                        if preview_boxes:
                            self._push_undo_state("Add quarter note(s)")
                            new_notes = self.image_processor.add_quarter_notes_smart_click(self.image_index, x_img, y_img, erode_strength)
                            if new_notes:
                                self._maybe_handle_overlap_for_notes(self.image_index, new_notes)
                                self.image_processor.determine_if_notes_are_on_line_auto(self.image_index)
                                self.calculate_notes_for_regions_using_staff_lines_single_page(overwrite=False, page_index=self.image_index)
                                self._clear_accidental_preview()
                                added = True
                                if len(new_notes) == 1:
                                    self._set_status("Added 1 quarter note")
                                else:
                                    self._set_status(f"Added {len(new_notes)} quarter notes (cluster)")
                        else:
                            self._set_status("No quarter note found at click")
                elif self.current_feature_type == "note" and self.note_type.get() in ["half", "whole"]:
                    half_type = self.note_type.get()
                    force_single = is_shift
                    status, _ = self.image_processor.preview_half_note_at_click(
                        self.image_index, x_img, y_img, half_type, force_single_pocket=force_single
                    )
                    if status == "open":
                        if self._prompt_and_edit_open_half_note(x_img, y_img, half_type):
                            before_ids = {id(n) for n in (self.image_processor.notes[self.image_index] or [])}
                            res = self.image_processor.extend_half_note_single_click(
                                self.image_index, x_img, y_img, half_type, force_single_pocket=force_single
                            )
                            if res == "ok":
                                newly_added = [n for n in (self.image_processor.notes[self.image_index] or []) if id(n) not in before_ids]
                                self._maybe_handle_overlap_for_notes(self.image_index, newly_added)
                                if self.auto_detect_line_or_space.get():
                                    self.image_processor.determine_if_notes_are_on_line_auto(self.image_index)
                                self.calculate_notes_for_regions_using_staff_lines_single_page(overwrite=False, page_index=self.image_index)
                                self._clear_accidental_preview()
                                added = True
                                self._set_status(f"Added {half_type} note after closing gap")
                            else:
                                self.draw_image_with_filters()
                                self._set_status(f"Could not detect closed {half_type} note at previous click")
                    elif status == "ok":
                        self._push_undo_state(f"Add {half_type} note")
                        before_ids = {id(n) for n in (self.image_processor.notes[self.image_index] or [])}
                        res = self.image_processor.extend_half_note_single_click(
                            self.image_index, x_img, y_img, half_type, force_single_pocket=force_single
                        )
                        if res == "ok":
                            newly_added = [n for n in (self.image_processor.notes[self.image_index] or []) if id(n) not in before_ids]
                            self._maybe_handle_overlap_for_notes(self.image_index, newly_added)
                            if self.auto_detect_line_or_space.get():
                                self.image_processor.determine_if_notes_are_on_line_auto(self.image_index)
                            self.calculate_notes_for_regions_using_staff_lines_single_page(overwrite=False, page_index=self.image_index)
                            self._clear_accidental_preview()
                            added = True
                            mode_desc = " (space flood fill)" if force_single else ""
                            self._set_status(f"Added {half_type} note{mode_desc}")
                    else:
                        self._set_status(f"No {half_type} note interior found at click")
                if added:
                    self.draw_image_with_filters()

    def _maybe_prompt_quarter_note_line_space(self):
        """Prompt once on the first quarter note addition about enabling Auto detect line or space."""
        if getattr(self, "_prompted_quarter_line_space", False):
            return
        self._prompted_quarter_line_space = True
        if self.auto_detect_line_or_space.get():
            return
        enable = messagebox.askyesno(
            "Auto Detect Line or Space",
            "Would you like to turn ON 'Auto detect if note is on line or space'?\n\n"
            "• For computer-generated sheet music, you should keep this OFF.\n"
            "• For scanned or non-computer-generated images, turning this ON helps "
            "determine whether each note sits on a staff line or in a space before calculating letters."
        )
        if enable:
            self.auto_detect_line_or_space.set(True)

    def _maybe_handle_overlap_for_notes(self, page_index, added_notes):
        """Resolve half/quarter vertical overlaps only for newly added notes when enabled."""
        if not added_notes or not getattr(self, "auto_handle_half_quarter_overlap", None):
            return 0
        if not self.auto_handle_half_quarter_overlap.get():
            return 0
        return self.image_processor.handle_half_and_quarter_note_overlap_for_notes(page_index, added_notes)

    def _prompt_and_edit_open_half_note(self, cx, cy, half_type, drag_rect=None):
        """
        Prompt the user when a half/whole note is detected as open, let them draw on
        the cropped surrounding region in Paint (same workflow as F6), reload the
        edited sub-image into the page, and return True if the image was updated.
        """
        if not messagebox.askyesno(
            "Open Note Detected",
            f"The {half_type} note appears to be open (its outline has a gap).\n\n"
            f"Would you like to open the surrounding area in Paint to draw on it and close the gap?"
        ):
            self._set_status(f"Skipped open {half_type} note")
            return False

        ip = self.image_processor
        img_w = ip.image_widths[self.image_index]
        img_h = ip.image_heights[self.image_index]
        note_height = max(12, int(ip.get_note_height(self.image_index)))
        pad = max(24, note_height * 2)
        if drag_rect is not None:
            tl = drag_rect.topleft
            br = drag_rect.bottomright
            coord = [
                max(0, tl[0] - pad),
                max(0, tl[1] - pad),
                min(img_w - 1, br[0] + pad),
                min(img_h - 1, br[1] + pad),
            ]
        else:
            coord = [
                max(0, cx - pad),
                max(0, cy - pad),
                min(img_w - 1, cx + pad),
                min(img_h - 1, cy + pad),
            ]

        sub_image = ip.images[self.image_index][coord[1]:coord[3], coord[0]:coord[2]]
        if sub_image.size == 0:
            return False

        image_path = os.path.join(ip.dirname, 'SheetsMusic', 'Annotated', 'feature.jpg')
        os.makedirs(os.path.dirname(image_path), exist_ok=True)
        cv.imwrite(image_path, sub_image)
        self.open_sub_image(image_path)

        if not messagebox.askokcancel(
            "Draw on open note",
            f"Close the gap in the {half_type} note outline, save the image, then press OK."
        ):
            self._set_status("Open-note edit canceled")
            return False

        reload_sub_image = cv.imread(image_path, cv.IMREAD_COLOR)
        if reload_sub_image is None:
            messagebox.showerror("Error", "Could not reload feature.jpg.")
            return False

        self._push_undo_state(f"Fix open {half_type} note in paint", pages=[self.image_index], include_images=True)
        ip.load_sub_image(self.image_index, coord, reload_sub_image, self.blackness_scale.get())
        if self.image_index < len(ip.images_filenames) and ip.images_filenames[self.image_index]:
            fname = ip.images_filenames[self.image_index]
            if os.path.isdir(os.path.dirname(fname)):
                cv.imwrite(fname, ip.images[self.image_index])
        return True

    def _handle_drag_release(self, x0, y0, curX, curY, manual_single=False):
        img_w = self.image_processor.image_widths[self.image_index]
        img_h = self.image_processor.image_heights[self.image_index]
        x0_img = max(0, min(img_w - 1, int(x0 / self.scale)))
        y0_img = max(0, min(img_h - 1, int(y0 / self.scale)))
        x1_img = max(0, min(img_w - 1, int(curX / self.scale)))
        y1_img = max(0, min(img_h - 1, int(curY / self.scale)))
        if x1_img < x0_img:
            x0_img, x1_img = x1_img, x0_img
        if y1_img < y0_img:
            y0_img, y1_img = y1_img, y0_img

        rectangle = Feature([x0_img, y0_img], [x1_img, y1_img], self.current_feature_type)

        if self.current_feature_type == "key":
            self._clear_drag_rect()
            self.set_key(rectangle.topleft, rectangle.bottomright)
            return

        if "staff_line" in self.current_feature_type:
            self._set_status("No action for click-and-drag staff line")
            return

        template = self.image_processor.images[self.image_index][y0_img:y1_img, x0_img:x1_img]
        if template.size == 0:
            self._set_status("Selection area is empty")
            return

        if self.allow_small_template_matching.get() == False and not manual_single:
            if rectangle.get_width() <= 4 and rectangle.get_height() <= 4:
                self._set_status("Rect too small (enable Allow small/white in Info menu to override)")
                return
            h, w = template.shape[:2]
            gray_template = cv.cvtColor(template, cv.COLOR_BGR2GRAY)
            _, template_bw = cv.threshold(gray_template, 127, 255, cv.THRESH_BINARY)
            white_ratio = np.count_nonzero(template_bw == 255) / (h * w)
            if white_ratio > .90:
                self._set_status("Rect mostly white (>90%) — skipped")
                return

        if not manual_single:
            if rectangle.type == "note" and self.note_type.get() == "quarter":
                self._maybe_prompt_quarter_note_line_space()
            loop_list = self.get_loop_array_based_on_feature_mode()
            if "note" == rectangle.type:
                note_t = self.note_type.get()
                auto_snap_on = self.allow_note_to_be_auto_extended.get()
                detect_ls_on = (note_t == "quarter") and auto_snap_on and self.auto_detect_line_or_space.get()
                message = "Template matching for " + note_t + " " + rectangle.type + "\n"
                message += "Pages(inclusive): " + str(loop_list[0]) + ":" + str(loop_list[-1]) + "\n\n"
                message += f"Auto-extend (auto snap): {'ON' if auto_snap_on else 'OFF'}\n"
                if auto_snap_on and self.use_note_width_pct_on_template_match.get():
                    u_pct = int(round(self.note_width_ratio_scale.get()))
                    l_pct = min(u_pct, int(round(self.note_width_ratio_lower_scale.get())))
                    message += f"Note width %: {u_pct}% → {l_pct}% (-5% steps)\n"
                if note_t == "quarter" and auto_snap_on:
                    message += f"Erode strength: {int(round(self.erode_strength_scale.get()))}%\n"
                    message += f"Auto detect line or space: {'ON' if detect_ls_on else 'OFF'}\n"
                elif note_t in ("half", "whole") and auto_snap_on:
                    message += "Auto detect line or space: ON (always for half/whole notes)\n"
            else:
                message = "Template matching for " + rectangle.type + "\n"
                message += "Pages(inclusive): " + str(loop_list[0]) + ":" + str(loop_list[-1]) + "\n"
            # Keep the drawn box visible on the canvas until the user responds to OK/Cancel
            self.update_idletasks()
            if not messagebox.askokcancel("Template Matching", message):
                return
            self._clear_drag_rect()

            self.config(cursor="watch")
            self._set_status("Running template matching...")
            self.update_idletasks()
            orig_cv_threads = cv.getNumThreads()
            try:
                gray_template = cv.cvtColor(template, cv.COLOR_BGR2GRAY)
                th, tw = gray_template.shape[:2]
                use_pyramid = (tw >= 10 and th >= 10)
                half_template = (
                    cv.resize(gray_template, (tw // 2, th // 2), interpolation=cv.INTER_AREA)
                    if use_pyramid
                    else None
                )
                threshold = self.threshold_scale.get() / 100
                rect_type = rectangle.type
                note_type = self.note_type.get()
                auto_ext = not self.allow_note_to_be_auto_extended.get()

                # Pre-warm cached 0.5x grayscale images if using pyramid
                half_grays = (
                    [self.image_processor.get_half_gray_image(i) for i in loop_list]
                    if use_pyramid
                    else [None] * len(loop_list)
                )

                def _match_one(args):
                    page_idx, half_g = args
                    return self.match_template_fast(
                        self.image_processor.gray_images[page_idx],
                        gray_template,
                        rect_type,
                        note_type,
                        auto_ext,
                        threshold,
                        half_gray=half_g,
                        half_template=half_template,
                    )

                cv.setNumThreads(1)
                with ThreadPoolExecutor() as executor:
                    results = list(executor.map(_match_one, zip(loop_list, half_grays)))
            finally:
                cv.setNumThreads(orig_cv_threads)
                self.config(cursor="")

            index_adjustment = loop_list[0]

            # Build the user-drawn feature so it is always added on the current page even if overlapping
            if rect_type == "note":
                user_drawn_features = [Note([x0_img, y0_img], [x1_img, y1_img], note_type=note_type, auto_extended=auto_ext)]
            else:
                user_drawn_features = [Feature([x0_img, y0_img], [x1_img, y1_img], rect_type)]

            def _ensure_user_drawn_included(page_list):
                for uf in user_drawn_features:
                    already_present = any(
                        abs(f.topleft[0] - uf.topleft[0]) <= 2
                        and abs(f.topleft[1] - uf.topleft[1]) <= 2
                        and abs(f.bottomright[0] - uf.bottomright[0]) <= 2
                        and abs(f.bottomright[1] - uf.bottomright[1]) <= 2
                        for f in page_list
                    )
                    if not already_present:
                        page_list.append(uf)

            total_features_found, total_features_removed = 0, 0
            print_features_removed = True
            for i in loop_list:
                existing_features = self.image_processor.array_types_dict[rectangle.type][i]
                if existing_features is None:
                    print_features_removed = False
                    break
                total_features_found += len(results[i - index_adjustment])

                def _overlap_blocks_match(new_f, existing_f):
                    if not self.do_features_overlap(new_f, existing_f):
                        return False
                    if (
                        isinstance(new_f, Note)
                        and isinstance(existing_f, Note)
                        and getattr(new_f, "note_type", "") == "quarter"
                        and getattr(existing_f, "note_type", "") in ("half", "whole")
                    ):
                        return False
                    return True

                filtered_results = [
                    new_feature for new_feature in results[i - index_adjustment]
                    if not any(_overlap_blocks_match(new_feature, existing_feature) for existing_feature in existing_features)
                ]
                if i == self.image_index:
                    _ensure_user_drawn_included(filtered_results)
                total_features_removed += max(0, len(results[i - index_adjustment]) - len(filtered_results))
                results[i - index_adjustment] = filtered_results
            if print_features_removed:
                self._set_status(f"Found {total_features_found - total_features_removed} {rectangle.type} match(es)")
            if self.image_index in loop_list:
                _ensure_user_drawn_included(results[self.image_index - index_adjustment])
            self._push_undo_state(f"Template match {rectangle.type}", pages=loop_list)
            pages_needing_staff_lines = []
            pages_with_note_matches = []
            pages_with_acc_matches = []
            accidental_types = ("double_flat", "flat", "natural", "sharp", "double_sharp")
            before_note_ids_by_page = {}
            total_matches_added = 0
            for i in loop_list:
                page_matches = results[i - index_adjustment]
                if rectangle.type == "note" and len(page_matches) > 0:
                    before_note_ids_by_page[i] = {id(n) for n in (self.image_processor.notes[i] or [])}
                self.image_processor.append_features(i, rectangle.type, page_matches)
                n_matches = len(page_matches)
                total_matches_added += n_matches
                print(f"Page {i}: {n_matches} {rectangle.type} match(es) found")
                if n_matches > 0 and rectangle.type in ("treble_clef", "bass_clef"):
                    if any(not self._clef_intersects_any_staff_line(i, c) for c in page_matches):
                        pages_needing_staff_lines.append(i)
                elif n_matches > 0 and rectangle.type == "note":
                    pages_with_note_matches.append(i)
                elif n_matches > 0 and rectangle.type in accidental_types:
                    pages_with_acc_matches.append(i)
            print(f"Total {rectangle.type} matches found: {total_matches_added} across {len(loop_list)} page(s)")

            if rectangle.type in accidental_types and pages_with_acc_matches:
                total_acc_assigned = 0
                for i in pages_with_acc_matches:
                    assigned = self.image_processor.calculate_accidental_letter_by_finding_closest_note(i, overwrite=False)
                    total_acc_assigned += assigned
                    print(f"Page {i}: {assigned} accidental(s) assigned letters")
                print(f"Total accidentals assigned letters: {total_acc_assigned} across {len(pages_with_acc_matches)} page(s)")
                self._set_status(
                    f"Found {total_matches_added} {rectangle.type} match(es), {total_acc_assigned} labeled"
                )

            if rectangle.type == "note" and pages_with_note_matches:
                do_auto_ext = self.allow_note_to_be_auto_extended.get()
                do_line_space_quarter = (note_type == "quarter") and do_auto_ext and self.auto_detect_line_or_space.get()
                do_line_space_half = (note_type in ("half", "whole")) and do_auto_ext
                erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
                self._sync_clef_interpretation()
                self.config(cursor="watch")
                self._set_status(
                    f"Post-processing matched notes on {len(pages_with_note_matches)} page(s)..."
                )
                self.update_idletasks()
                total_extended = 0
                total_removed = 0
                total_assigned = 0
                use_width_pct = self.use_note_width_pct_on_template_match.get()
                u_pct = int(round(self.note_width_ratio_scale.get()))
                l_pct = min(u_pct, int(round(self.note_width_ratio_lower_scale.get())))
                debugging = self.debugging.get()
                auto_overlap = self.auto_handle_half_quarter_overlap.get()
                alto = self.interpret_treble_as_alto.get()
                tenor = self.interpret_bass_as_tenor.get()

                def _postprocess_page(i):
                    ext = 0
                    rem = 0
                    if do_auto_ext:
                        if use_width_pct:
                            ext = self.image_processor.auto_extend_notes(
                                i, u_pct, debugging, erode_strength, lower_width_ratio=l_pct
                            )
                        else:
                            ext = self.image_processor.auto_extend_notes_auto(
                                i, debugging, erode_strength
                            )
                        if note_type == "quarter" and self.image_processor.is_list_iterable(self.image_processor.notes[i]):
                            for idx in range(len(self.image_processor.notes[i]) - 1, -1, -1):
                                n = self.image_processor.notes[i][idx]
                                if n.auto_extended == False and n.note_type == "quarter":
                                    self.image_processor.notes[i].pop(idx)
                                    rem += 1
                            print(f"Page {i}: {ext} note(s) auto-extended, {rem} unautosnapped removed")
                        else:
                            print(f"Page {i}: {ext} note(s) auto-extended")
                    if auto_overlap:
                        prev_ids = before_note_ids_by_page.get(i, set())
                        newly_added = [n for n in (self.image_processor.notes[i] or []) if id(n) not in prev_ids]
                        self._maybe_handle_overlap_for_notes(i, newly_added)
                    if do_line_space_quarter:
                        self.image_processor.determine_if_notes_are_on_line_auto(i)
                    elif do_line_space_half:
                        self.image_processor.determine_if_notes_are_on_line_auto(i, note_types=("half", "whole"))
                    self.generate_regions_keeping_staff_line_groups(i)
                    page_assigned = self.image_processor.calculate_all_notes_using_staff_lines(i, overwrite=False)
                    print(f"Page {i}: {page_assigned} note(s) assigned letters")
                    return i, ext, rem, page_assigned

                try:
                    if do_auto_ext and len(pages_with_note_matches) > 1:
                        self._run_parallel_pages(
                            pages_with_note_matches,
                            lambda p: self.image_processor._get_cached_intersection_components(p, erode_strength),
                        )
                    page_results = [_postprocess_page(i) for i in pages_with_note_matches]
                finally:
                    self.config(cursor="")
                for i, ext, rem, page_assigned in page_results:
                    total_extended += ext
                    total_removed += rem
                    total_assigned += page_assigned
                if do_auto_ext:
                    print(f"Total notes auto-extended: {total_extended} across {len(pages_with_note_matches)} page(s)")
                    if note_type == "quarter":
                        print(f"Total unautosnapped quarter notes removed: {total_removed} across {len(pages_with_note_matches)} page(s)")
                print(f"Total notes assigned letters: {total_assigned} across {len(pages_with_note_matches)} page(s)")
                status_parts = [f"Found {total_matches_added} note match(es)"]
                if do_auto_ext:
                    status_parts.append(f"{total_extended} auto-extended")
                    if note_type == "quarter" and total_removed > 0:
                        status_parts.append(f"{total_removed} unautosnapped removed")
                if do_line_space_quarter or do_line_space_half:
                    status_parts.append("line/space detected")
                status_parts.append(f"{total_assigned} labeled")
                self._set_status(", ".join(status_parts))

            if (
                rectangle.type in ("treble_clef", "bass_clef")
                and self.auto_generate_staff_and_barlines_on_clef.get()
                and pages_needing_staff_lines
            ):
                erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
                self.config(cursor="watch")
                self._set_status(
                    f"Generating staff lines & barlines on {len(pages_needing_staff_lines)} page(s)..."
                )
                self.update_idletasks()
                try:
                    for i in pages_needing_staff_lines:
                        self.image_processor.get_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(
                            i, False, self.treble_clef_margin.get(),
                            correct_staff_lines=self.correct_staff_line_angles.get(),
                        )
                        self.image_processor.get_barlines(i, erode_strength)
                finally:
                    self.config(cursor="")

            self.draw_image_with_filters()

        else:
            self._clear_drag_rect()
            if rectangle.get_width() <= 3 and rectangle.get_height() <= 3:
                if self.current_feature_type in ["double_flat", "flat", "natural", "sharp", "double_sharp"]:
                    self._push_undo_state(f"Add {self.current_feature_type}")
                    self.image_processor.add_feature_on_click(self.image_index, rectangle.center[0], rectangle.center[1], self.current_feature_type)
                    self.image_processor.calculate_accidental_letter_by_finding_closest_note(self.image_index, overwrite=False)
            else:
                self._push_undo_state(f"Add {rectangle.type}")
                if rectangle.type == "note":
                    # Shift + drag: manually add the drawn note box with NO auto-extending
                    note_type = self.note_type.get()
                    if note_type == "quarter":
                        self._maybe_prompt_quarter_note_line_space()
                    rectangle = Note(rectangle.topleft, rectangle.bottomright, note_type=note_type, auto_extended=True)
                    self.image_processor.append_features(self.image_index, rectangle.type, [rectangle])
                    self._maybe_handle_overlap_for_notes(self.image_index, [rectangle])
                    if note_type == "quarter" or self.auto_detect_line_or_space.get():
                        self.image_processor.determine_if_notes_are_on_line_auto(self.image_index)
                    self.calculate_notes_for_regions_using_staff_lines_single_page(overwrite=False, page_index=self.image_index)
                    self.draw_image_with_filters()
                    return

                self.image_processor.append_features(self.image_index, rectangle.type, [rectangle])
                if rectangle.type in ("double_flat", "flat", "natural", "sharp", "double_sharp"):
                    self.image_processor.calculate_accidental_letter_by_finding_closest_note(self.image_index, overwrite=False)

            self.draw_image_with_filters()

    def _clef_intersects_any_staff_line(self, page_index, clef):
        """Return True if clef's bounding box intersects any existing StaffLine on page_index."""
        staff_lines = self.image_processor.staff_lines[page_index]
        if not staff_lines:
            return False
        x0 = min(clef.topleft[0], clef.bottomright[0])
        x1 = max(clef.topleft[0], clef.bottomright[0])
        y0 = min(clef.topleft[1], clef.bottomright[1])
        y1 = max(clef.topleft[1], clef.bottomright[1])
        for line in staff_lines:
            lx0 = min(line.topleft[0], line.bottomright[0])
            lx1 = max(line.topleft[0], line.bottomright[0])
            if x1 < lx0 or x0 > lx1:
                continue
            xa = max(x0, lx0)
            xb = min(x1, lx1)
            ya = line.calculate_y(xa)
            yb = line.calculate_y(xb)
            if min(ya, yb) <= y1 and max(ya, yb) >= y0:
                return True
        return False

    @staticmethod
    def do_features_overlap(one, two):
        #if one feature is to the left
        if one.bottomright[0] < two.topleft[0] or two.bottomright[0] < one.topleft[0]:
            return False
        #if one feature is above
        if one.bottomright[1] < two.topleft[1] or two.bottomright[1] < one.topleft[1]:
            return False
        return True

    @staticmethod
    def match_template_fast(gray_image, gray_template, rect_type, is_half_note, auto_extended, threshold,
                            half_gray=None, half_template=None):
        """
        Fast GIL-releasing template matcher using optional 2x coarse-to-fine pyramid
        + C++ 3x3 dilation local-maxima peak extraction + score-ordered greedy NMS.
        """
        gh, gw = gray_image.shape[:2]
        th, tw = gray_template.shape[:2]
        if gh < th or gw < tw:
            return []

        cands = []
        if half_gray is not None and half_template is not None and half_gray.shape[0] >= half_template.shape[0] and half_gray.shape[1] >= half_template.shape[1]:
            res_half = cv.matchTemplate(half_gray, half_template, cv.TM_CCOEFF_NORMED)
            dil_half = cv.dilate(res_half, np.ones((3, 3), dtype=np.uint8))
            coarse_thresh = max(0.45, threshold - 0.18)
            ys, xs = np.where((res_half >= coarse_thresh) & (res_half == dil_half))
            for cy, cx in zip(ys, xs):
                y0 = max(0, int(cy) * 2 - 2)
                x0 = max(0, int(cx) * 2 - 2)
                y1 = min(gh, y0 + th + 5)
                x1 = min(gw, x0 + tw + 5)
                if y1 - y0 < th or x1 - x0 < tw:
                    continue
                patch_res = cv.matchTemplate(gray_image[y0:y1, x0:x1], gray_template, cv.TM_CCOEFF_NORMED)
                _, max_v, _, max_loc = cv.minMaxLoc(patch_res)
                if max_v >= threshold:
                    cands.append((float(max_v), x0 + max_loc[0], y0 + max_loc[1]))
        else:
            res = cv.matchTemplate(gray_image, gray_template, cv.TM_CCOEFF_NORMED)
            dil = cv.dilate(res, np.ones((3, 3), dtype=np.uint8))
            ys, xs = np.where((res >= threshold) & (res == dil))
            if len(ys) > 0:
                scores = res[ys, xs]
                for idx in range(len(ys)):
                    cands.append((float(scores[idx]), int(xs[idx]), int(ys[idx])))

        if not cands:
            return []

        cands.sort(key=lambda item: item[0], reverse=True)
        kept_coords = []
        features = []
        for _, x, y in cands:
            x1 = x + tw
            y1 = y + th
            overlap = False
            for kx0, ky0, kx1, ky1 in kept_coords:
                if not (x1 < kx0 or kx1 < x or y1 < ky0 or ky1 < y):
                    overlap = True
                    break
            if overlap:
                continue
            kept_coords.append((x, y, x1, y1))
            if rect_type == "note":
                features.append(Note([x, y], [x1, y1], note_type=is_half_note, auto_extended=auto_extended))
            else:
                features.append(Feature([x, y], [x1, y1], rect_type))
        return features
