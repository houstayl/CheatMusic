import cv2 as cv
import numpy as np


class ReviewSheetMixin:
    """Contact-sheet builders/parsers for reviewing unautosnapped half notes and accidentals."""

    def get_unautosnapped_half_note_images_uniform(self, page_index):
        notes = self.notes[page_index]
        image_coordinates = []
        #Find all unautosnapped half notes
        if self.is_list_iterable(notes):
            for note in notes:
                if note.note_type in ["half", "whole"] and note.auto_extended is False:
                    #Get slightly zoomed out cropped image of half notes
                    note_height = self.get_note_height(page_index)
                    coordinate = [max(note.center[0] - note_height, 0), max(note.center[1] - note_height, 0), min(note.center[0] + note_height, self.image_widths[page_index] - 1), min(note.center[1] + note_height, self.image_heights[page_index] - 1)]
                    image_coordinates.append(coordinate)
            print(len(image_coordinates), "unautosnapped half notes on page", page_index)
        else:
            print("No notes on page", page_index)
        return image_coordinates

    def build_unautosnapped_half_notes_sheet(self, page_indices, max_cols=10):
        """
        Collect all unautosnapped half/whole note crops across page_indices and
        pack them into a single combined grid image.

        Returns (combined_image, placements) where each placement is a tuple:
        (page_index, coord, x0, y0, w, h). Returns (None, []) if none found.
        """
        crops = []
        for page_index in page_indices:
            coords = self.get_unautosnapped_half_note_images_uniform(page_index)
            page_img = self.images[page_index]
            for coord in coords:
                sub = page_img[coord[1]:coord[3], coord[0]:coord[2]]
                if sub.size == 0:
                    continue
                crops.append((page_index, coord, sub))

        if not crops:
            return None, []

        max_h = max(sub.shape[0] for _, _, sub in crops)
        max_w = max(sub.shape[1] for _, _, sub in crops)
        gap = max(8, min(max_h, max_w) // 2)
        cols = min(len(crops), max_cols)
        rows = (len(crops) + cols - 1) // cols

        step_x = max_w + gap
        step_y = max_h + gap
        canvas_h = rows * step_y + gap
        canvas_w = cols * step_x + gap
        combined_image = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)

        placements = []
        for idx, (page_index, coord, sub) in enumerate(crops):
            r = idx // cols
            c = idx % cols
            h, w = sub.shape[:2]
            y0 = gap + r * step_y
            x0 = gap + c * step_x
            combined_image[y0:y0 + h, x0:x0 + w] = sub
            placements.append((page_index, coord, x0, y0, w, h))

        return combined_image, placements

    def apply_unautosnapped_half_notes_sheet(self, combined_image, placements, blackness, original_image=None):
        """
        Slice each edited crop out of combined_image using placements and write
        it back into its corresponding page image, gray image, and bw image.
        When original_image is provided, only pixels changed by the user are
        merged back so overlapping half-note crops in chords do not overwrite
        each other and untouched pixels avoid JPEG re-compression artifacts.
        Returns the sorted list of modified page indices.
        """
        affected_pages = set()
        for page_index, coord, x0, y0, w, h in placements:
            edited = combined_image[y0:y0 + h, x0:x0 + w]
            if original_image is not None:
                orig = original_image[y0:y0 + h, x0:x0 + w]
                changed = np.max(np.abs(edited.astype(np.int16) - orig.astype(np.int16)), axis=2) > 25
                if not np.any(changed):
                    continue
                merged = self.images[page_index][coord[1]:coord[3], coord[0]:coord[2]].copy()
                merged[changed] = edited[changed]
                self.load_sub_image(page_index, coord, merged, blackness)
            else:
                self.load_sub_image(page_index, coord, edited, blackness)
            affected_pages.add(page_index)
        return sorted(affected_pages)

    def build_accidentals_review_sheet(self, page_indices, accidental_type=None, max_cols=12):
        """
        Collect all accidentals of `accidental_type` (or all accidentals if None)
        across `page_indices`, draw each accidental's boundary box on its cropped
        context patch, and pack them into a single combined grid image.

        Returns (combined_image, placements) where each placement is a tuple:
        (page_index, accidental_obj, x0, y0, w, h). Returns (None, []) if none found.
        """
        crops = []
        for page_index in page_indices:
            accs = self.accidentals[page_index]
            if not self.is_list_iterable(accs):
                continue
            page_img = self.images[page_index]
            if page_img is None:
                continue
            h_img, w_img = page_img.shape[:2]
            nh = self.get_note_height(page_index) if (
                self.is_list_iterable(self.staff_lines[page_index]) and len(self.staff_lines[page_index]) > 4
            ) else 14
            pad = max(6, int(round(nh * 0.6)))

            for acc in accs:
                if accidental_type is not None and acc.type != accidental_type:
                    continue
                ax0, ay0 = int(acc.topleft[0]), int(acc.topleft[1])
                ax1, ay1 = int(acc.bottomright[0]), int(acc.bottomright[1])
                cx0 = max(0, ax0 - pad)
                cy0 = max(0, ay0 - pad)
                cx1 = min(w_img, ax1 + pad)
                cy1 = min(h_img, ay1 + pad)
                if cx1 <= cx0 or cy1 <= cy0:
                    continue
                sub = page_img[cy0:cy1, cx0:cx1].copy()
                color = self.type_colors.get(acc.type, (0, 0, 255))
                cv.rectangle(sub, (ax0 - cx0, ay0 - cy0), (ax1 - cx0, ay1 - cy0), color, 1)
                crops.append((page_index, acc, sub))

        if not crops:
            return None, []

        max_h = max(sub.shape[0] for _, _, sub in crops)
        max_w = max(sub.shape[1] for _, _, sub in crops)
        gap = max(8, min(max_h, max_w) // 3)
        cols = min(len(crops), max_cols)
        rows = (len(crops) + cols - 1) // cols

        step_x = max_w + gap
        step_y = max_h + gap
        canvas_h = rows * step_y + gap
        canvas_w = cols * step_x + gap
        combined_image = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)

        placements = []
        for idx, (page_index, acc, sub) in enumerate(crops):
            r = idx // cols
            c = idx % cols
            h, w = sub.shape[:2]
            y0 = gap + r * step_y
            x0 = gap + c * step_x
            combined_image[y0:y0 + h, x0:x0 + w] = sub
            placements.append((page_index, acc, x0, y0, w, h))

        return combined_image, placements

    @staticmethod
    def find_marked_accidentals_from_sheet(baseline_image, edited_image, placements, diff_thresh=45):
        """
        Compare `edited_image` against `baseline_image` for each tile in `placements`.
        Returns list of (page_index, accidental_obj) pairs whose tile was marked by the user.
        """
        marked = []
        for page_index, acc, x0, y0, w, h in placements:
            orig_tile = baseline_image[y0:y0 + h, x0:x0 + w]
            edit_tile = edited_image[y0:y0 + h, x0:x0 + w]
            diff = np.max(np.abs(edit_tile.astype(np.int16) - orig_tile.astype(np.int16)), axis=2)
            changed_px = int(np.count_nonzero(diff > diff_thresh))
            min_px = max(6, int(0.005 * w * h))
            if changed_px >= min_px:
                marked.append((page_index, acc))
        return marked

    def remove_unautosnapped_notes(self, page_index):
        count = 0
        print("remove unautosnapped notes", page_index)
        if self.is_list_iterable(self.notes[page_index]):
            for i in range(len(self.notes[page_index]) - 1, -1, -1):
                 if self.notes[page_index][i].auto_extended == False:
                    self.notes[page_index].pop(i)
                    count += 1
        return count
