import threading
import cv2 as cv
import numpy as np
from Note import Note

_RENDER_TLS = threading.local()


class RenderingMixin:
    """Non-destructive page rendering, note/accidental shading, and visual overlays."""

    def fill_in_half_note_without_writing(self, page_index, note, color, img):
        #travel from center to top until you hit black. if you dont hit black, dont fill.
        # draw cross hair. if sharp add upper cross hair if flat add lower cross hair
        note_height = self.get_note_height(page_index)
        img_h, img_w = img.shape[:2]
        topleft = [max(0, note.topleft[0]), max(0, note.topleft[1])]
        bottomright = [min(img_w, note.bottomright[0]), min(img_h, note.bottomright[1])]
        if topleft[0] >= bottomright[0] or topleft[1] >= bottomright[1]:
            return
        center = note.center
        accidental = note.accidental.lower()
        if accidental == "" or accidental == "natural":
            return

        # Copy slice so cv.floodFill does not mutate self.bw_images[page_index]
        sub_image = self.bw_images[page_index][topleft[1]:bottomright[1], topleft[0]:bottomright[0]].copy()
        h, w = sub_image.shape[:2]
        if h == 0 or w == 0:
            return
        sub_mask = np.zeros((h + 2, w + 2), np.uint8)
        rects = []
        center_x, center_y = [note.center[0] - topleft[0], note.center[1] - topleft[1]]
        x_radius = note.get_width() // 2
        y_radius = note.get_height() // 2
        max_radius = max(x_radius, y_radius)
        break_loop = False
        for radius in range(max_radius + 1):
            for y_offset in range(-radius, radius + 1):
                for x_offset in range(-radius, radius + 1):
                    if radius > 0 and abs(x_offset) < radius and abs(y_offset) < radius:
                        continue
                    x_traverse = center_x + x_offset
                    y_traverse = center_y + y_offset

                    if 0 <= x_traverse < w and 0 <= y_traverse < h:
                        if sub_image[y_traverse][x_traverse] > 0:
                            start_point = (x_traverse, y_traverse)
                            _, _, _, rect = cv.floodFill(sub_image, sub_mask, start_point, 255)
                            if rect != (0, 0, 0, 0):
                                x, y, width, height = rect
                                if height > note_height * 1.5 or width > note_height * 2:
                                    print("Half note is open")
                                rects.append(rect)
                                if note.is_on_line == False:
                                    break_loop = True
                            if len(rects) == 2:
                                break_loop = True
                    if break_loop:
                        break
                if break_loop:
                    break
            if break_loop:
                break

        if accidental == "flat":
            topleft[1] = max(topleft[1], min(center[1], bottomright[1]))
        elif accidental == "sharp":
            bottomright[1] = min(bottomright[1], max(center[1], topleft[1]))
        elif accidental == "double_flat":
            bottomright[0] = min(bottomright[0], max(center[0], topleft[0]))
        elif accidental == "double_sharp":
            topleft[0] = max(topleft[0], min(center[0], bottomright[0]))

        if topleft[0] >= bottomright[0] or topleft[1] >= bottomright[1]:
            return

        y_start = topleft[1] - max(0, note.topleft[1])
        x_start = topleft[0] - max(0, note.topleft[0])
        y_end = y_start + (bottomright[1] - topleft[1])
        x_end = x_start + (bottomright[0] - topleft[0])
        adjusted_sub_mask = sub_mask[1 + y_start:y_end + 1, 1 + x_start:x_end + 1]
        img[topleft[1]:bottomright[1], topleft[0]:bottomright[0]][adjusted_sub_mask == 1] = color

    def fill_in_feature_without_writing(self, page_index, feature, color, img):
        accidental = feature.accidental.lower()
        topleft = list(feature.topleft)
        bottomright = list(feature.bottomright)
        if accidental == "flat":
            topleft = [feature.topleft[0], feature.center[1]]
        elif accidental == "sharp":
            bottomright = [feature.bottomright[0], feature.center[1]]
        elif accidental == "double_flat":
            bottomright = [feature.center[0], feature.bottomright[1]]
        elif accidental == "double_sharp":
            topleft = [feature.center[0], feature.topleft[1]]

        img_h, img_w = img.shape[:2]
        x0 = max(0, topleft[0])
        y0 = max(0, topleft[1])
        x1 = min(img_w, bottomright[0])
        y1 = min(img_h, bottomright[1])
        if x0 >= x1 or y0 >= y1:
            return
        sub_image = self.bw_images[page_index][y0:y1, x0:x1]
        mask = sub_image == 0
        img[y0:y1, x0:x1][mask] = color
        #if isinstance(feature, Note):
        #    img[] = self.images[page_index][]
        #TODO if note: img[other side] = self.images[]

    def draw_staff_lines_without_writing(self, page_index, img):
        if self.staff_lines[page_index] is not None:
            for line in self.staff_lines[page_index]:
                cv.line(img, line.topleft, line.bottomright, self.type_colors["staff_line"], 1)

    def draw_border(self, img, feature):
        cv.rectangle(img, feature.topleft, feature.bottomright, self.type_colors[feature.type], 1)

    def draw_crosshair(self, img, feature):
        x_mid = feature.center[0]
        y_mid = feature.center[1]
        x0 = feature.topleft[0]
        y0 = feature.topleft[1]
        x1 = feature.bottomright[0]
        y1 = feature.bottomright[1]
        cv.line(img, (x_mid, y0), (x_mid, y1), self.type_colors[feature.type], 1)
        cv.line(img, (x0, y_mid), (x1, y_mid), self.type_colors[feature.type], 1)

    def does_note_match_only_show_this_note_type(self, feature, only_show_this_note_type, page_index):
        if only_show_this_note_type == None or only_show_this_note_type == "none":
            return True
        if only_show_this_note_type is not None:
            if len(only_show_this_note_type) == 1:  # if only showing a letter color
                if feature.letter.lower() != only_show_this_note_type:
                    return False
                else:
                    return True
            else:  # only show notes on line of not on line
                if only_show_this_note_type == "on_line":
                    if isinstance(feature, Note) and feature.is_on_line != True:
                        return False
                    else:
                        return True
                elif only_show_this_note_type == "not_on_line":
                    if isinstance(feature, Note) and feature.is_on_line != False:
                        return False
                    else:
                        return True
                elif only_show_this_note_type == "undetermined":
                    if isinstance(feature, Note) and feature.is_on_line == None:
                        return True
                    else:
                        return False
                elif only_show_this_note_type == "chord_errors":
                    if isinstance(feature, Note):
                        if self.does_note_have_letter_error_based_off_overlapping_note(page_index, feature):
                            return True
                        else:
                            return False
                    else:
                        return False
                elif only_show_this_note_type == "chord_errors_improved":
                    if isinstance(feature, Note):
                        err_ids = getattr(_RENDER_TLS, "chord_error_ids", None)
                        if err_ids is None:
                            err_ids = self.find_chord_letter_errors_improved(page_index)
                        return id(feature) in err_ids
                    else:
                        return False
                elif only_show_this_note_type == "accidental_errors":
                    if feature.is_accidental() or isinstance(feature, Note):
                        err_ids = getattr(_RENDER_TLS, "accidental_error_ids", None)
                        if err_ids is None:
                            err_ids = self.find_accidental_errors(page_index)
                        return id(feature) in err_ids
                    else:
                        return False
                elif only_show_this_note_type == "tie_errors":
                    if isinstance(feature, Note):
                        err_ids = getattr(_RENDER_TLS, "tie_error_ids", None)
                        if err_ids is None:
                            err_ids = self.find_tie_errors(page_index)
                        return id(feature) in err_ids
                    else:
                        return False
                elif only_show_this_note_type == "non_natural":
                    if isinstance(feature, Note):
                        return (feature.accidental or "").lower() in ("sharp", "flat", "double_sharp", "double_flat")
                    return False


    def draw_features_without_writing(self, features, page_index, img, show_borders, show_crosshairs, only_show_this_note_type=None):
        if self.is_list_iterable(features[page_index]):
            _RENDER_TLS.chord_error_ids = (
                self.find_chord_letter_errors_improved(page_index)
                if (only_show_this_note_type == "chord_errors_improved" and features is self.notes)
                else None
            )
            _RENDER_TLS.tie_error_ids = (
                self.find_tie_errors(page_index)
                if (only_show_this_note_type == "tie_errors" and features is self.notes)
                else None
            )
            owned_acc_cache = False
            if only_show_this_note_type == "accidental_errors" and (features is self.accidentals or features is self.notes):
                if getattr(_RENDER_TLS, "accidental_error_ids", None) is None:
                    _RENDER_TLS.accidental_error_ids = self.find_accidental_errors(page_index)
                    owned_acc_cache = True
            try:
                for feature in features[page_index]:
                    # if it is a note or accidental that has a letter labeled
                    if feature.letter != "":
                        if self.does_note_match_only_show_this_note_type(feature, only_show_this_note_type, page_index) is False:
                            continue
                        color = self.letter_colors[feature.letter.lower()]
                        self.fill_in_feature_without_writing(page_index, feature, color, img)
                        if isinstance(feature, Note) and (feature.note_type == "half" or feature.note_type == "whole"):
                            self.fill_in_half_note_without_writing(page_index, feature, color, img)
                    #if feature does note have a letter
                    else:
                        cv.rectangle(img, feature.topleft, feature.bottomright, self.type_colors[feature.type], 2)
                    if show_borders == True:
                        self.draw_border(img, feature)
                    if show_crosshairs == True:
                        self.draw_crosshair(img, feature)
            finally:
                _RENDER_TLS.chord_error_ids = None
                _RENDER_TLS.tie_error_ids = None
                if owned_acc_cache:
                    _RENDER_TLS.accidental_error_ids = None


    @staticmethod
    def _get_filter_flag(flag):
        return flag.get() if hasattr(flag, "get") else flag

    def _get_base_page_image(self, page_index, eye_comfort_mode):
        self._ensure_caches()
        mode = str(eye_comfort_mode)
        cache_key = (page_index, mode)
        cached = self._eye_comfort_cache.get(cache_key)
        if cached is not None:
            return np.copy(cached)

        base = np.copy(self.images[page_index])
        if mode == '1':
            base = cv.bitwise_not(base)
        elif mode == '2':
            gray = self.gray_images[page_index]
            base[gray > 210] = (230, 230, 230)
        self._cache_put(self._eye_comfort_cache, cache_key, base, max_entries=4)
        return np.copy(base)

    def draw_image_without_writing(self, filter_list, page_index, show_borders, show_crosshairs, eye_comfort_mode, current_feature, scale, only_show_this_note_type=None, show_viterbi_curves=False, staff_line_error=0, hide_all_features=False):
        img = self._get_base_page_image(page_index, eye_comfort_mode)
        if hide_all_features:
            mode = str(eye_comfort_mode)
            if mode == '1':
                bg_color = (0, 0, 0)
            elif mode == '2':
                bg_color = (230, 230, 230)
            else:
                bg_color = (255, 255, 255)
            h, w = img.shape[:2]
            for feat_list in (
                self.bass_clefs[page_index],
                self.treble_clefs[page_index],
                self.barlines[page_index],
                self.accidentals[page_index],
                self.notes[page_index],
            ):
                if not self.is_list_iterable(feat_list):
                    continue
                for feature in feat_list:
                    x0 = max(0, min(w - 1, int(feature.topleft[0])))
                    y0 = max(0, min(h - 1, int(feature.topleft[1])))
                    x1 = max(0, min(w - 1, int(feature.bottomright[0])))
                    y1 = max(0, min(h - 1, int(feature.bottomright[1])))
                    cv.rectangle(img, (x0, y0), (x1, y1), bg_color, -1)
            if current_feature is not None:
                cv.rectangle(img, current_feature.topleft, current_feature.bottomright, (0, 0, 0), 1)
            if scale == 1 or scale == 1.0:
                return img
            interp = cv.INTER_AREA if scale < 1.0 else cv.INTER_LINEAR
            return cv.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=interp)

        if self._get_filter_flag(filter_list[0]) == 1:  # staffline
            self.draw_staff_lines_without_writing(page_index, img)
        if show_viterbi_curves:
            self.draw_viterbi_staff_curves_without_writing(page_index, img, staff_line_error=staff_line_error)
        if self._get_filter_flag(filter_list[2]) == 1:  # bass clef
            self.draw_features_without_writing(self.bass_clefs, page_index, img, show_borders, show_crosshairs)
        if self._get_filter_flag(filter_list[3]) == 1:  # treble clef
            self.draw_features_without_writing(self.treble_clefs, page_index, img, show_borders, show_crosshairs)
        if self._get_filter_flag(filter_list[4]) == 1:  # barline
            self.draw_features_without_writing(self.barlines, page_index, img, show_borders, show_crosshairs)
        if only_show_this_note_type == "accidental_errors":
            _RENDER_TLS.accidental_error_ids = self.find_accidental_errors(page_index)
        try:
            if self._get_filter_flag(filter_list[6]) == 1:  # accidental
                self.draw_features_without_writing(self.accidentals, page_index, img, show_borders, show_crosshairs, only_show_this_note_type)
            if self._get_filter_flag(filter_list[5]) == 1:  # note
                self.draw_features_without_writing(self.notes, page_index, img, show_borders, show_crosshairs, only_show_this_note_type)
        finally:
            _RENDER_TLS.accidental_error_ids = None
        if self._get_filter_flag(filter_list[7]) == 1:  # region border
            if self.regions[page_index] is not None:
                for region in self.regions[page_index]:
                    if region.clef == "bass_clef" or region.clef == "treble_clef":
                        cv.rectangle(img, region.topleft, region.bottomright, self.type_colors[region.clef], 1)
        if current_feature is not None:
            cv.rectangle(img, current_feature.topleft, current_feature.bottomright, (0, 0, 0), 1)
        if scale == 1 or scale == 1.0:
            return img
        h, w = img.shape[:2]
        interp = cv.INTER_AREA if scale < 1.0 else cv.INTER_LINEAR
        return cv.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=interp)





