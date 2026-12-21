import math
import os
import threading
import cv2 as cv
import numpy as np
from Note import Note

_BATCH_TLS = threading.local()


class NoteProcessingMixin:
    """Half/quarter note detection, extension, morphological views, hole filling, overlap & line/space detection."""

    '''
    Extends half notes using flood fill. Cases for when staff line runs through the note or not
    '''
    def auto_extend_half_note(self, page_index, note, img, mask, note_height, note_width):
        rects = []
        #note_height = note_height - 4
        #adjustment = 2
        vertical_adjustment = 2
        horizontal_adjustment = 2
        if note.note_type == "whole":
            horizontal_adjustment = 7
        #cv.imwrite("ahalfnote.jpg", img)

        #traversing around the center and outward
        center_x, center_y = note.center

        # Calculate the maximum radius from the center to the rectangle's edges
        x_radius = note.get_width() // 2
        y_radius = note.get_height() // 2
        max_radius = max(x_radius, y_radius)
        # Traverse outward from the center (perimeter ring only to avoid rescanning interior)
        h_img, w_img = img.shape[:2]
        for radius in range(max_radius + 1):
            for y_offset in range(-radius, radius + 1):
                for x_offset in range(-radius, radius + 1):
                    if radius > 0 and abs(x_offset) < radius and abs(y_offset) < radius:
                        continue
                    x_traverse = center_x + x_offset
                    y_traverse = center_y + y_offset

                    if (0 <= x_traverse < w_img and 0 <= y_traverse < h_img and
                            note.topleft[0] <= x_traverse <= note.bottomright[0] and
                            note.topleft[1] <= y_traverse <= note.bottomright[1]):
                        if img[y_traverse][x_traverse] == 0:
                            start_point = (x_traverse, y_traverse)
                            _, _, _, rect = cv.floodFill(img, mask, start_point, 0)
                            #print(rect)
                            x, y, width, height = rect
                            if height > note_height * 1.5 or width > note_height * 2:
                                print("Half note is open", note.center)
                            elif note_height > 0 and note_width > 0:
                                if rect != (0,0,0,0):
                                    if height / note_height < 1.3 and width / note_width < 1.3:
                                        rects.append(rect)
                                        #self.notes[page_index].append(Note([rect[0], rect[1]], [rect[0] + rect[2], rect[1] + rect[3]], "quarter", True))

                                if .5 < height / note_height < 1.3 and .3 < width / note_width < 1.3:
                                    #adjustment = int((note_height - height) / 2)
                                    if x <= center_x <= x + width and y <= center_y <= y + height:
                                        note.topleft = [max(0, x - horizontal_adjustment), max(0, y - vertical_adjustment)]
                                        note.bottomright = [min(w_img - 1, x + width + horizontal_adjustment), min(h_img - 1, y + height + vertical_adjustment)]
                                        note.reset_center()
                                        note.auto_extended = True
                                        note.is_on_line = False
                                    else:
                                        print("center not in resultant half note", center_x, center_y)
                                    return
                                if len(rects) == 2:
                                    top_rect = rects[0]
                                    bottom_rect = rects[1]
                                    # if second rect is above first rect
                                    if rects[1][1] < rects[0][1]:
                                        top_rect = rects[1]
                                        bottom_rect = rects[0]
                                    x_top, y_top, width_top, height_top = top_rect
                                    x_bottom, y_bottom, width_bottom, height_bottom = bottom_rect
                                    x_topleft = x_top
                                    x_bottomright = x_bottom
                                    if x_bottomright < x_topleft:
                                        x_topleft = x_bottom
                                        x_bottomright = x_top
                                        temp = width_bottom
                                        width_bottom = width_top
                                        width_top = temp
                                    if x_topleft <= center_x <= x_bottomright + width_bottom and y_top <= center_y <= y_bottom + height_bottom:

                                        # adjustment = int((note_height - height) / 2)
                                        note.topleft = [max(0, x_topleft - horizontal_adjustment), max(0, y_top - vertical_adjustment)]
                                        note.bottomright = [min(w_img - 1, x_bottomright + width_bottom + horizontal_adjustment),
                                                            min(h_img - 1, y_bottom + height_bottom + vertical_adjustment)]
                                        note.reset_center()
                                        note.center[1] = max(0, min(h_img - 1, y_top + height_top + int((y_bottom - (y_top + height_top)) / 2)))
                                        note.auto_extended = True
                                        note.is_on_line = True
                                    else:
                                        print("center not in resultant half note", center_x, center_y)
                                    return

        if len(rects) == 1:
            print("half note is probably open", note.center)
            '''
            x, y, width, height = rects[0]
            note.topleft = [x - horizontal_adjustment, y - vertical_adjustment]
            note.bottomright = [x + width + horizontal_adjustment, y + height + vertical_adjustment]
            note.reset_center()
            note.auto_extended = True
            '''

        else:
            print("couldnt autosnap half note ", len(rects), "rects")


    def _get_cached_bw_white_components(self, page_index):
        """Return cached (labels, stats, note_height) of 4-connected white regions in bw_images[page_index]."""
        self._ensure_caches()
        key = (page_index, "bw_white_cc")
        cached = self._morph_cache.get(key)
        if cached is not None:
            return cached
        bw = self.bw_images[page_index]
        note_height = max(4, int(self.get_note_height(page_index)))
        _, labels, stats, _ = cv.connectedComponentsWithStats(bw, connectivity=4)
        result = (labels, stats, note_height)
        self._cache_put(self._morph_cache, key, result, max_entries=6)
        return result

    @staticmethod
    def _is_half_note_rect_open(width, height, note_height, note_type):
        """Return True if a flood-filled white region is too large to be a closed half/whole note interior."""
        max_h = note_height * 1.5
        max_w = note_height * (2.5 if note_type == "whole" else 2.0)
        return height > max_h or width > max_w

    def _combine_half_note_pockets(self, page_index, r1, r2, note_height, note_type):
        """
        Check if two closed white pockets (x, y, w, h) form the top and bottom
        halves of a single on-line half/whole note bisected by a staff line
        (accounting for slanted half-note ovals where the top pocket sits slightly
        to the right of the bottom pocket).
        Returns (box, mid_y) if valid, else None.
        """
        if r1[1] <= r2[1]:
            top_r, bot_r = r1, r2
        else:
            top_r, bot_r = r2, r1
        xt, yt, wt, ht = top_r
        xb, yb, wb, hb = bot_r

        # Must be vertically separated by a thin staff-line gap (1 .. ~0.45 * note_height)
        gap_y = yb - (yt + ht)
        max_gap = max(5, int(round(note_height * 0.45)))
        if gap_y < 1 or gap_y > max_gap:
            return None

        # Horizontal proximity: slanted half notes have top pocket shifted right & bottom left
        horiz_gap = max(xt, xb) - min(xt + wt, xb + wb)
        if horiz_gap > max(3, int(round(note_height * 0.25))):
            return None

        x_left = min(xt, xb)
        x_right = max(xt + wt, xb + wb)
        total_w = x_right - x_left
        total_h = (yb + hb) - yt
        max_w = note_height * (2.5 if note_type == "whole" else 2.0)
        if total_h > note_height * 1.35 or total_w > max_w or total_h < max(4, note_height * 0.35):
            return None

        vertical_adjustment = 2
        horizontal_adjustment = 7 if note_type == "whole" else 2
        box = (
            max(0, x_left - horizontal_adjustment),
            max(0, yt - vertical_adjustment),
            min(self.image_widths[page_index] - 1, x_right + horizontal_adjustment),
            min(self.image_heights[page_index] - 1, yb + hb + vertical_adjustment),
        )
        mid_y = yt + ht + gap_y // 2
        return (box, mid_y)

    def _detect_half_note_at_click(self, page_index, center_x, center_y, note_type, force_single_pocket=False):
        """
        Auto-detect a half/whole note at a single click (center_x, center_y),
        automatically choosing between 1 flood-fill pocket (on-space) and 2
        flood-fill pockets (on-line, bisected by a staff line).
        When force_single_pocket=True (Shift+click), assumes on-space and does
        only 1 flood fill without searching for a second partner pocket.

        Returns (status, box, is_on_line, mid_y):
          - ("ok", (x0, y0, x1, y1), False, None) for 1-pocket on-space note
          - ("ok", (x0, y0, x1, y1), True, mid_y) for 2-pocket on-line note
          - ("open", None, None, None) if the note interior is open (leaks out)
          - ("none", None, None, None) if no valid note interior is found
        """
        if not (0 <= page_index < self.num_pages) or self.bw_images[page_index] is None:
            return ("none", None, None, None)
        labels, stats, note_height = self._get_cached_bw_white_components(page_index)
        h, w = labels.shape[:2]
        if not (0 <= center_y < h and 0 <= center_x < w):
            return ("none", None, None, None)

        max_search_y = max(5, int(round(note_height * 0.45)))
        max_search_x = max(4, int(round(note_height * 0.40)))

        def _get_rect(lbl):
            return (
                int(stats[lbl, cv.CC_STAT_LEFT]),
                int(stats[lbl, cv.CC_STAT_TOP]),
                int(stats[lbl, cv.CC_STAT_WIDTH]),
                int(stats[lbl, cv.CC_STAT_HEIGHT]),
            )

        def _find_band_labels(cx, y_start, y_end, exclude_lbl=0):
            xa, xb = max(0, cx - max_search_x), min(w, cx + max_search_x + 1)
            ya, yb = max(0, min(y_start, y_end)), min(h, max(y_start, y_end) + 1)
            if xb <= xa or yb <= ya:
                return []
            patch = labels[ya:yb, xa:xb]
            found = [int(l) for l in np.unique(patch) if l > 0 and l != exclude_lbl]
            # Sort by horizontal distance of pocket center to cx
            found.sort(key=lambda l: abs((stats[l, cv.CC_STAT_LEFT] + stats[l, cv.CC_STAT_WIDTH] * 0.5) - cx))
            return found

        lbl = int(labels[center_y, center_x])

        # Case A: User clicked directly on the black staff line bisecting an on-line half/whole note
        if lbl <= 0:
            if force_single_pocket:
                return ("none", None, None, None)
            top_lbls = _find_band_labels(center_x, center_y - max_search_y, center_y - 1)
            bot_lbls = _find_band_labels(center_x, center_y + 1, center_y + max_search_y)
            top_closed = [
                (l, _get_rect(l)) for l in top_lbls
                if not self._is_half_note_rect_open(stats[l, cv.CC_STAT_WIDTH], stats[l, cv.CC_STAT_HEIGHT], note_height, note_type)
                and stats[l, cv.CC_STAT_WIDTH] >= 2 and stats[l, cv.CC_STAT_HEIGHT] >= 1
            ]
            bot_closed = [
                (l, _get_rect(l)) for l in bot_lbls
                if not self._is_half_note_rect_open(stats[l, cv.CC_STAT_WIDTH], stats[l, cv.CC_STAT_HEIGHT], note_height, note_type)
                and stats[l, cv.CC_STAT_WIDTH] >= 2 and stats[l, cv.CC_STAT_HEIGHT] >= 1
            ]
            for tl, tr in top_closed:
                for bl, br in bot_closed:
                    if tl == bl:
                        continue
                    combined = self._combine_half_note_pockets(page_index, tr, br, note_height, note_type)
                    if combined is not None:
                        return ("ok", combined[0], True, combined[1])

            # Check if one side is a small closed pocket while the opposite side leaked open
            top_has_open = any(self._is_half_note_rect_open(stats[l, cv.CC_STAT_WIDTH], stats[l, cv.CC_STAT_HEIGHT], note_height, note_type) for l in top_lbls)
            bot_has_open = any(self._is_half_note_rect_open(stats[l, cv.CC_STAT_WIDTH], stats[l, cv.CC_STAT_HEIGHT], note_height, note_type) for l in bot_lbls)
            if (top_closed and not bot_closed and bot_has_open and top_closed[0][1][3] < note_height * 0.65) or (
                bot_closed and not top_closed and top_has_open and bot_closed[0][1][3] < note_height * 0.65
            ):
                return ("open", None, None, None)
            return ("none", None, None, None)

        # Case B: User clicked inside a white region
        r1 = _get_rect(lbl)
        x, y, width, height = r1
        if self._is_half_note_rect_open(width, height, note_height, note_type):
            return ("open", None, None, None)
        if width < 2 or height < 1:
            return ("none", None, None, None)

        # Check if there is a partner pocket above or below across a thin staff line (2-pocket on-line note)
        if not force_single_pocket:
            cx_mid = min(w - 1, max(0, x + width // 2))
            partner_lbls = (
                _find_band_labels(cx_mid, y - max_search_y, y - 1, exclude_lbl=lbl)
                + _find_band_labels(cx_mid, y + height, y + height + max_search_y - 1, exclude_lbl=lbl)
            )
            for p_lbl in partner_lbls:
                pr = _get_rect(p_lbl)
                if not self._is_half_note_rect_open(pr[2], pr[3], note_height, note_type) and pr[2] >= 2 and pr[3] >= 1:
                    combined = self._combine_half_note_pockets(page_index, r1, pr, note_height, note_type)
                    if combined is not None:
                        return ("ok", combined[0], True, combined[1])

        # Single pocket (on-space half/whole note)
        if height < 2:
            return ("none", None, None, None)
        vertical_adjustment = 2
        horizontal_adjustment = 7 if note_type == "whole" else 2
        box = (
            max(0, x - horizontal_adjustment),
            max(0, y - vertical_adjustment),
            min(self.image_widths[page_index] - 1, x + width + horizontal_adjustment),
            min(self.image_heights[page_index] - 1, y + height + vertical_adjustment),
        )
        return ("ok", box, False, None)

    def preview_half_note_at_click(self, page_index, center_x, center_y, note_type, force_single_pocket=False):
        """
        Check the white interior under (center_x, center_y) for a half/whole note
        (automatically detecting 1-pocket on-space or 2-pocket on-line notes, or
        forcing 1 pocket when force_single_pocket=True).
        Returns ("ok", (x0, y0, x1, y1)), ("open", None), or ("none", None).
        """
        status, box, _is_on_line, _mid_y = self._detect_half_note_at_click(
            page_index, center_x, center_y, note_type, force_single_pocket=force_single_pocket
        )
        return (status, box)


    def extend_half_note_single_click(self, page_index, center_x, center_y, type, force_single_pocket=False):
        status, box, is_on_line, mid_y = self._detect_half_note_at_click(
            page_index, center_x, center_y, type, force_single_pocket=force_single_pocket
        )
        if status == "open":
            print(f"{type} note is open at ({center_x}, {center_y})")
            return "open"
        if status == "ok" and box is not None:
            x0, y0, x1, y1 = box
            note = Note([x0, y0], [x1, y1], note_type=type, is_on_line=is_on_line, auto_extended=True)
            if is_on_line and mid_y is not None:
                note.center[1] = mid_y
            print(note, "on_line", note.is_on_line)
            self.append_features(page_index, "note", [note])
            return "ok"
        print("couldnt autosnap half note at", center_x, center_y)
        return "none"


    def remove_overlapping_notes(self, page_index, topleft, bottomright):
        notes = self.notes[page_index]
        if not self.is_list_iterable(notes):
            return
        x1, y1 = topleft[0], topleft[1]
        x2, y2 = bottomright[0], bottomright[1]
        removed_ids = getattr(_BATCH_TLS, "removed_note_ids", None)
        if removed_ids is not None:
            for n in notes:
                if not n.auto_extended and id(n) not in removed_ids:
                    if not (x2 <= n.topleft[0] or n.bottomright[0] <= x1 or y2 <= n.topleft[1] or n.bottomright[1] <= y1):
                        removed_ids.add(id(n))
            return
        self.notes[page_index] = [
            n for n in notes
            if n.auto_extended or (x2 <= n.topleft[0] or n.bottomright[0] <= x1 or y2 <= n.topleft[1] or n.bottomright[1] <= y1)
        ]

    def _add_extended_quarter_note(self, page_index, note):
        pending = getattr(_BATCH_TLS, "pending_notes", None)
        if pending is not None:
            pending.append(note)
        else:
            self.append_features(page_index, "note", [note])

    def extend_quarter_note_single(self, note, x, y, width, height):
        note.topleft[0] = x - 1
        note.topleft[1] = y - 1
        note.bottomright[0] = x + width + 1
        note.bottomright[1] = y + height + 1

        note.reset_center()
        note.auto_extended = True

    def extend_quarter_note_multiple(self, page_index, x, y, width, height, note_height, note_count):
        spacing = height / note_count
        for i in range(note_count):
            top = y + round(i * spacing)
            bottom = y + round((i + 1) * spacing)
            note = Note([x, top], [x + width, bottom], note_type="quarter", auto_extended=True)
            self._add_extended_quarter_note(page_index, note)

    def using_rect_dimensions_get_combination_note_type(self, page_index, rect, note_height, note_width):
        if note_height <= 0:
            return
        x, y, width, height = rect
        height_ratio = round(height / note_height)
        if .5 < height_ratio < 1.5:
            note = Note([x, y], [x + width, y + height], note_type="quarter", auto_extended=True)
            self.extend_quarter_note_single(note, x, y, width, height)
            self._add_extended_quarter_note(page_index, note)
        elif 1.5 <= height_ratio < 5.5:
            self.extend_quarter_note_multiple(page_index, x, y, width, height, note_height, height_ratio)
    '''
    Using flood fill on center of note, if rect dimensions make match an expected note's dimensions, then extend.
    Also senses clusters of notes like pb, bp and 2,3,4,5, notes vertically aligned
    '''
    def auto_extend_quarter_note(self, page_index, note, img, mask, note_height, note_width, debugging):
        #TODO no mutliple extending, just draw black line on image
        #recursively expand inside note border. Then reduce
        if note_width <= 0 or note_height <= 0:
            return

        start_point = (note.center[0], note.center[1])
        # Flood fill starting from the start_point
        # The function will replace the connected white region with a new value (e.g., 127)
        #print("image",img[start_point[1]][start_point[0]])
        h_img, w_img = img.shape[:2]
        if 0 <= start_point[1] < h_img and 0 <= start_point[0] < w_img and img[start_point[1]][start_point[0]] == 255:
            _, _, _, rect = cv.floodFill(img, mask, start_point, 255)
            if rect == (0, 0, 0, 0):
                pass
            else:
                #print(rect)
                x, y, width, height = rect
                #note = Note([x, y], [x + width, y + height], False, auto_extended=True)
                #self.notes[page_index].append(note)
                #return
                if .7 < width / note_width < 1.3:
                    self.remove_overlapping_notes(page_index, [x, y], [x + width, y + height])
                    self.using_rect_dimensions_get_combination_note_type(page_index, rect, note_height, note_width)

                elif .7 < width / note_width / 2 < 1.3:# and .7 < height > note_height  * 2:
                    #TODO we are editing the notes list while iterating through it. need to same img. try making blank line thicker
                    #Reseting the mask to 0
                    #todo reset mask to 0 only in portion using rect dimensions
                    mask_copy = mask[y:y+height+1, x:x+width+1].copy()
                    np.set_printoptions(threshold=np.inf)
                    #print(mask_copy)
                    mask[y:y+height, x:x+width] = np.zeros((height, width), np.uint8)
                    #Making a border on the center line
                    mid_x = x + int(width / 2)
                    y_end = min(h_img, y + height)
                    if 0 <= mid_x < w_img:
                        for y_traverse in range(max(0, y), y_end, 1):
                            img[y_traverse][mid_x] = 0
                    #removing small groups of pixels in case splitting not exactly in the center
                    horizontalStructure = cv.getStructuringElement(cv.MORPH_RECT, (max(1, round(width / 4)), 1))
                    sub_image = img[y:y+height, x:x+width]
                    if sub_image.size > 0:
                        sub_image = cv.erode(sub_image, horizontalStructure)
                        sub_image = cv.dilate(sub_image, horizontalStructure)
                        img[y:y+height, x:x+width] = sub_image
                    if debugging:
                        debug_dir = getattr(self, "dirname", "") or "."
                        cv.imwrite(os.path.join(debug_dir, "avertremoved.jpg"), img)
                    #traversing left side vertically
                    left_x = x + int(width / 4)
                    if 0 <= left_x < w_img and 0 <= left_x - x < mask_copy.shape[1]:
                        for y_traverse in range(max(0, y), y_end, 1):
                            if y_traverse - y >= mask_copy.shape[0]:
                                break
                            start_point = (left_x, y_traverse)
                            #print("y_start", y, "yend", y + height, "traverse", y_traverse, "reset mask val", mask[start_point[1]][start_point[0]], "old mask val", mask_copy[start_point[1] - y][start_point[0] - x])
                            if img[start_point[1]][start_point[0]] == 255 and mask_copy[start_point[1] - y][start_point[0] - x] == 1:
                                _, _, _, rect2 = cv.floodFill(img, mask, start_point, 255)
                                #self.barlines[page_index].append(Feature(start_point, [start_point[0] + 2, start_point[1] + 2], type="barline"))
                                #self.images[page_index][start_point[1]][start_point[0]] = (255, 0, 0)
                                if rect2 == (0, 0, 0, 0):
                                    pass
                                else:
                                    x2, y2, width2, height2 = rect2
                                    #self.treble_clefs[page_index].append(Feature([x,y], [x + width, y + height], "treble_clef"))
                                    self.remove_overlapping_notes(page_index, [x2, y2], [x2 + width2, y2 + height2])
                                    self.using_rect_dimensions_get_combination_note_type(page_index, rect2, note_height, note_width)
                                    #break

                    right_x = x + int(width * 3 / 4)
                    if 0 <= right_x < w_img and 0 <= right_x - x < mask_copy.shape[1]:
                        for y_traverse in range(max(0, y), y_end, 1):
                            if y_traverse - y >= mask_copy.shape[0]:
                                break
                            start_point = (right_x, y_traverse)
                            #print("y_start", y, "yend", y + height, "traverse", y_traverse, "reset mask val", mask[start_point[1]][start_point[0]], "old mask val", mask_copy[start_point[1] - y][start_point[0] - x])
                            if img[start_point[1]][start_point[0]] == 255 and mask_copy[start_point[1] - y][start_point[0] - x] == 1:
                                _, _, _, rect2 = cv.floodFill(img, mask, start_point, 255)
                                #self.barlines[page_index].append(Feature(start_point, [start_point[0] + 2, start_point[1] + 2], type="barline"))
                                #self.images[page_index][start_point[1]][start_point[0]] = (255, 0, 0)
                                if rect2 == (0, 0, 0, 0):
                                    pass
                                else:
                                    x2, y2, width2, height2 = rect2
                                    #self.bass_clefs[page_index].append(Feature([x, y], [x + width, y + height], "bass_clef"))
                                    self.remove_overlapping_notes(page_index, [x2, y2], [x2 + width2, y2 + height2])
                                    self.using_rect_dimensions_get_combination_note_type(page_index, rect2, note_height, note_width)
                                    #break
                else:
                    pass
                    #note = Note([x, y], [x + width, y + height], False, auto_extended=True)
                    #self.notes[page_index].append(note)
        else:
            #print("center not black")
            return "remove"
            #TODO remove note


            #print("center note black")

    def _get_cached_intersection_components(self, page_index, erode_strength):
        """
        Return cached (intersection, labels, stats, note_height, est_note_width)
        for fast O(1) hover preview, smart single-click, and Shift+drag note detection.
        """
        self._ensure_caches()
        cc_key = (page_index, "intersection_cc", round(float(erode_strength), 4))
        cached = self._morph_cache.get(cc_key)
        if cached is not None:
            return cached
        intersection = self._compute_morph_image(page_index, "intersection", erode_strength)
        note_height = max(4, int(self.get_note_height(page_index)))
        _, labels, stats, _ = cv.connectedComponentsWithStats(intersection, connectivity=8)
        est_w = max(4, int(self.estimate_note_width(page_index, intersection, note_height, labels=labels, stats=stats)))
        result = (intersection, labels, stats, note_height, est_w)
        self._cache_put(self._morph_cache, cc_key, result, max_entries=6)
        return result

    def _split_vertical_note_rect(self, x, y, width, height, note_height, img_w, img_h):
        """Split a 1-note-wide blob into 1..5 vertically stacked quarter-note boxes."""
        boxes = []
        if note_height <= 0 or width < 2 or height < 2:
            return boxes
        height_ratio = round(height / note_height)
        if height_ratio <= 1:
            boxes.append((
                max(0, x - 1),
                max(0, y - 1),
                min(img_w - 1, x + width + 1),
                min(img_h - 1, y + height + 1),
            ))
        elif 2 <= height_ratio <= 5:
            spacing = height / height_ratio
            for i in range(height_ratio):
                y0 = max(0, int(round(y + i * spacing)))
                y1 = min(img_h - 1, int(round(y + (i + 1) * spacing)))
                if y1 > y0:
                    boxes.append((max(0, x), y0, min(img_w - 1, x + width), y1))
        return boxes

    def _split_quarter_note_blob(self, intersection, bx, by, bw, bh, note_height, note_width):
        """
        Pure, side-effect-free splitter for a connected component in intersection:
        - Single notehead -> 1 box
        - Vertically stacked chord (2..5 notes) -> N stacked boxes
        - Horizontally touching 2-column cluster (e.g. Pb / bP seconds) -> splits
          along midline and emits boxes for left and right sub-blobs.
        """
        img_h, img_w = intersection.shape[:2]
        if bw < 3 or bh < 3 or bw > note_width * 3.5 or bh > note_height * 6.0:
            return []

        # Case 1: Single-column blob (isolated note, small cue note, or vertical stack)
        if bw <= note_width * 1.35:
            return self._split_vertical_note_rect(bx, by, bw, bh, note_height, img_w, img_h)

        # Case 2: Two-column touching cluster (e.g. second-interval Pb / bP chord)
        if bw <= note_width * 2.65:
            sub = intersection[by:by + bh, bx:bx + bw].copy()
            mid_x = bw // 2
            sub[:, max(0, mid_x - 1):min(bw, mid_x + 1)] = 0
            h_k = max(1, round(bw / 4))
            h_struct = cv.getStructuringElement(cv.MORPH_RECT, (h_k, 1))
            sub = cv.dilate(cv.erode(sub, h_struct), h_struct)

            num_sub, _, sub_stats, _ = cv.connectedComponentsWithStats(sub, connectivity=8)
            boxes = []
            for s_idx in range(1, num_sub):
                sx = int(sub_stats[s_idx, cv.CC_STAT_LEFT])
                sy = int(sub_stats[s_idx, cv.CC_STAT_TOP])
                sw = int(sub_stats[s_idx, cv.CC_STAT_WIDTH])
                sh = int(sub_stats[s_idx, cv.CC_STAT_HEIGHT])
                if sw < max(3, int(note_width * 0.4)) or sh < max(3, int(note_height * 0.4)):
                    continue
                boxes.extend(self._split_vertical_note_rect(bx + sx, by + sy, sw, sh, note_height, img_w, img_h))
            if boxes:
                return boxes

        # Fallback: treat as single blob if it's reasonably note-sized
        if bw <= note_width * 2.0 and bh <= note_height * 2.0:
            return [(
                max(0, bx - 1),
                max(0, by - 1),
                min(img_w - 1, bx + bw + 1),
                min(img_h - 1, by + bh + 1),
            )]
        return []

    def _box_overlaps_existing_note(self, page_index, x0, y0, x1, y1, threshold=0.45):
        """Return True if (x0,y0,x1,y1) substantially overlaps an existing note on page_index."""
        notes = self.notes[page_index]
        if not self.is_list_iterable(notes):
            return False
        area = max(1, (x1 - x0) * (y1 - y0))
        for n in notes:
            ix0 = max(x0, n.topleft[0])
            iy0 = max(y0, n.topleft[1])
            ix1 = min(x1, n.bottomright[0])
            iy1 = min(y1, n.bottomright[1])
            if ix1 > ix0 and iy1 > iy0:
                inter = (ix1 - ix0) * (iy1 - iy0)
                n_area = max(1, (n.bottomright[0] - n.topleft[0]) * (n.bottomright[1] - n.topleft[1]))
                if inter / min(area, n_area) >= threshold:
                    return True
        return False

    def preview_quarter_notes_at_click(self, page_index, x, y, erode_strength, note_width_ratio=None):
        """
        Return the list of (x0, y0, x1, y1) quarter-note bounding boxes that a
        smart single-click at (x, y) would add (1 box for an isolated note,
        multiple boxes for a touching chord cluster). Fast & side-effect-free.
        """
        if not (0 <= page_index < self.num_pages) or self.bw_images[page_index] is None:
            return []
        intersection, labels, stats, note_height, est_w = self._get_cached_intersection_components(
            page_index, erode_strength
        )
        h_img, w_img = labels.shape[:2]
        if not (0 <= y < h_img and 0 <= x < w_img):
            return []

        lbl = int(labels[y, x])
        if lbl <= 0:
            # Small 2px forgiveness radius around cursor
            for r in (1, 2):
                y0, y1 = max(0, y - r), min(h_img, y + r + 1)
                x0, x1 = max(0, x - r), min(w_img, x + r + 1)
                patch = labels[y0:y1, x0:x1]
                nz = patch[patch > 0]
                if nz.size > 0:
                    lbl = int(nz[0])
                    break
        if lbl <= 0:
            return []

        note_width = (
            max(4, int(round(note_height * note_width_ratio / 100.0)))
            if note_width_ratio is not None
            else est_w
        )
        bx = int(stats[lbl, cv.CC_STAT_LEFT])
        by = int(stats[lbl, cv.CC_STAT_TOP])
        bw = int(stats[lbl, cv.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv.CC_STAT_HEIGHT])
        return self._split_quarter_note_blob(intersection, bx, by, bw, bh, note_height, note_width)

    def add_quarter_notes_smart_click(self, page_index, x, y, erode_strength, note_width_ratio=None):
        """
        Smart single-click quarter-note insertion: automatically adds 1 note for
        an isolated notehead or splits and adds all notes in a touching cluster.
        Returns the list of newly appended Note objects.
        """
        boxes = self.preview_quarter_notes_at_click(
            page_index, x, y, erode_strength, note_width_ratio=note_width_ratio
        )
        new_notes = []
        for x0, y0, x1, y1 in boxes:
            if not self._box_overlaps_existing_note(page_index, x0, y0, x1, y1):
                new_notes.append(Note([x0, y0], [x1, y1], note_type="quarter", auto_extended=True))
        if new_notes:
            self.append_features(page_index, "note", new_notes)
        return new_notes

    def add_quarter_note_raw_flood_fill(self, page_index, x, y, erode_strength):
        """
        Shift+click quarter-note insertion: flood-fills the connected component at
        (x, y) in the cached intersection image without checking dimensions or
        splitting into clusters. Returns a 1-element list [note] or [].
        """
        if not (0 <= page_index < self.num_pages) or self.bw_images[page_index] is None:
            return []
        _intersection, labels, stats, _nh, _est_w = self._get_cached_intersection_components(
            page_index, erode_strength
        )
        h_img, w_img = labels.shape[:2]
        if not (0 <= y < h_img and 0 <= x < w_img):
            return []
        lbl = int(labels[y, x])
        if lbl <= 0:
            for r in (1, 2):
                y0, y1 = max(0, y - r), min(h_img, y + r + 1)
                x0, x1 = max(0, x - r), min(w_img, x + r + 1)
                patch = labels[y0:y1, x0:x1]
                nz = patch[patch > 0]
                if nz.size > 0:
                    lbl = int(nz[0])
                    break
        if lbl <= 0:
            return []
        bx = int(stats[lbl, cv.CC_STAT_LEFT])
        by = int(stats[lbl, cv.CC_STAT_TOP])
        bw = int(stats[lbl, cv.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv.CC_STAT_HEIGHT])
        topleft = [max(0, bx - 1), max(0, by - 1)]
        bottomright = [min(w_img - 1, bx + bw + 1), min(h_img - 1, by + bh + 1)]
        note = Note(topleft, bottomright, note_type="quarter", auto_extended=True)
        self.append_features(page_index, "note", [note])
        return [note]

    def estimate_note_width(self, page_index, intersection_image, note_height, labels=None, stats=None):
        """
        Automatically estimate the pixel width of a single quarter notehead on
        page_index by taking the median width of isolated single-height connected
        components in intersection_image at the page's quarter-note centers.
        """
        notes = self.notes[page_index] or []
        h_img, w_img = intersection_image.shape[:2]
        if labels is None or stats is None:
            _, labels, stats, _ = cv.connectedComponentsWithStats(intersection_image, connectivity=8)

        widths = []
        seen_labels = set()
        for n in notes:
            if n.note_type != "quarter":
                continue
            cx, cy = n.center
            if not (0 <= cy < h_img and 0 <= cx < w_img):
                continue
            lbl = int(labels[cy, cx])
            if lbl <= 0 or lbl in seen_labels:
                continue
            seen_labels.add(lbl)
            w = int(stats[lbl, cv.CC_STAT_WIDTH])
            h = int(stats[lbl, cv.CC_STAT_HEIGHT])
            if 0.55 * note_height <= h <= 1.45 * note_height and 0.6 * note_height <= w <= 2.3 * note_height:
                widths.append(w)

        if len(widths) >= 3:
            return int(round(float(np.median(widths))))
        q_widths = [
            n.get_width() for n in notes
            if n.note_type == "quarter" and 0.6 * note_height <= n.get_width() <= 2.3 * note_height
        ]
        if q_widths:
            return int(round(float(np.median(q_widths))))
        return int(round(note_height * 1.15))

    def _auto_extend_notes_with_width(self, page_index, note_height, note_width, debugging, erode_strength, note=None, intersection_image=None, only_half_whole=False):
        page_notes = self.notes[page_index] if self.is_list_iterable(self.notes[page_index]) else []
        needs_half_bw = (
            (note is not None and note.note_type != "quarter")
            or (note is None and any(not n.is_auto_extended() and n.note_type != "quarter" for n in page_notes))
        )
        bw = cv.bitwise_not(self.bw_images[page_index]) if (needs_half_bw or debugging) else None

        if intersection_image is None:
            intersection_image = self.get_intersection_image(page_index, erode_strength, draw_notes=False)
        else:
            intersection_image = intersection_image.copy()

        h, w = intersection_image.shape[:2]
        mask = np.zeros((h + 2, w + 2), np.uint8)
        half_note_mask = np.zeros((h + 2, w + 2), np.uint8) if needs_half_bw else None

        before_extended = sum(1 for n in page_notes if n.is_auto_extended())
        if note is not None:
            if note.note_type == "quarter":
                if not only_half_whole:
                    self.auto_extend_quarter_note(page_index, note, intersection_image, mask, note_height, note_width, debugging)
            else:
                self.auto_extend_half_note(page_index, note, bw, half_note_mask, note_height, note_width)
        elif page_notes:
            # Batch removals and newly created notes to avoid O(N^2) list pops and per-note re-sorting
            _BATCH_TLS.removed_note_ids = set()
            _BATCH_TLS.pending_notes = []
            try:
                for i in range(len(page_notes) - 1, -1, -1):
                    current_note = page_notes[i]
                    if current_note.is_auto_extended() or id(current_note) in _BATCH_TLS.removed_note_ids:
                        continue
                    if current_note.note_type == "quarter":
                        if only_half_whole:
                            continue
                        remove = self.auto_extend_quarter_note(page_index, current_note, intersection_image, mask, note_height, note_width, debugging)
                        if remove == "remove":
                            _BATCH_TLS.removed_note_ids.add(id(current_note))
                    else:
                        self.auto_extend_half_note(page_index, current_note, bw, half_note_mask, note_height, note_width)
                if _BATCH_TLS.removed_note_ids or _BATCH_TLS.pending_notes:
                    kept = [n for n in self.notes[page_index] if id(n) not in _BATCH_TLS.removed_note_ids]
                    kept.extend(_BATCH_TLS.pending_notes)
                    self.sort_features(kept)
                    self.notes[page_index] = kept
            finally:
                _BATCH_TLS.removed_note_ids = None
                _BATCH_TLS.pending_notes = None

        if debugging:
            debug_dir = getattr(self, "dirname", "") or "."
            cv.imwrite(os.path.join(debug_dir, "agray.jpg"), self.gray_images[page_index])
            cv.imwrite(os.path.join(debug_dir, "abw.jpg"), bw)
            cv.imwrite(os.path.join(debug_dir, "aintersection.jpg"), intersection_image)
        after_extended = sum(1 for n in (self.notes[page_index] or []) if n.is_auto_extended())
        return max(0, after_extended - before_extended)

    '''
    using an image that removes staff lines, extends notes
    '''
    def auto_extend_notes(self, page_index, note_height_width_ratio, debugging, erode_strength, note=None, lower_width_ratio=None):
        note_height = self.get_note_height(page_index)
        upper = int(round(note_height_width_ratio))
        if lower_width_ratio is None:
            lower = upper
        else:
            lower = min(upper, int(round(lower_width_ratio)))

        if lower == upper:
            note_width = int(note_height * upper / 100)
            return self._auto_extend_notes_with_width(page_index, note_height, note_width, debugging, erode_strength, note=note)

        # Sweep from upper bound down to lower bound in 5% decrements, reusing intersection_image
        intersection_image = self.get_intersection_image(page_index, erode_strength, draw_notes=False)
        steps = list(range(upper, lower - 1, -5))
        if steps[-1] != lower:
            steps.append(lower)

        total_extended = 0
        last_note_width = None
        for pct in steps:
            if note is not None:
                if note.is_auto_extended():
                    break
            else:
                page_notes = self.notes[page_index]
                if not self.is_list_iterable(page_notes) or not any(not n.is_auto_extended() for n in page_notes):
                    break
            note_width = int(note_height * pct / 100)
            if note_width <= 0 or note_width == last_note_width:
                continue
            last_note_width = note_width
            total_extended += self._auto_extend_notes_with_width(
                page_index,
                note_height,
                note_width,
                debugging,
                erode_strength,
                note=note,
                intersection_image=intersection_image,
            )
        return total_extended

    def auto_extend_notes_auto(self, page_index, debugging, erode_strength, only_half_whole=False):
        """Auto-extend template-matched notes on page_index by estimating note_width automatically."""
        intersection_image, labels, stats, note_height, _est_w = self._get_cached_intersection_components(
            page_index, erode_strength
        )
        note_width = self.estimate_note_width(page_index, intersection_image, note_height, labels=labels, stats=stats)
        return self._auto_extend_notes_with_width(
            page_index,
            note_height,
            note_width,
            debugging,
            erode_strength,
            note=None,
            intersection_image=intersection_image,
            only_half_whole=only_half_whole,
        )

    def _compute_morph_image(self, page_index, kind, erode_strength):
        """Return a fresh copy of the requested morphological view, using cached intermediates."""
        self._ensure_caches()
        cache_key = (page_index, kind, erode_strength)
        cached = self._morph_cache.get(cache_key)
        if cached is not None:
            return cached.copy()

        bw = cv.bitwise_not(self.bw_images[page_index])
        note_height = self.get_note_height(page_index)

        if kind == "keep_only_vertical":
            vertical_size = max(1, int(erode_strength))
            vertical_structure = cv.getStructuringElement(cv.MORPH_RECT, (1, vertical_size))
            vertical = cv.erode(bw, vertical_structure)
            vertical = cv.dilate(vertical, vertical_structure)
            result = cv.bitwise_and(bw, cv.bitwise_not(vertical))
            self._cache_put(self._morph_cache, cache_key, result, max_entries=6)
            return result.copy()

        if kind in ("horizontal", "intersection"):
            h_key = (page_index, "horizontal", erode_strength)
            horizontal = self._morph_cache.get(h_key)
            if horizontal is None:
                horizontal_size = max(1, round(note_height / 2 * erode_strength))
                h_struct = cv.getStructuringElement(cv.MORPH_RECT, (horizontal_size, 1))
                horizontal = cv.dilate(cv.erode(bw, h_struct), h_struct)
                self._cache_put(self._morph_cache, h_key, horizontal, max_entries=6)
            if kind == "horizontal":
                return horizontal.copy()

        if kind in ("vertical", "intersection"):
            v_key = (page_index, "vertical", erode_strength)
            vertical = self._morph_cache.get(v_key)
            if vertical is None:
                vertical_size = max(1, round(note_height / 2 * erode_strength))
                v_struct = cv.getStructuringElement(cv.MORPH_RECT, (1, vertical_size))
                vertical = cv.dilate(cv.erode(bw, v_struct), v_struct)
                self._cache_put(self._morph_cache, v_key, vertical, max_entries=6)
            if kind == "vertical":
                return vertical.copy()

        intersection = cv.bitwise_and(horizontal, vertical)
        self._cache_put(self._morph_cache, cache_key, intersection, max_entries=6)
        return intersection.copy()

    def _draw_notes_overlay(self, img, page_index):
        if self.is_list_iterable(self.notes[page_index]):
            for note in self.notes[page_index]:
                cv.rectangle(img, note.topleft, note.bottomright, 125, 1)

    def get_intersection_image(self, page_index, erode_strength, draw_notes=False):
        intersection = self._compute_morph_image(page_index, "intersection", erode_strength)
        if draw_notes:
            self._draw_notes_overlay(intersection, page_index)
        return intersection

    def get_horizontal_image(self, page_index, erode_strength, draw_notes=False):
        horizontal = self._compute_morph_image(page_index, "horizontal", erode_strength)
        if draw_notes:
            self._draw_notes_overlay(horizontal, page_index)
        return horizontal

    def get_vertical_image(self, page_index, erode_strength, draw_notes=False):
        vertical = self._compute_morph_image(page_index, "vertical", erode_strength)
        if draw_notes:
            self._draw_notes_overlay(vertical, page_index)
        return vertical

    def get_keep_only_vertical_erode_image(self, page_index, erode_strength):
        return self._compute_morph_image(page_index, "keep_only_vertical", erode_strength)


    def _estimate_note_height_from_bw(self, bw_img):
        """Fallback note height estimate via horizontal projection autocorrelation when staff lines aren't present."""
        inv = (bw_img == 0).astype(np.float32)
        row_sum = inv.mean(axis=1)
        row_sum -= row_sum.mean()
        corr = np.correlate(row_sum, row_sum, mode='full')[len(row_sum) - 1:]
        if len(corr) > 30:
            best_lag = int(np.argmax(corr[7:29])) + 7
            return best_lag + 2
        return 14

    def fill_in_white_spots_for_quarter_notes(self, page_index, blackness=None):
        """
        Image-processing-only white-spot filler targeting solid quarter noteheads
        (runs before quarter notes are detected).

        Finds tiny 4-connected white pinholes, tentatively fills them, isolates
        solid notehead-shaped blobs via elliptical morphological opening, verifies
        compact notehead/chord dimensions and high original black-ink density
        (>= 76% inside a notehead-sized ellipse) so hollow half/whole notes,
        accidentals, clefs, and thin strokes are left untouched.

        Returns the number of white spots filled on page_index.
        """
        bw_img = self.bw_images[page_index]
        img = self.images[page_index]
        if bw_img is None or img is None:
            return 0

        h_img, w_img = bw_img.shape[:2]
        has_staff = self.is_list_iterable(self.staff_lines[page_index]) and len(self.staff_lines[page_index]) >= 5
        nh = int(self.get_note_height(page_index)) if has_staff else self._estimate_note_height_from_bw(bw_img)
        if nh < 6:
            nh = 14

        bw_inv = (bw_img == 0).astype(np.uint8)

        # 1. Find tiny 4-connected white holes that can appear inside solid quarter noteheads
        nl, labels, stats, centroids = cv.connectedComponentsWithStats(bw_img, connectivity=4)
        max_area = max(8, min(14, int(round(0.07 * nh * nh))))
        max_w = max(4, int(round(0.35 * nh)))
        max_h = max(4, int(round(0.32 * nh)))

        staff_band = None
        if has_staff:
            staff_band = np.zeros(h_img, dtype=bool)
            margin = int(round(nh * 3.0))
            mid_x = w_img / 2.0
            for sl in self.staff_lines[page_index]:
                yc = int(round(sl.calculate_y(mid_x)))
                staff_band[max(0, yc - margin):min(h_img, yc + margin + 1)] = True

        cand_ids = []
        for lbl in range(1, nl):
            area = int(stats[lbl, cv.CC_STAT_AREA])
            if area > max_area:
                continue
            x = int(stats[lbl, cv.CC_STAT_LEFT])
            y = int(stats[lbl, cv.CC_STAT_TOP])
            w = int(stats[lbl, cv.CC_STAT_WIDTH])
            h = int(stats[lbl, cv.CC_STAT_HEIGHT])
            if w > max_w or h > max_h:
                continue
            if x == 0 or y == 0 or x + w >= w_img or y + h >= h_img:
                continue
            cy = int(round(centroids[lbl][1]))
            if staff_band is not None and not staff_band[cy]:
                continue
            cand_ids.append(lbl)

        if not cand_ids:
            return 0

        # 2. Tentatively fill ONLY candidate tiny holes
        cand_lut = np.zeros(nl, dtype=np.uint8)
        cand_lut[cand_ids] = 1
        filled = bw_inv | cand_lut[labels]

        # 3. Elliptical opening sized to a quarter notehead (wider than tall)
        kw = max(5, int(round(nh * 0.72)))
        kh = max(5, int(round(nh * 0.62)))
        if kw % 2 == 0:
            kw += 1
        if kh % 2 == 0:
            kh += 1
        ell_open = cv.getStructuringElement(cv.MORPH_ELLIPSE, (kw, kh))
        opened = cv.morphologyEx(filled, cv.MORPH_OPEN, ell_open)

        # 4. Keep only compact quarter-notehead (or stacked chord) blobs
        on, ol, ost, _ = cv.connectedComponentsWithStats(opened, connectivity=8)
        valid_blob = np.zeros(on, dtype=bool)
        min_bw = max(5, int(round(nh * 0.70)))
        max_bw = int(round(nh * 2.3))
        min_bh = max(5, int(round(nh * 0.55)))
        max_bh = int(round(nh * 3.5))
        for oid in range(1, on):
            ow = int(ost[oid, cv.CC_STAT_WIDTH])
            oh = int(ost[oid, cv.CC_STAT_HEIGHT])
            oa = int(ost[oid, cv.CC_STAT_AREA])
            if min_bw <= ow <= max_bw and min_bh <= oh <= max_bh:
                if oa / float(ow * oh) >= 0.58:
                    if oh > 1.4 * nh or (ow / float(oh) >= 0.88):
                        valid_blob[oid] = True

        # 5. Require high original (unfilled) ink density inside a notehead-sized ellipse
        ell_w = max(5, int(round(nh * 0.88)))
        ell_h = max(5, int(round(nh * 0.72)))
        if ell_w % 2 == 0:
            ell_w += 1
        if ell_h % 2 == 0:
            ell_h += 1
        ell_mask = cv.getStructuringElement(cv.MORPH_ELLIPSE, (ell_w, ell_h)).astype(bool)
        rh, rw = ell_h // 2, ell_w // 2

        fill_ids = []
        for lbl in cand_ids:
            cx = int(round(centroids[lbl][0]))
            cy = int(round(centroids[lbl][1]))
            oid = int(ol[cy, cx])
            if not valid_blob[oid]:
                continue
            if cy - rh < 0 or cy + rh + 1 > h_img or cx - rw < 0 or cx + rw + 1 > w_img:
                continue
            patch = bw_inv[cy - rh:cy + rh + 1, cx - rw:cx + rw + 1]
            if patch[ell_mask].mean() < 0.76:
                continue
            fill_ids.append(lbl)

        if not fill_ids:
            return 0

        fill_lut = np.zeros(nl, dtype=bool)
        fill_lut[fill_ids] = True
        fill_mask = fill_lut[labels]

        img[fill_mask] = [0, 0, 0]
        if self.gray_images[page_index] is not None:
            self.gray_images[page_index][fill_mask] = 0
        bw_img[fill_mask] = 0
        self.invalidate_page_cache(page_index)
        return len(fill_ids)

    def fill_holes_in_identified_quarter_notes(self, page_index, target_note=None):
        """
        Fill white holes/pinholes inside the bounds of already-identified quarter
        notes on page_index (or only `target_note` when provided).

        Uses two safe passes per quarter note:
        1. Topological interior holes: 4-connected white components inside a
           2px-padded crop that do not touch the crop border and fall within the
           note's bounds (capped at 60% of the note's bounding-box area).
        2. Inner-core cracks/pinholes: white pixels strictly inside the note's
           central 72% inscribed ellipse that close under a 3x3 morphological
           closing of the ink (catches 1px edge-cracked holes without ever
           modifying pixels outside the notehead).

        Returns (notes_fixed, pixels_filled).
        """
        if not (0 <= page_index < self.num_pages):
            return (0, 0)
        bw_img = self.bw_images[page_index]
        img = self.images[page_index]
        if bw_img is None or img is None:
            return (0, 0)

        if target_note is not None:
            if not isinstance(target_note, Note) or getattr(target_note, "note_type", "") != "quarter":
                return (0, 0)
            candidates = [target_note]
        else:
            page_notes = self.notes[page_index]
            if not self.is_list_iterable(page_notes):
                return (0, 0)
            candidates = [
                n for n in page_notes
                if isinstance(n, Note) and getattr(n, "note_type", "") == "quarter"
            ]

        if not candidates:
            return (0, 0)

        h_img, w_img = bw_img.shape[:2]
        gray_img = self.gray_images[page_index] if self.is_list_iterable(self.gray_images) and page_index < len(self.gray_images) else None
        close_kernel = np.ones((3, 3), dtype=np.uint8)
        notes_fixed = 0
        total_pixels = 0

        for note in candidates:
            x0 = max(0, min(w_img, int(note.topleft[0])))
            y0 = max(0, min(h_img, int(note.topleft[1])))
            x1 = max(0, min(w_img, int(note.bottomright[0]) + 1))
            y1 = max(0, min(h_img, int(note.bottomright[1]) + 1))
            nw = x1 - x0
            nh = y1 - y0
            if nw < 3 or nh < 3:
                continue

            # Padded crop so notehead rim is intact for border-touching check
            pad = 2
            cx0 = max(0, x0 - pad)
            cy0 = max(0, y0 - pad)
            cx1 = min(w_img, x1 + pad)
            cy1 = min(h_img, y1 + pad)
            crop = bw_img[cy0:cy1, cx0:cx1]
            ch, cw = crop.shape[:2]
            if ch == 0 or cw == 0:
                continue

            # Local coordinates of the note's own bounding box inside crop
            lx0, ly0 = x0 - cx0, y0 - cy0
            lx1, ly1 = x1 - cx0, y1 - cy0
            note_area = nw * nh

            fill_local = np.zeros((ch, cw), dtype=bool)

            # Pass 1: 4-connected enclosed white holes not touching the padded crop border
            white = (crop > 0).astype(np.uint8)
            nl, labels, stats, _ = cv.connectedComponentsWithStats(white, connectivity=4)
            if nl > 1:
                border_labels = set(np.unique(labels[0, :]).tolist())
                border_labels.update(np.unique(labels[ch - 1, :]).tolist())
                border_labels.update(np.unique(labels[:, 0]).tolist())
                border_labels.update(np.unique(labels[:, cw - 1]).tolist())
                for lbl in range(1, nl):
                    if lbl in border_labels:
                        continue
                    area = int(stats[lbl, cv.CC_STAT_AREA])
                    if area <= note_area * 0.60:
                        fill_local |= (labels == lbl)

            # Pass 2: Tiny 1px cracks/pinholes strictly inside the central 72% ellipse of the notehead
            ink = (crop == 0).astype(np.uint8)
            closed_ink = cv.morphologyEx(ink, cv.MORPH_CLOSE, close_kernel)
            cracked_holes = (closed_ink > 0) & (crop > 0)
            if np.any(cracked_holes):
                yy, xx = np.ogrid[:ch, :cw]
                ecx = lx0 + nw * 0.5
                ecy = ly0 + nh * 0.5
                rx = max(1.5, nw * 0.36)
                ry = max(1.5, nh * 0.36)
                core_ellipse = (((xx - ecx) / rx) ** 2 + ((yy - ecy) / ry) ** 2) <= 1.0
                fill_local |= (cracked_holes & core_ellipse)

            # Restrict strictly to the note's own bounds
            note_slice = fill_local[ly0:ly1, lx0:lx1]
            px_count = int(np.count_nonzero(note_slice))
            if px_count > 0:
                img[y0:y1, x0:x1][note_slice] = [0, 0, 0]
                if gray_img is not None:
                    gray_img[y0:y1, x0:x1][note_slice] = 0
                bw_img[y0:y1, x0:x1][note_slice] = 0
                notes_fixed += 1
                total_pixels += px_count

        if total_pixels > 0:
            self.invalidate_page_cache(page_index)
        return (notes_fixed, total_pixels)


    def find_note_perfectly_overlapping_below(self, page_index, note):
        #print(type(note), "in method below")
        for current_note in self.notes[page_index]:
            if current_note.topleft[0] == note.topleft[0] and current_note.bottomright[0] == note.bottomright[0] and note.bottomright[1] == current_note.topleft[1]:
                return current_note
        return None

    def find_note_perfectly_overlapping_above(self, page_index, note):
        #print(type(note), "in method aabove")
        for current_note in self.notes[page_index]:
            if current_note.topleft[0] == note.topleft[0] and current_note.bottomright[0] == note.bottomright[0] and note.topleft[1] == current_note.bottomright[1]:
                return current_note
        return None
    def _resolve_half_quarter_pair(self, page_index, note1, note2):
        """
        Check if note1 and note2 are a vertically overlapping quarter + half/whole
        pair and adjust the quarter note (and any perfectly stacked quarter notes)
        so they no longer overlap the half/whole note. Returns True if adjusted.
        """
        if note1 is note2:
            return False
        if note1.note_type == "quarter" and note2.note_type in ["half", "whole"]:
            quarter_note, half_or_whole_note = note1, note2
        elif note2.note_type == "quarter" and note1.note_type in ["half", "whole"]:
            quarter_note, half_or_whole_note = note2, note1
        else:
            return False

        is_quarter_above = None
        angle_margin = 45
        if self.does_horizontal_line_intersect_feature(half_or_whole_note.topleft, half_or_whole_note.get_topright(), quarter_note) == True:
            delta_y = quarter_note.center[1] - half_or_whole_note.center[1]
            delta_x = quarter_note.center[0] - half_or_whole_note.center[0]
            angle_deg = math.degrees(math.atan2(delta_y, delta_x))
            if angle_deg < 0:
                angle_deg += 360
            if 270 - angle_margin <= angle_deg < 270 + angle_margin:
                is_quarter_above = True
        elif self.does_horizontal_line_intersect_feature(half_or_whole_note.get_bottomleft(), half_or_whole_note.bottomright, quarter_note) == True:
            delta_y = quarter_note.center[1] - half_or_whole_note.center[1]
            delta_x = quarter_note.center[0] - half_or_whole_note.center[0]
            angle_deg = math.degrees(math.atan2(delta_y, delta_x))
            if angle_deg < 0:
                angle_deg += 360
            if 90 - angle_margin <= angle_deg < 90 + angle_margin:
                is_quarter_above = False

        if is_quarter_above is None:
            return False

        notes = [quarter_note]
        if is_quarter_above:
            while True:
                next_note = self.find_note_perfectly_overlapping_above(page_index, notes[-1])
                if next_note is None or next_note in notes:
                    break
                notes.append(next_note)
            topleft = notes[-1].topleft
            bottomright = [notes[0].bottomright[0], half_or_whole_note.topleft[1]]
        else:
            while True:
                next_note = self.find_note_perfectly_overlapping_below(page_index, notes[-1])
                if next_note is None or next_note in notes:
                    break
                notes.append(next_note)
            topleft = [notes[0].topleft[0], half_or_whole_note.bottomright[1]]
            bottomright = notes[-1].bottomright

        if bottomright[1] <= topleft[1] or bottomright[0] <= topleft[0]:
            return False

        num_notes = len(notes)
        spacing = abs(topleft[1] - bottomright[1]) / num_notes
        for note in notes:
            if note in self.notes[page_index]:
                self.notes[page_index].remove(note)
        for k in range(num_notes):
            tl = [topleft[0], topleft[1] + int(spacing * k)]
            br = [bottomright[0], topleft[1] + int(spacing * (k + 1))]
            n = Note(tl, br, "quarter", True)
            n.letter = notes[k].letter
            n.accidental = notes[k].accidental
            n.is_on_line = notes[k].is_on_line
            self.notes[page_index].append(n)
        return True

    def handle_half_and_quarter_note_overlap_for_notes(self, page_index, target_notes):
        """
        Resolve vertical half/whole vs. quarter note overlaps ONLY for pairs
        involving at least one note in `target_notes`, leaving all other notes
        on page_index untouched. Returns the number of overlaps resolved.
        """
        page_notes = self.notes[page_index]
        if not target_notes or not self.is_list_iterable(page_notes):
            return 0

        # Partition notes once by type so we only test quarter <-> half/whole pairs (O(Q*H) instead of O(N^3))
        half_whole_all = [n for n in page_notes if n.note_type in ("half", "whole")]
        if not half_whole_all:
            return 0
        quarter_all = [n for n in page_notes if n.note_type == "quarter"]
        if not quarter_all:
            return 0

        alive_ids = {id(n) for n in page_notes}
        target_ids = {id(n) for n in target_notes}
        target_quarters = [n for n in quarter_all if id(n) in target_ids]
        target_halves = [n for n in half_whole_all if id(n) in target_ids]

        resolved = 0
        # 1. Newly added quarter notes vs all half/whole notes on the page
        for q in target_quarters:
            if id(q) not in alive_ids:
                continue
            q_tl0, q_tl1 = q.topleft[0], q.topleft[1]
            q_br0, q_br1 = q.bottomright[0], q.bottomright[1]
            for hw in half_whole_all:
                if id(q) not in alive_ids:
                    break
                if id(hw) not in alive_ids:
                    continue
                if q_br0 < hw.topleft[0] or hw.bottomright[0] < q_tl0 or q_br1 < hw.topleft[1] or hw.bottomright[1] < q_tl1:
                    continue
                if self._resolve_half_quarter_pair(page_index, q, hw):
                    resolved += 1
                    alive_ids = {id(n) for n in self.notes[page_index]}

        # 2. Newly added half/whole notes vs existing quarter notes (skipping already-checked target quarters)
        for hw in target_halves:
            if id(hw) not in alive_ids:
                continue
            h_tl0, h_tl1 = hw.topleft[0], hw.topleft[1]
            h_br0, h_br1 = hw.bottomright[0], hw.bottomright[1]
            for q in quarter_all:
                if id(q) in target_ids or id(q) not in alive_ids:
                    continue
                if q.bottomright[0] < h_tl0 or h_br0 < q.topleft[0] or q.bottomright[1] < h_tl1 or h_br1 < q.topleft[1]:
                    continue
                if self._resolve_half_quarter_pair(page_index, hw, q):
                    resolved += 1
                    alive_ids = {id(n) for n in self.notes[page_index]}

        return resolved

    def handle_half_and_quarter_note_overlap(self, page_index):
        #TODO call after extend_half_note
        print("handle half and quarter note overlap on ", page_index)
        if self.is_list_iterable(self.notes[page_index]):
            snapshot = list(self.notes[page_index])
            for i in range(len(snapshot)):
                note1 = snapshot[i]
                if note1 not in self.notes[page_index]:
                    continue
                for j in range(i + 1, len(snapshot)):
                    note2 = snapshot[j]
                    if note1 not in self.notes[page_index]:
                        break
                    if note2 not in self.notes[page_index]:
                        continue
                    self._resolve_half_quarter_pair(page_index, note1, note2)

    def get_height_of_line(self, x, y, img):
        height, width = img.shape[:2]
        if not (0 <= y < height and 0 <= x < width):
            return 0
        y_start = y
        count = 0
        while y > 0 and img[y][x] == 255:
            y -= 1
            count += 1
        y = y_start
        while y < height and img[y][x] == 255:
            y += 1
            count += 1
        #print("line height", count)
        return count
    def get_width_of_line(self, x, y, img):
        height, width = img.shape[:2]
        if not (0 <= y < height and 0 <= x < width):
            return 0
        x_start = x
        count = 0
        while x > 0 and img[y][x] == 255:
            x -= 1
            count += 1
        x = x_start
        while x < width and img[y][x] == 255:
            x += 1
            count += 1
        # print("line height", count)
        return count

    def is_note_bp_or_pb(self, page_index, note):
        notes = self.notes[page_index]
        if self.is_list_iterable(notes):
            for n in notes:
                angle_margin = 45
                n_topleft = [n.topleft[0] - 1, n.topleft[1] - 1]
                n_bottomright = [n.bottomright[0] + 1, n.bottomright[1] + 1]
                n_topright = [n_bottomright[0], n_topleft[1]]
                n_bottomleft = [n_topleft[0], n_bottomright[1]]
                #if if n i to right of note
                if self.does_vertical_line_intersect_feature(n_topleft, n_bottomleft, note) == True:
                    delta_y = note.center[1] - n.center[1]
                    delta_x = note.center[0] - n.center[0]
                    angle = math.atan2(delta_y, delta_x)
                    angle_deg = math.degrees(angle)
                    if angle_deg < 0:
                        angle_deg += 360

                    #if note near 90 and 270
                    if abs(angle_deg - 90) < 20 or abs(angle_deg - 270) < 20:
                        pass
                    else:
                        return True
                # if n is to left of note
                elif self.does_vertical_line_intersect_feature(n_topright, n_bottomright, note) == True:
                    delta_y = note.center[1] - n.center[1]
                    delta_x = note.center[0] - n.center[0]
                    angle = math.atan2(delta_y, delta_x)
                    angle_deg = math.degrees(angle)
                    if angle_deg < 0:
                        angle_deg += 360
                    #print(angle_deg)

                    if abs(angle_deg - 90) < 20 or abs(angle_deg - 270) < 20:
                        pass
                    else:
                        return True
        return False
    def determine_if_notes_are_on_line(self, page_index, erode_strength):
        horizontal = self.get_horizontal_image(page_index, erode_strength)
        num_notes_on_line = 0
        num_notes_not_on_line = 0
        num_notes_skipped = 0
        if self.is_list_iterable(self.notes[page_index]):
            for note in self.notes[page_index]:
                if note.is_on_line == None:
                    if note.note_type == "quarter":
                        if self.is_note_bp_or_pb(page_index, note):
                            continue
                        spacing = 2#int(note.get_height() / 4)
                        white_pixel_found = False
                        h_img = self.image_heights[page_index]
                        w_img = self.image_widths[page_index]
                        if 0 <= note.center[0] < w_img:
                            for y in range(note.center[1] - spacing, note.center[1] + spacing, 1):
                                if 0 <= y < h_img:
                                    if horizontal[y][note.center[0]] == 255:
                                        line_height = self.get_height_of_line(note.center[0], y, horizontal)
                                        line_width = self.get_width_of_line(note.center[0], y, horizontal)
                                        if line_height > note.get_height() / 2 or line_width <= note.get_width():
                                            #print("note center is white, but line has height greater than the note height / 2:", line_height, "pxls")
                                            note.is_on_line = None
                                            num_notes_skipped += 1
                                        else:
                                            note.is_on_line = True
                                            num_notes_on_line += 1
                                        white_pixel_found = True
                        if white_pixel_found == False:
                            num_notes_not_on_line += 1
                            note.is_on_line = False

                    else:# half or whole note
                        bw = self.bw_images[page_index]
                        h_bw, w_bw = bw.shape[:2]
                        cx, cy = note.center
                        if 0 <= cy < h_bw and 0 <= cx < w_bw:
                            if bw[cy][cx] == 0:
                                note.is_on_line = True
                            else:
                                note.is_on_line = False
        print("determine if notes are on line", page_index, "erode_strength: ", erode_strength, "notes on line:", num_notes_on_line, "not on line", num_notes_not_on_line, "undetermined", num_notes_skipped)

    def get_staff_spacing(self, page_index):
        """Estimate the vertical spacing (in pixels) between adjacent staff lines on a page."""
        sl = self.staff_lines[page_index]
        if self.is_list_iterable(sl) and len(sl) >= 5:
            mid = self.image_widths[page_index] / 2
            spacings = [
                abs(sl[i + 4].calculate_y(mid) - sl[i].calculate_y(mid)) / 4.0
                for i in range(0, len(sl) - 4, 5)
            ]
            spacings = [s for s in spacings if s > 3.0]
            if spacings:
                return float(np.median(spacings))
        nh = self.get_note_height(page_index)
        if nh > 7:
            return float(nh - 2)
        notes = self.notes[page_index]
        if self.is_list_iterable(notes):
            heights = [n.get_height() for n in notes if n.get_height() > 4]
            if heights:
                return float(np.median(heights)) * 0.85
        return 12.0

    def determine_if_notes_are_on_line_auto(self, page_index, note_types=None):
        """
        Parameter-free line/space detection that does not require tuning erode_strength.
        Removes thick vertical structures (noteheads, stems, beams, barlines) using a
        vertical opening scaled automatically from staff spacing, leaving only thin
        horizontal staff/ledger lines, then compares center-band vs. edge-band line
        continuity in flanking strips left and right of each notehead.
        If note_types is provided (e.g. ("half", "whole")), only notes matching those types are checked.
        """
        num_notes_on_line = 0
        num_notes_not_on_line = 0
        num_notes_skipped = 0

        notes = self.notes[page_index]
        if not self.is_list_iterable(notes):
            return

        bw = self.bw_images[page_index]
        img_h, img_w = bw.shape[:2]

        # Fast path when only checking half/whole notes (no morphological pass needed)
        need_quarter = (note_types is None) or ("quarter" in note_types)
        if need_quarter:
            sp = self.get_staff_spacing(page_index)

            # Isolate thin horizontal strokes (staff & ledger lines) by subtracting vertically thick ink
            bw_inv = cv.bitwise_not(bw)
            v_k = max(4, int(round(sp * 0.45)))
            v_struct = cv.getStructuringElement(cv.MORPH_RECT, (1, v_k))
            thick_v = cv.dilate(cv.erode(bw_inv, v_struct), v_struct)
            thin_h = cv.bitwise_and(bw_inv, cv.bitwise_not(thick_v))

            # Band offsets relative to true staff spacing:
            # Center (on-line): |dy| <= 0.22 * sp
            # Space borders (on-space): 0.32 * sp <= |dy| <= 0.68 * sp
            c_r = max(1, int(round(sp * 0.22)))
            e_in = max(c_r + 1, int(round(sp * 0.32)))
            e_out = max(e_in + 2, int(round(sp * 0.68)))

            inner_x = max(4, int(round(sp * 0.55)))
            outer_x = max(inner_x + 6, int(round(sp * 1.55)))
            near_outer_x = max(inner_x + 4, int(round(sp * 1.05)))

            def band_max(xa, xb, ya, yb):
                xa, xb = max(0, xa), min(img_w, xb)
                ya, yb = max(0, ya), min(img_h, yb)
                if xb - xa < 3 or yb <= ya:
                    return 0.0
                return float(thin_h[ya:yb, xa:xb].mean(axis=1).max()) / 255.0

            def side_scores(xa, xb, cy):
                c_sc = band_max(xa, xb, cy - c_r, cy + c_r + 1)
                t_sc = band_max(xa, xb, cy - e_out, cy - e_in + 1)
                b_sc = band_max(xa, xb, cy + e_in, cy + e_out + 1)
                return c_sc, max(t_sc, b_sc)

        for note in notes:
            if note.is_on_line is not None:
                continue
            if note_types is not None and note.note_type not in note_types:
                continue
            cx, cy = note.center
            if not (0 <= cy < img_h and 0 <= cx < img_w):
                num_notes_skipped += 1
                continue

            if note.note_type != "quarter":
                note.is_on_line = (bw[cy, cx] == 0)
                if note.is_on_line:
                    num_notes_on_line += 1
                else:
                    num_notes_not_on_line += 1
                continue

            lc, le = side_scores(cx - outer_x, cx - inner_x, cy)
            rc, re = side_scores(cx + inner_x, cx + outer_x, cy)
            lc_n, le_n = side_scores(cx - near_outer_x, cx - inner_x, cy)
            rc_n, re_n = side_scores(cx + inner_x, cx + near_outer_x, cy)

            c_score = max(lc, rc, 0.9 * max(lc_n, rc_n))
            e_score = max(le, re, 0.9 * max(le_n, re_n))
            sym_c = min(lc_n, rc_n)
            sym_e = min(le_n, re_n)

            # Symmetric center line on both near sides indicates a staff/ledger line through the notehead
            if sym_c >= 0.40 and sym_e < 0.35:
                note.is_on_line = True
                num_notes_on_line += 1
            elif c_score >= 0.28 and (c_score - e_score) >= 0.12:
                note.is_on_line = True
                num_notes_on_line += 1
            elif e_score >= 0.28 and (e_score - c_score) >= 0.12:
                if sym_c >= 0.30 and sym_e < 0.25:
                    note.is_on_line = True
                    num_notes_on_line += 1
                else:
                    note.is_on_line = False
                    num_notes_not_on_line += 1
            else:
                note.is_on_line = None
                num_notes_skipped += 1

        print("determine if notes are on line (auto)", page_index, "notes on line:", num_notes_on_line, "not on line", num_notes_not_on_line, "undetermined", num_notes_skipped)

