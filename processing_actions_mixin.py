import csv
import os
import platform
import subprocess
import cv2 as cv
from tkinter import messagebox
from Note import Note


class ProcessingActionsMixin:
    """Menu and batch action handlers delegating note, staff, region, and image processing."""

    def to_csv(self, note_counts, root_dir, name):
        f = name + "_note_counts.csv"
        filename = os.path.join(root_dir, f)
        print(filename)
        # Open the file in write mode ('w')
        with open(filename, mode='w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            
            # Write the header row
            writer.writerow(['Note', 'Count'])
            
            # Write the dictionary items as rows
            for note, count in note_counts.items():
                writer.writerow([note, count])

        print(f"Successfully saved to {filename}")

    def print_stats(self):
        if not self._has_pages():
            return
        note_count = 0
        accidental_count = 0
        for i in range(self.num_pages):
            n, a = self.image_processor.get_page_stats(i)
            print(i, "Num notes:", n, "Num accidentals:", a)
            note_count = note_count + n
            accidental_count = accidental_count + a
        print("Num notes:", note_count, "Num accidentals:", accidental_count)

    def delete_current_page(self):
        """Delete the currently displayed page after user confirmation."""
        if not self._has_pages():
            return
        if self.num_pages <= 1:
            messagebox.showwarning("Delete Current Page", "Cannot delete the only remaining page.")
            return
        deleted_idx = self.image_index
        if not messagebox.askokcancel(
            "Delete Current Page",
            f"Delete page {deleted_idx} (out of {self.num_pages - 1})?\n\n"
            "All subsequent page numbers will shift down by 1 and undo history will be cleared.",
        ):
            return
        self.image_processor.delete_page(deleted_idx)
        self.num_pages = self.image_processor.num_pages
        if self.image_index >= self.num_pages:
            self.image_index = self.num_pages - 1
        self._clear_current_feature()
        self._clear_undo_history()
        self.draw_image_with_filters()
        self._set_status(f"Deleted page {deleted_idx} ({self.num_pages} page(s) remaining)")

    def set_cursor(self):
        mode = self.add_mode_combobox.get()
        if mode == "This Page and Onward":
            self.canvas.config(cursor="cross")
        elif mode == "All pages":
            self.canvas.config(cursor="tcross")
        elif mode == "This Page Only":
            self.canvas.config(cursor="dotbox")
        else:
            print("something wrong with setting add mode combobox values")

    def open_paint(self):
        if not self._has_pages():
            return
        if self.current_feature is None:
            image_path = self.image_processor.images_filenames[self.image_index]
            print(image_path)
            try:
                if platform.system() == "Windows":
                    os.startfile(image_path)
                elif platform.system() == "Darwin":
                    subprocess.run(['open', image_path], check=True)
                else:#for linux
                    subprocess.run(['xdg-open', image_path], check=True)
            except subprocess.CalledProcessError as e:
                print(f"Error opening image: {e}")
            except FileNotFoundError:
                print("xdg-open not found. Ensure you are on a Linux desktop environment.")
        else:
            tl = self.current_feature.topleft
            br = self.current_feature.bottomright
            note_height = self.image_processor.get_note_height(self.image_index)
            coord = [max(tl[0] - note_height, 0), max(tl[1] - note_height, 0), min(br[0] + note_height, self.image_processor.image_widths[self.image_index] - 1), min(br[1] + note_height, self.image_processor.image_heights[self.image_index] - 1)]
            sub_image = self.image_processor.images[self.image_index][coord[1]:coord[3], coord[0]:coord[2]]#cropped image
            if sub_image.size == 0:
                return
            image_path = os.path.join(self.image_processor.dirname, 'SheetsMusic', 'Annotated', 'feature.jpg')
            os.makedirs(os.path.dirname(image_path), exist_ok=True)
            print(image_path)
            cv.imwrite(image_path, sub_image)
            self.open_sub_image(image_path)

            if not messagebox.askokcancel("Draw on feature", "Fill in the feature, then save, then press OK"):
                print("canceled")
                return
            else:
                reload_sub_image = cv.imread(image_path, cv.IMREAD_COLOR)
                if reload_sub_image is None:
                    messagebox.showerror("Error", "Could not reload feature.jpg.")
                    return
                self._push_undo_state("Edit feature in paint", pages=[self.image_index], include_images=True)
                self.image_processor.load_sub_image(self.image_index, coord, reload_sub_image, self.blackness_scale.get())
                cv.imwrite(self.image_processor.images_filenames[self.image_index], self.image_processor.images[self.image_index])
                    
        self.draw_image_with_filters()

    def open_sub_image(self, image_path):
        #print(path)
        try:
            #image_path = os.path.join(self.image_processor.dirname, 'SheetsMusic', 'Annotated', 'half_note.jpg')
            if platform.system() == "Windows":
                os.startfile(image_path)
            elif platform.system() == "Darwin":
                subprocess.run(['open', image_path], check=True)
            else:
                subprocess.run(['xdg-open', image_path], check=True)
        except subprocess.CalledProcessError as e:
            print(f"Error opening image: {e}")
        except FileNotFoundError:
            print("xdg-open not found. Ensure you are on a Linux desktop environment.")

    def reduce_image_size(self):
        if not self._has_pages():
            return
        message = "Reduce pixels by half for all pages\n"
        message += "Blackness scale: " + str(self.blackness_scale.get())
        if not messagebox.askokcancel("Reduce pixels by half", message):
            print("canceled")
            return
        self._push_undo_state("Reduce image size", pages=range(self.num_pages), include_images=True)
        for i in range(self.num_pages):
            self.image_processor.reduce_image_size(i, self.blackness_scale.get())
        self.draw_image_with_filters()

    def regenerate_images(self, record_undo=True):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Regenerate images\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Blackness scale: " + str(self.blackness_scale.get())
            if not messagebox.askokcancel("Regenerate Images", message):
                print("canceled")
                return
        if record_undo:
            self._push_undo_state("Regenerate images", pages=loop, include_images=True)
        for i in loop:
            self.image_processor.regenerate_images(i, self.blackness_scale.get())
        #if self.fast_editing_mode.get() == True:
        self.draw_image_with_filters()

    def draw_unautosnapped_half_notes_all_pages(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = (
                "Draw on unautosnapped half/whole notes\n"
                f"Pages (inclusive): {loop[0]}:{loop[-1]}\n\n"
                "This opens all unautosnapped half/whole notes in a single image so you can "
                "close gaps in their outlines, then automatically auto-extends them."
            )
            if not messagebox.askokcancel("Draw on unautosnapped half/whole notes", message):
                print("canceled")
                return

        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        first_pass = True
        total_extended_all_passes = 0

        while True:
            combined_image, placements = self.image_processor.build_unautosnapped_half_notes_sheet(loop)
            if combined_image is None or not placements:
                if first_pass:
                    messagebox.showinfo(
                        "Draw on unautosnapped half/whole notes",
                        "No unautosnapped half/whole notes found on the selected pages."
                    )
                    self._set_status("No unautosnapped half/whole notes found")
                break
            first_pass = False

            affected_pages = sorted({p[0] for p in placements})
            image_path = os.path.join(self.image_processor.dirname, 'SheetsMusic', 'Annotated', 'half_notes_all.jpg')
            os.makedirs(os.path.dirname(image_path), exist_ok=True)
            cv.imwrite(image_path, combined_image, [cv.IMWRITE_JPEG_QUALITY, 95])
            self.open_sub_image(image_path)

            prompt = (
                f"Found {len(placements)} unautosnapped half/whole note(s) across {len(affected_pages)} page(s).\n\n"
                "What to do:\n"
                "1. In the image editor that just opened, draw black lines to close any open gaps "
                "in the outlines of the half/whole notes (do not resize the image).\n"
                "2. Save the image in the editor.\n"
                "3. Return here and click OK to reload your edits and auto-extend the notes.\n\n"
                "Click Cancel to stop without applying changes."
            )
            if not messagebox.askokcancel("Draw on unautosnapped half/whole notes", prompt):
                print("canceled")
                break

            reload_image = cv.imread(image_path, cv.IMREAD_COLOR)
            if reload_image is None or reload_image.shape[:2] != combined_image.shape[:2]:
                messagebox.showerror(
                    "Error",
                    "Could not reload half_notes_all.jpg or its dimensions changed. Make sure the image was saved without resizing."
                )
                break

            self._push_undo_state("Draw on unautosnapped half/whole notes", pages=affected_pages, include_images=True)
            modified_pages = self.image_processor.apply_unautosnapped_half_notes_sheet(
                reload_image, placements, self.blackness_scale.get(), original_image=combined_image
            )
            for page_index in modified_pages:
                if page_index < len(self.image_processor.images_filenames) and self.image_processor.images_filenames[page_index]:
                    fname = self.image_processor.images_filenames[page_index]
                    if os.path.isdir(os.path.dirname(fname)):
                        cv.imwrite(fname, self.image_processor.images[page_index])

            # Auto-extend half/whole notes without using Note width %
            pass_extended = 0
            for page_index in affected_pages:
                ext = self.image_processor.auto_extend_notes_auto(
                    page_index, self.debugging.get(), erode_strength, only_half_whole=True
                )
                pass_extended += ext
                print(f"Page {page_index}: {ext} half/whole note(s) auto-extended")
            total_extended_all_passes += pass_extended
            self.draw_image_with_filters()

            # Check for any remaining unautoextended half/whole notes across the selected pages
            remaining_count = 0
            for page_index in loop:
                if self.image_processor.is_list_iterable(self.image_processor.notes[page_index]):
                    for n in self.image_processor.notes[page_index]:
                        if n.auto_extended == False and n.note_type in ("half", "whole"):
                            remaining_count += 1

            if remaining_count > 0:
                retry = messagebox.askyesno(
                    "Unautoextended Half/Whole Notes Remaining",
                    f"Auto-extended {pass_extended} half/whole note(s).\n\n"
                    f"{remaining_count} unautoextended half/whole note(s) still remain.\n\n"
                    "Would you like to draw on them again?\n"
                    "• Yes: Re-open the remaining notes to draw on them.\n"
                    "• No: Remove the remaining unautoextended half/whole notes."
                )
                if retry:
                    continue
                removed = 0
                for page_index in loop:
                    if self.image_processor.is_list_iterable(self.image_processor.notes[page_index]):
                        for idx in range(len(self.image_processor.notes[page_index]) - 1, -1, -1):
                            n = self.image_processor.notes[page_index][idx]
                            if n.auto_extended == False and n.note_type in ("half", "whole"):
                                self.image_processor.notes[page_index].pop(idx)
                                removed += 1
                print(f"Removed {removed} remaining unautoextended half/whole note(s)")
                self.draw_image_with_filters()
                self._set_status(
                    f"Auto-extended {total_extended_all_passes}, removed {removed} unautoextended half/whole note(s)"
                )
                break
            else:
                self._set_status(f"All half/whole notes auto-extended ({total_extended_all_passes} updated)")
                break

    def review_accidentals_on_sheet(self, accidental_type=None):
        if not self._has_pages():
            return
        label = accidental_type.replace("_", " ") if accidental_type else "all accidentals"
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = f"Display {label} on a single image (mark any to delete)\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1])
            if not messagebox.askokcancel(f"Display {label}", message):
                print("canceled")
                return

        combined_image, placements = self.image_processor.build_accidentals_review_sheet(
            loop, accidental_type=accidental_type
        )
        if combined_image is None or not placements:
            messagebox.showinfo(f"Display {label}", f"No {label} found on the selected pages.")
            self._set_status(f"No {label} found")
            return

        affected_pages = sorted({p[0] for p in placements})
        fname = f"accidentals_{accidental_type or 'all'}.jpg"
        image_path = os.path.join(self.image_processor.dirname, 'SheetsMusic', 'Annotated', fname)
        os.makedirs(os.path.dirname(image_path), exist_ok=True)
        cv.imwrite(image_path, combined_image, [cv.IMWRITE_JPEG_QUALITY, 95])
        # Read back JPEG-encoded baseline so untouched tiles ignore initial JPEG compression noise
        baseline_image = cv.imread(image_path, cv.IMREAD_COLOR)
        if baseline_image is None:
            baseline_image = combined_image
        self.open_sub_image(image_path)

        prompt = (
            f"Found {len(placements)} {label} across {len(affected_pages)} page(s).\n"
            "Mark on any accidental you want to delete, save the image, then press OK."
        )
        if not messagebox.askokcancel(f"Display {label}", prompt):
            print("canceled")
            return

        edited_image = cv.imread(image_path, cv.IMREAD_COLOR)
        if edited_image is None or edited_image.shape[:2] != baseline_image.shape[:2]:
            messagebox.showerror(
                "Error",
                f"Could not reload {fname} or its dimensions changed. Make sure the image was saved without resizing."
            )
            return

        marked = self.image_processor.find_marked_accidentals_from_sheet(baseline_image, edited_image, placements)
        if not marked:
            self._set_status(f"No marked {label} to delete")
            print(f"No marked {label} to delete")
            return

        pages_to_modify = sorted({p for p, _ in marked})
        self._push_undo_state(f"Delete marked {label}", pages=pages_to_modify)

        deleted_per_page = {}
        for page_index, acc in marked:
            accs = self.image_processor.accidentals[page_index]
            if accs and acc in accs:
                accs.remove(acc)
                deleted_per_page[page_index] = deleted_per_page.get(page_index, 0) + 1

        total_deleted = sum(deleted_per_page.values())
        for p in loop:
            print(f"Page {p}: deleted {deleted_per_page.get(p, 0)} {label}")
        print(f"Total deleted {label}: {total_deleted} across {len(loop)} page(s)")
        self._clear_current_feature()
        self.draw_image_with_filters()
        self._set_status(f"Deleted {total_deleted} marked {label} across {len(deleted_per_page)} page(s)")

    def remove_unautosnapped_notes(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Remove unautosnapped notes\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Remove Unautosnapped notes", message):
                print("canceled")
                return
        self._push_undo_state("Remove unautosnapped notes", pages=loop)
        count = 0
        for i in loop:
            count += self.image_processor.remove_unautosnapped_notes(i)
        print(count, "unautosnapped notes removed")
        self.draw_image_with_filters()

    def handle_half_and_quarter_note_overlap(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Handle half and quarter note overlap\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Handle half and quarter note overlap", message):
                print("canceled")
                return
        self._push_undo_state("Handle half/quarter overlap", pages=loop)
        for i in loop:
            self.image_processor.handle_half_and_quarter_note_overlap(i)
        self.draw_image_with_filters()

    def determine_if_notes_are_on_line(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Determine if quarter notes are on line\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Erode strength scale: " + str(self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get())
            if not messagebox.askokcancel("Extend Notes", message):
                print("canceled")
                return
        self._push_undo_state("Detect line or space", pages=loop)
        for i in loop:
            self.image_processor.determine_if_notes_are_on_line(i, self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get())
        self.draw_image_with_filters()

    def determine_if_notes_are_on_line_auto(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Determine if notes are on line or space (Auto)\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Detect Line or Space (Auto)", message):
                print("canceled")
                return
        self._push_undo_state("Detect line or space (auto)", pages=loop)
        self.config(cursor="watch")
        self._set_status("Detecting notes on line/space (auto)...")
        self.update_idletasks()
        try:
            for i in loop:
                self.image_processor.determine_if_notes_are_on_line_auto(i)
        finally:
            self.config(cursor="")
        self.draw_image_with_filters()
        self._set_status("Finished auto line/space detection")

    def fill_in_white_spots_for_quarter_notes(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Fill in white spots for quarter notes\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1])
            if not messagebox.askokcancel("Fill in white spots for quarter notes", message):
                print("canceled")
                return
        self._push_undo_state("Fill quarter-note white spots", pages=loop, include_images=True)
        self.config(cursor="watch")
        self._set_status("Filling white spots in quarter notes...")
        self.update_idletasks()
        total_filled = 0
        try:
            for i in loop:
                filled = self.image_processor.fill_in_white_spots_for_quarter_notes(i, self.blackness_scale.get())
                total_filled += filled
                if filled > 0 and i < len(self.image_processor.images_filenames):
                    cv.imwrite(self.image_processor.images_filenames[i], self.image_processor.images[i])
        finally:
            self.config(cursor="")
        print(f"Filled {total_filled} quarter-note white spot(s) across {len(loop)} page(s)")
        self.draw_image_with_filters()
        self._set_status(f"Filled {total_filled} quarter-note white spot(s)")

    def fill_holes_in_page_quarter_notes(self):
        """Fill white holes inside all already-identified quarter notes across the active Mode's pages (undoable)."""
        if not self._has_pages():
            return
        loop = list(self.get_loop_array_based_on_feature_mode())
        if not loop:
            return
        message = "Fill holes in identified quarter notes\n"
        message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1])
        if not messagebox.askokcancel("Fill holes in identified quarter notes", message):
            print("canceled")
            return
        self._push_undo_state("Fill holes in quarter notes", pages=loop, include_images=True)
        self.config(cursor="watch")
        self._set_status("Filling holes in identified quarter notes...")
        self.update_idletasks()
        total_notes_fixed = 0
        total_px_filled = 0
        try:
            for i in loop:
                notes_fixed, px_filled = self.image_processor.fill_holes_in_identified_quarter_notes(i)
                total_notes_fixed += notes_fixed
                total_px_filled += px_filled
                if px_filled > 0 and i < len(self.image_processor.images_filenames) and self.image_processor.images_filenames[i]:
                    fname = self.image_processor.images_filenames[i]
                    if os.path.isdir(os.path.dirname(fname)):
                        cv.imwrite(fname, self.image_processor.images[i])
        finally:
            self.config(cursor="")
        if total_px_filled > 0:
            self.draw_image_with_filters()
            msg = f"Filled holes in {total_notes_fixed} quarter note(s) ({total_px_filled} px) across {len(loop)} page(s)"
            print(msg)
            self._set_status(msg)
        else:
            if self._undo_stack:
                self._undo_stack.pop()
            self._set_status(f"No holes found in identified quarter notes across {len(loop)} page(s)")

    def fill_holes_in_selected_quarter_note(self):
        """Fill white holes inside the currently selected quarter note (undoable)."""
        if not self._has_pages():
            return
        f = self.current_feature
        if f is None or not isinstance(f, Note) or getattr(f, "note_type", "") != "quarter":
            self._set_status("Select a quarter note first to fill its holes")
            return
        self._push_undo_state("Fill holes in selected quarter note", pages=[self.image_index], include_images=True)
        notes_fixed, px_filled = self.image_processor.fill_holes_in_identified_quarter_notes(
            self.image_index, target_note=f
        )
        if px_filled > 0:
            if self.image_index < len(self.image_processor.images_filenames) and self.image_processor.images_filenames[self.image_index]:
                fname = self.image_processor.images_filenames[self.image_index]
                if os.path.isdir(os.path.dirname(fname)):
                    cv.imwrite(fname, self.image_processor.images[self.image_index])
            self.draw_image_with_filters()
            msg = f"Filled {px_filled} hole pixel(s) in selected quarter note"
            print(msg)
            self._set_status(msg)
        else:
            if self._undo_stack:
                self._undo_stack.pop()
            self._set_status("No holes found in selected quarter note")

    def auto_extend_notes(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        upper_pct = int(round(self.note_width_ratio_scale.get()))
        lower_pct = min(upper_pct, int(round(self.note_width_ratio_lower_scale.get())))
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Auto extend notes\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += f"Note width %: {upper_pct}% → {lower_pct}% (-5% steps)\n"
            message += "Erode strength scale: " + str(self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get())
            if not messagebox.askokcancel("Auto extend notes", message):
                print("canceled")
                return
        self._push_undo_state("Auto extend notes", pages=loop)
        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        debugging = self.debugging.get()
        self.config(cursor="watch")
        self._set_status(f"Auto-extending notes on {len(loop)} page(s)...")
        self.update_idletasks()
        total_extended = 0
        try:
            if len(loop) > 1:
                self._run_parallel_pages(
                    loop, lambda p: self.image_processor._compute_morph_image(p, "intersection", erode_strength)
                )
            for i in loop:
                ext = self.image_processor.auto_extend_notes(
                    i, upper_pct, debugging, erode_strength, lower_width_ratio=lower_pct
                )
                total_extended += ext
                print(f"Page {i}: {ext} note(s) auto-extended")
        finally:
            self.config(cursor="")
        print(f"Total notes auto-extended: {total_extended} across {len(loop)} page(s)")
        self.draw_image_with_filters()

    def auto_extend_notes_auto(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Auto extend auto (estimates note width automatically)\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Erode strength scale: " + str(erode_strength)
            if not messagebox.askokcancel("Auto extend auto", message):
                print("canceled")
                return
        self._push_undo_state("Auto extend auto", pages=loop)
        self.config(cursor="watch")
        self._set_status("Auto-extending notes (auto width)...")
        self.update_idletasks()
        debugging = self.debugging.get()
        total_extended = 0
        try:
            if len(loop) > 1:
                self._run_parallel_pages(
                    loop, lambda p: self.image_processor._compute_morph_image(p, "intersection", erode_strength)
                )
            for i in loop:
                ext = self.image_processor.auto_extend_notes_auto(i, debugging, erode_strength)
                total_extended += ext
                print(f"Page {i}: {ext} note(s) auto-extended")
        finally:
            self.config(cursor="")
        print(f"Total notes auto-extended: {total_extended} across {len(loop)} page(s)")
        self.draw_image_with_filters()
        self._set_status(f"Finished auto extend auto ({total_extended} extended)")

    def standard_auto_extending_sequence(self, detect_line_or_space=False):
        if not self._has_pages():
            return
        self._sync_clef_interpretation()
        overwrite = self.overwrite_regions.get()
        loop = self.get_loop_array_based_on_feature_mode()
        erode_strength = self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get()
        title = (
            "Standard auto extending sequence for non computer generated images"
            if detect_line_or_space
            else "Standard auto extending sequence"
        )
        if loop == "single":
            loop = [self.image_index]
        else:
            message = f"{title}:\n"
            message += "1. Auto extend notes (auto width)\n"
            message += "2. Handle half/quarter note overlap\n"
            message += "3. Remove unautosnapped notes\n"
            if detect_line_or_space:
                message += "4. Detect if notes are on line or space (Auto)\n"
                message += "5. Calculate note letters\n\n"
            else:
                message += "4. Calculate note letters\n\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Overwrite letters: " + str(overwrite) + "\n"
            message += "Erode strength scale: " + str(erode_strength)
            if not messagebox.askokcancel(title, message):
                print("canceled")
                return
        self._push_undo_state(title, pages=loop)
        self.config(cursor="watch")
        self._set_status(f"Running {title.lower()}...")
        self.update_idletasks()
        debugging = self.debugging.get()
        alto = self.interpret_treble_as_alto.get()
        tenor = self.interpret_bass_as_tenor.get()
        removed_count = 0
        total_extended = 0
        total_assigned = 0
        try:
            if len(loop) > 1:
                self._run_parallel_pages(
                    loop, lambda p: self.image_processor._compute_morph_image(p, "intersection", erode_strength)
                )
            for i in loop:
                ext = self.image_processor.auto_extend_notes_auto(i, debugging, erode_strength)
                total_extended += ext
                self.image_processor.handle_half_and_quarter_note_overlap(i)
                removed_count += self.image_processor.remove_unautosnapped_notes(i)
                if detect_line_or_space:
                    self.image_processor.determine_if_notes_are_on_line_auto(i)
                self.generate_regions_keeping_staff_line_groups(i)
                page_assigned = self.image_processor.calculate_all_notes_using_staff_lines(i, overwrite)
                total_assigned += page_assigned
                print(f"Page {i}: {ext} note(s) auto-extended, {page_assigned} note(s) assigned letters")
        finally:
            self.config(cursor="")
        print(f"Total notes auto-extended: {total_extended} across {len(loop)} page(s)")
        print(f"Total notes assigned letters: {total_assigned} across {len(loop)} page(s)")
        print(removed_count, "unautosnapped notes removed")
        self.draw_image_with_filters()
        self._set_status(f"{title} done ({total_extended} extended, {total_assigned} labeled, {removed_count} removed)")

    def clear_combobox(self, event=None):
        if hasattr(self, "canvas"):
            self.canvas.focus_set()
        else:
            self.selected_label.focus()

    def reset_note_and_accidental_letters(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Reset note & accidental letters", pages=loop)
        for i in loop:
            if self.image_processor.notes[i] is not None:
                for note in self.image_processor.notes[i]:
                    note.letter = ""
                    note.accidental = ""
            if self.image_processor.accidentals[i] is not None:
                for acc in self.image_processor.accidentals[i]:
                    acc.letter = ""
        self.draw_image_with_filters()

    def reset_note_is_on_line(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Reset note on-line status", pages=loop)
        for i in loop:
            print("reset quarter note is_on_line", i)
            if self.image_processor.notes[i] is not None:
                for note in self.image_processor.notes[i]:
                    if note.note_type == "quarter":
                        note.is_on_line = None
        self.draw_image_with_filters()

    def mark_half_whole_notes_unautoextended(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Mark half/whole notes unautoextended", pages=loop)
        count = 0
        for i in loop:
            if self.image_processor.notes[i] is not None:
                for note in self.image_processor.notes[i]:
                    if note.note_type in ("half", "whole"):
                        note.auto_extended = False
                        count += 1
        print(f"Marked {count} half/whole note(s) as unautoextended across {len(loop)} page(s)")
        self._set_status(f"Marked {count} half/whole note(s) as unautoextended")
        self.draw_image_with_filters()

    def set_key_for_current_page(self):
        if not self._has_pages():
            return
        self._push_undo_state("Set key for page", pages=[self.image_index])
        topleft = [0,0]
        bottomright = [self.image_processor.image_widths[self.image_index] - 1, self.image_processor.image_heights[self.image_index] - 1]
        print("key set on page", self.image_index)
        key = self.key_type.get()
        if key == "None":
            print("key is none", "on page", self.image_index)
            # todo get rid of all accidentals for none key
            self.image_processor.reset_accidentals(self.image_index, topleft, bottomright)
        elif "sharp" in key:
            num_sharp = int(key[0])
            letters = self.sharp_order[0: num_sharp]
            print("Key: ", key, "letters: ", letters, "on page", self.image_index)
            self.image_processor.set_key(self.image_index, topleft, bottomright, "sharp", letters)
        elif "flat" in key:
            num_flat = int(key[0])
            letters = self.flat_order[0: num_flat]
            print("Key: ", key, "letters: ", letters, "on page", self.image_index)
            self.image_processor.set_key(self.image_index, topleft, bottomright, "flat", letters)
        else:
            print("someghing bad happened with key combobox values")

        self.draw_image_with_filters()

    def set_key(self, topleft, bottomright):
        if not self._has_pages():
            return
        loop_array = "single"#self.get_loop_array_based_on_feature_mode()
        if loop_array == "single":
            loop_array = [self.image_index]
        self._push_undo_state("Set key", pages=loop_array)
        for i in loop_array:
            key = self.key_type.get()
            if key == "None":
                print("key is none")
                #todo get rid of all accidentals for none key
                self.image_processor.reset_accidentals(i, topleft, bottomright)
            elif "sharp" in key:
                num_sharp = int(key[0])
                letters = self.sharp_order[0: num_sharp]
                print("Key: ", key, "letters: ", letters)
                self.image_processor.set_key(i, topleft, bottomright, "sharp", letters)
            elif "flat" in key:
                num_flat = int(key[0])
                letters = self.flat_order[0: num_flat]
                print("Key: ", key, "letters: ", letters)
                self.image_processor.set_key(i, topleft, bottomright, "flat", letters)
            else:
                print("someghing bad happened with key combobox values")
        self.draw_image_with_filters()

    def get_barlines(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Generate barlines", pages=loop)
        for i in loop:
            self.image_processor.get_barlines(i, self.erode_strength_scale.get() / 100 * self.erode_strength_multiplier.get())
        self.draw_image_with_filters()

    def extend_notes(self, up, down, left, right):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()

        direction = "up"
        if up == 1:
            direction = "up"
        elif down == 1:
            direction = "down"
        elif left == 1:
            direction = "left"
        else:
            direction = "right"
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Extend notes " + direction + "\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Extend Notes", message):
                print("canceled")
                return
        self._push_undo_state(f"Extend notes {direction}", pages=loop)
        for i in loop:
            if up == 1:
                print("extend notes up", i)
            if down == 1:
                print("extend notes down", i)
            if left == 1:
                print("extend notes left", i)
            if right == 1:
                print("extend notes right", i)
            self.image_processor.extend_notes(i, up, down, left, right)
        self.draw_image_with_filters()

    def extend_notes_all_directions(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Extend notes in all directions\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            if not messagebox.askokcancel("Extend Notes", message):
                print("canceled")
                return
        self._push_undo_state("Extend notes all directions", pages=loop)
        for i in loop:
            print("extend notes in all directions", i)
            self.image_processor.extend_notes(i, 1, 1, 1, 1)

        self.draw_image_with_filters()

    def set_filter(self):
        print("Filter values: ", end =" ")
        for i in self.filter_list:
            print(i.get(), end=" ")
        print()
        self.draw_image_with_filters()

    def get_loop_array_based_on_feature_mode(self):
        mode = self.add_mode_combobox.get()
        if mode == "This Page and Onward":
            return range(self.image_index, self.num_pages, 1)
        if mode == "All pages":
            return range(self.num_pages)
        if mode == "This Page Only":
            return [self.image_index]
        return [self.image_index] if self._has_pages() else []

    def generate_staff_lines_diagonal_by_traversing_vertical_line(self, override=False):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Generate staff lines", pages=loop)
        check_num_clefs_and_staff_lines = False
        for i in loop:
            if i == self.image_index:
                check_num_clefs_and_staff_lines = False
            else:
                check_num_clefs_and_staff_lines = True
            if override == True:
                check_num_clefs_and_staff_lines = False
            self.image_processor.get_staff_lines_diagonal_by_traversing_vertical_line(
                i, check_num_clefs_and_staff_lines, self.treble_clef_margin.get(),
                correct_staff_lines=self.correct_staff_line_angles.get(),
            )
        self.draw_image_with_filters()

    def generate_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(self, override=False):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Generate staff lines (erode)", pages=loop)
        check_num_clefs_and_staff_lines = False
        for i in loop:
            if i == self.image_index:
                check_num_clefs_and_staff_lines = False
            else:
                check_num_clefs_and_staff_lines = True
            if override == True:
                check_num_clefs_and_staff_lines = False
            self.image_processor.get_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(
                i, check_num_clefs_and_staff_lines, self.treble_clef_margin.get(),
                correct_staff_lines=self.correct_staff_line_angles.get(),
            )
        self.draw_image_with_filters()

    def generate_regions_keeping_staff_line_groups(self, page_index):
        if self.image_processor.all_clefs[page_index] is not None:
            self.image_processor.all_clefs[page_index].clear()
        if self.image_processor.regions[page_index] is not None:
            groups = self.image_processor.get_all_region_staff_line_groups(page_index)
            self.image_processor.regions[page_index].clear()
        self.image_processor.sort_clefs(page_index)
        self.image_processor.get_clef_regions(page_index)
        self.image_processor.sort_barlines(page_index, error=30)
        self.image_processor.split_regions_by_bar(page_index)
        self.image_processor.find_notes_and_accidentals_in_region(page_index)

    def _sync_clef_interpretation(self):
        if self.image_processor is not None:
            self.image_processor.interpret_treble_as_alto = self.interpret_treble_as_alto.get()
            self.image_processor.interpret_bass_as_tenor = self.interpret_bass_as_tenor.get()

    def calculate_notes_for_regions_using_staff_lines(self, overwrite):
        if not self._has_pages():
            return
        self._sync_clef_interpretation()
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Calculate Notes\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Overwrite: " + str(overwrite)
            if not messagebox.askokcancel("Calculate Notes", message):
                print("canceled")
                return
        self._push_undo_state("Calculate note letters", pages=loop)
        total_assigned = 0
        total_changed = 0
        for i in loop:
            before_letters = {id(n): (n.letter or "").upper() for n in (self.image_processor.notes[i] or [])}
            self.generate_regions_keeping_staff_line_groups(i)
            page_assigned = self.image_processor.calculate_all_notes_using_staff_lines(i, overwrite)
            page_changed = sum(
                1 for n in (self.image_processor.notes[i] or [])
                if (n.letter or "").upper() != before_letters.get(id(n), "")
            )
            total_assigned += page_assigned
            total_changed += page_changed
            print(f"Page {i}: {page_assigned} note(s) assigned letters ({page_changed} changed)")
        print(f"Total notes assigned letters: {total_assigned} ({total_changed} changed) across {len(loop)} page(s)")
        self.draw_image_with_filters()

    def calculate_notes_for_regions_using_staff_lines_single_page(self, overwrite, page_index):
        self._sync_clef_interpretation()
        print("calculate notes using staff lines page", page_index)
        self.generate_regions_keeping_staff_line_groups(page_index)
        self.image_processor.calculate_all_notes_using_staff_lines(page_index, overwrite)
        self.draw_image_with_filters()

    def calculate_notes_for_distorted_staff_lines_viterbi(self, overwrite):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Calculate note letters for distorted image (Viterbi staff curve tracker - Auto)\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Overwrite: " + str(overwrite)
            if not messagebox.askokcancel("Calculate Notes (Viterbi Auto)", message):
                print("canceled")
                return
        self._sync_clef_interpretation()
        self._push_undo_state("Calculate letters (Viterbi auto)", pages=loop)
        self.config(cursor="watch")
        self._set_status(f"Tracking distorted staff curves (Viterbi) across {len(loop)} page(s)...")
        self.update_idletasks()
        staff_err = self.staff_line_error_scale.get()
        before_by_page = {}
        try:
            for i in loop:
                before_by_page[i] = {id(n): (n.letter or "").upper() for n in (self.image_processor.notes[i] or [])}
                self.generate_regions_keeping_staff_line_groups(i)
            batch_assigned = self.image_processor.calculate_notes_for_distorted_staff_lines_viterbi_batch(
                loop, staff_line_error=staff_err, overwrite=overwrite
            )
        finally:
            self.config(cursor="")
        total_assigned = 0
        total_changed = 0
        for i, page_assigned in batch_assigned:
            before_letters = before_by_page.get(i, {})
            page_changed = sum(
                1 for n in (self.image_processor.notes[i] or [])
                if (n.letter or "").upper() != before_letters.get(id(n), "")
            )
            total_assigned += page_assigned
            total_changed += page_changed
            print(f"Page {i}: {page_assigned} note(s) assigned letters ({page_changed} changed)")
        print(f"Total notes assigned letters: {total_assigned} ({total_changed} changed) across {len(loop)} page(s)")
        self.draw_image_with_filters()
        self._set_status(f"Finished distorted staff curve letter calculation ({total_assigned} labeled)")

    def calculate_accidental_letter_by_finding_closest_note(self, overwrite):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Calculate accidental letter by finding closest note\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Overwrite: " + str(overwrite) + "\n"
            if not messagebox.askokcancel("Calculate Accidentals", message):
                print("canceled")
                return
        self._push_undo_state("Calculate accidental letters", pages=loop)
        total_assigned = 0
        total_changed = 0
        for i in loop:
            before_letters = {id(a): (a.letter or "").upper() for a in (self.image_processor.accidentals[i] or [])}
            page_assigned = self.image_processor.calculate_accidental_letter_by_finding_closest_note(i, overwrite)
            page_changed = sum(
                1 for a in (self.image_processor.accidentals[i] or [])
                if (a.letter or "").upper() != before_letters.get(id(a), "")
            )
            total_assigned += page_assigned
            total_changed += page_changed
            print(f"Page {i}: {page_assigned} accidental(s) assigned letters ({page_changed} changed)")
        print(f"Total accidentals assigned letters: {total_assigned} ({total_changed} changed) across {len(loop)} page(s)")
        self.draw_image_with_filters()

    def calculate_note_accidentals_for_regions(self, overwrite):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        else:
            message = "Calculate note accidentals\n"
            message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
            message += "Overwrite: " + str(overwrite) + "\n"
            if not messagebox.askokcancel("Calculate Note Accidentals", message):
                print("canceled")
                return
        self._push_undo_state("Calculate note accidentals", pages=loop)
        for i in loop:
            print("Calculate note accidentals page", i)
            note_height = self.image_processor.get_note_height(i)
            self.generate_regions_keeping_staff_line_groups(i)
            if self.image_processor.regions[i] is not None:
                for region in self.image_processor.regions[i]:
                    region.find_accidental_for_note(overwrite, note_height)
        self.draw_image_with_filters()

    def clear_region(self):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        self._push_undo_state("Clear regions", pages=loop)
        for i in loop:
            self.image_processor.regions[i] = []
        self.draw_image_with_filters()

    def clear_note_type(self, type):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        message = "Reset " + type + "\n"
        message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
        if not messagebox.askokcancel("Reset note", message):
            print("canceled")
            return
        self._push_undo_state(f"Clear {type} notes", pages=loop)
        for i in loop:
            if self.image_processor.is_list_iterable(self.image_processor.notes[i]):
                for j in range(len(self.image_processor.notes[i]) - 1, - 1, -1):
                    note = self.image_processor.notes[i][j]
                    if note.note_type == type:
                        #print(note.is_half_note)
                        self.image_processor.notes[i].remove(note)
        self.draw_image_with_filters()

    def clear_accidental_type(self, type):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        message = "Reset " + type + "\n"
        message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
        if not messagebox.askokcancel("Reset accidental", message):
            print("canceled")
            return
        self._push_undo_state(f"Clear {type} accidentals", pages=loop)
        total_deleted = 0
        for i in loop:
            page_deleted = 0
            if self.image_processor.is_list_iterable(self.image_processor.accidentals[i]):
                for j in range(len(self.image_processor.accidentals[i]) - 1, - 1, -1):
                    acc = self.image_processor.accidentals[i][j]
                    if acc.type == type:
                        self.image_processor.accidentals[i].remove(acc)
                        page_deleted += 1
            total_deleted += page_deleted
            print(f"Page {i}: deleted {page_deleted} {type} accidental(s)")
        print(f"Total deleted {type} accidentals: {total_deleted} across {len(loop)} page(s)")
        self.draw_image_with_filters()

    def clear_feature(self, feature_type):
        if not self._has_pages():
            return
        loop = self.get_loop_array_based_on_feature_mode()
        if loop == "single":
            loop = [self.image_index]
        message = "Reset " + feature_type + "\n"
        message += "Pages(inclusive): " + str(loop[0]) + ":" + str(loop[-1]) + "\n"
        if not messagebox.askokcancel("Reset feature", message):
            print("canceled")
            return
        self._push_undo_state(f"Clear {feature_type}", pages=loop)
        total_deleted = 0
        for i in loop:
            existing = self.image_processor.array_types_dict[feature_type][i]
            page_deleted = len(existing) if self.image_processor.is_list_iterable(existing) else 0
            self.image_processor.array_types_dict[feature_type][i] = []
            total_deleted += page_deleted
            print(f"Page {i}: deleted {page_deleted} {feature_type}(s)")
        print(f"Total deleted {feature_type}: {total_deleted} across {len(loop)} page(s)")
        self.draw_image_with_filters()
