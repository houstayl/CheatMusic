import os
import cv2 as cv
from FeatureObject import Feature
from staff_viterbi import StaffViterbiMixin
from staff_detection_mixin import StaffDetectionMixin
from region_calculation_mixin import RegionCalculationMixin
from review_sheet_mixin import ReviewSheetMixin
from note_processing import NoteProcessingMixin
from error_detection import ErrorDetectionMixin
from rendering_mixin import RenderingMixin


class ImageProcessing(
    StaffViterbiMixin,
    StaffDetectionMixin,
    RegionCalculationMixin,
    ReviewSheetMixin,
    NoteProcessingMixin,
    ErrorDetectionMixin,
    RenderingMixin,
):
    """Core page storage, image caches, and shared feature/geometry primitives."""

    def __init__(self, dirname, filename, num_pages):
        # TODO add stack for states
        self.dirname = dirname
        self.filename = filename
        self.num_pages = num_pages
        self.regions = [None] * self.num_pages
        self.images_filenames = []
        self.annotated_images_filenames = []
        self.images = []
        self.gray_images = []
        self.bw_images = []

        #BGR
        self.letter_colors = {
            'a': (182, 58, 103),
            'b': (160, 66, 216),
            'c': (62, 47, 246),
            'd': (41, 152, 254),
            'e': (1, 224, 255),
            'f': (52, 202, 119),
            'g': (136, 151, 1)
        }

        self.type_colors = {
            "bass_clef": (255, 0, 0),
            "treble_clef": (0, 125, 0),
            "note": (0, 0, 255),
            "barline": (0, 255, 255),
            "double_flat": (63, 0, 127),
            "flat": (127, 0, 0),
            "natural": (255, 255, 86),
            "sharp": (0, 127, 255),
            "double_sharp": (255, 0, 255),
            "staff_line": (0, 255, 0)

        }

        # features objects:
        # each index represents a page
        self.staff_lines = [None] * self.num_pages
        self.treble_clefs = [None] * self.num_pages
        self.bass_clefs = [None] * self.num_pages
        self.barlines = [None] * self.num_pages
        self.barlines_2d = [None] * self.num_pages

        self.accidentals = [None] * self.num_pages

        self.notes = [None] * self.num_pages
        self.image_heights = []
        self.image_widths = []
        self.all_clefs = [None] * self.num_pages

        # Used to instantly convert from type to array for that type

        for i in range(num_pages):
            self.images_filenames.append(os.path.join(dirname, 'SheetsMusic', 'page' + str(i) + '.jpg'))
            self.annotated_images_filenames.append(os.path.join(dirname, 'SheetsMusic', 'Annotated', 'annotated' + str(i) + '.png'))
            print(self.images_filenames[i])
            self.images.append(cv.imread(self.images_filenames[i]))
            self.image_heights.append(self.images[i].shape[0])
            self.image_widths.append(self.images[i].shape[1])
            self.gray_images.append(cv.cvtColor(self.images[i], cv.COLOR_BGR2GRAY))
            self.bw_images.append(cv.threshold(self.gray_images[i], 210, 255, cv.THRESH_BINARY)[1])

        self.array_types_dict = {
            "treble_clef": self.treble_clefs,
            "bass_clef": self.bass_clefs,
            "barline": self.barlines,
            "double_flat": self.accidentals,
            "flat": self.accidentals,
            "natural": self.accidentals,
            "sharp": self.accidentals,
            "double_sharp": self.accidentals,
            "note": self.notes,
            "staff_line": self.staff_lines
        }
        self._eye_comfort_cache = {}
        self._morph_cache = {}
        self._half_gray_cache = {}
        self.interpret_treble_as_alto = False
        self.interpret_bass_as_tenor = False

    def _ensure_caches(self):
        """Lazily initialize transient image caches (safe for unpickled instances)."""
        if not hasattr(self, "_eye_comfort_cache") or self._eye_comfort_cache is None:
            self._eye_comfort_cache = {}
        if not hasattr(self, "_morph_cache") or self._morph_cache is None:
            self._morph_cache = {}
        if not hasattr(self, "_half_gray_cache") or self._half_gray_cache is None:
            self._half_gray_cache = {}

    @staticmethod
    def _cache_put(cache_dict, key, value, max_entries):
        """Insert key/value into a bounded dict, evicting the oldest entries when over max_entries."""
        if key in cache_dict:
            del cache_dict[key]
        cache_dict[key] = value
        while len(cache_dict) > max_entries:
            oldest_key = next(iter(cache_dict))
            del cache_dict[oldest_key]

    def get_half_gray_image(self, page_index):
        """Return a cached 0.5x downsampled grayscale image for fast coarse-to-fine template matching."""
        self._ensure_caches()
        cached = self._half_gray_cache.get(page_index)
        if cached is not None:
            return cached
        gray = self.gray_images[page_index]
        if gray is None:
            return None
        gh, gw = gray.shape[:2]
        half = cv.resize(gray, (max(1, gw // 2), max(1, gh // 2)), interpolation=cv.INTER_AREA)
        self._cache_put(self._half_gray_cache, page_index, half, max_entries=16)
        return half

    def invalidate_page_cache(self, page_index=None):
        """Invalidate cached base/morph/pyramid images for a page or all pages."""
        self._ensure_caches()
        if page_index is None:
            self._eye_comfort_cache.clear()
            self._morph_cache.clear()
            self._half_gray_cache.clear()
        else:
            for key in [k for k in self._eye_comfort_cache if k[0] == page_index]:
                del self._eye_comfort_cache[key]
            for key in [k for k in self._morph_cache if k[0] == page_index]:
                del self._morph_cache[key]
            self._half_gray_cache.pop(page_index, None)

    def delete_page(self, page_index):
        """Remove a single page by index from all per-page lists and invalidate caches."""
        if not (0 <= page_index < self.num_pages):
            raise IndexError(f"Page index {page_index} out of range (num_pages={self.num_pages})")
        if self.num_pages <= 1:
            raise ValueError("Cannot delete the only remaining page")
        per_page_lists = (
            self.regions,
            self.images_filenames,
            self.annotated_images_filenames,
            self.images,
            self.gray_images,
            self.bw_images,
            self.staff_lines,
            self.treble_clefs,
            self.bass_clefs,
            self.barlines,
            self.barlines_2d,
            self.accidentals,
            self.notes,
            self.image_heights,
            self.image_widths,
            self.all_clefs,
        )
        for lst in per_page_lists:
            if isinstance(lst, list) and page_index < len(lst):
                lst.pop(page_index)
        self.num_pages -= 1
        self.invalidate_page_cache()

    def __getstate__(self):
        """Exclude transient render/morph/pyramid caches when pickling."""
        state = self.__dict__.copy()
        state.pop("_eye_comfort_cache", None)
        state.pop("_morph_cache", None)
        state.pop("_half_gray_cache", None)
        state.pop("_active_chord_error_ids", None)
        state.pop("_active_accidental_error_ids", None)
        return state

    def get_page_stats(self, page_index):
        n = 0
        a = 0
        if self.is_list_iterable(self.notes[page_index]):
            n = len(self.notes[page_index])
        if self.is_list_iterable(self.accidentals[page_index]):
            a = len(self.accidentals[page_index])
        return (n, a)

    def remove_feature(self, feature, page_index):
        if self.array_types_dict[feature.type][page_index] is not None:
            self.array_types_dict[feature.type][page_index].remove(feature)
        if self.regions[page_index] is not None:
            pass#todo regenerate region

    def is_point_within_feature(self, point, feature):
        if feature.topleft[0] < point[0] < feature.bottomright[0] and feature.topleft[1] < point[1] < feature.bottomright[1]:
            return True
        else:
            return False

    def find_closest_feature(self, feature_type, page_index, x, y, error=10):
        feature_list = self.array_types_dict[feature_type][page_index]
        min_distance = 1000000
        closest_feature = None
        #TODO barlines can be stored in 2d list, so convert to 1d to match how other features are stored
        #print("feature_lsit before flatten:", feature_list)

        #print("feature_lsit:",feature_list)
        if self.is_list_iterable(feature_list) == False:
            print("no features of type", feature_type)
            return
        for feature in feature_list:
            if self.is_point_within_feature((x, y), feature):
                return feature
            corners = [feature.topleft, feature.bottomright, (feature.topleft[0], feature.bottomright[1]), (feature.bottomright[0], feature.topleft[1])]
            for corner in corners:
                distance = self.get_distance(corner, (x, y))
                if distance < min_distance:
                    min_distance = distance
                    closest_feature = feature
        if min_distance < error:
            return closest_feature
        else:
            return None

    def get_distance(self, p1, p2):
        x2 = (p1[0] - p2[0]) * (p1[0] - p2[0])
        y2 = (p1[1] - p2[1]) * (p1[1] - p2[1])
        return (x2 + y2) ** .5

    def remove_adjacent_matches(self, points, error):
        i = 0
        count = 0
        #todo handle 2d list?
        while points is not None and i < len(points):
            j = i + 1
            while j < len(points):
                if self.get_distance(points[i].topleft, points[j].topleft) < error:
                    points.pop(j)
                    count += 1
                else:
                    j += 1
            i += 1
        return count

    def is_list_iterable(self, list):
        if list is not None and len(list) > 0:
            return True
        return False

    def add_feature_on_click(self, page_index, x, y, type):
        note_height = self.get_note_height(page_index)

        topleft = [x - note_height // 2, y - note_height]
        bottomright = [x + note_height // 2, y + note_height]
        if "flat" == type:
            topleft = [x - note_height // 2, y - (note_height * 3) // 2]
            bottomright = [x + note_height // 2, y + note_height // 2]
        elif "double_flat" == type:
            topleft = [x - note_height, y - (note_height * 3) // 2]
            bottomright = [x + note_height, y + note_height // 2]
        elif "double_sharp" == type:
            topleft = [x - note_height // 2, y - note_height // 2]
            bottomright = [x + note_height // 2, y + note_height // 2]
        topleft = [max(0, topleft[0]), max(0, topleft[1])]
        bottomright = [min(self.image_widths[page_index] - 1, bottomright[0]), min(self.image_heights[page_index] - 1, bottomright[1])]
        feature = Feature(topleft, bottomright, type)
        self.append_features(page_index, type, [feature])

    def sort_features(self, features):
        if features is not None:
            features.sort(key=lambda x: (x.topleft[1], x.topleft[0]))

    def is_feature_in_rectangle(self, feature, topleft, bottomright):
        if topleft[0] < feature.center[0] < bottomright[0] and topleft[1] < feature.center[1] < bottomright[1]:
            return True
        else:
            return False

    def get_note_height(self, page_index, adjustment=0):
        note_height = 5
        if self.is_list_iterable(self.staff_lines[page_index]) and len(self.staff_lines[page_index]) > 4:
            mid = int(self.image_widths[page_index] / 2)
            note_height = int(abs(self.staff_lines[page_index][4].calculate_y(mid) - self.staff_lines[page_index][0].calculate_y(mid)) / 4)
            note_height = note_height - adjustment
            #print(note_size)
        else:
            print("need more staff lines to auto resize notes")
        return note_height + 2

    def do_features_overlap(self, one, two):
        #if one feature is to the left
        if one.bottomright[0] <= two.topleft[0] or two.bottomright[0] <= one.topleft[0]:
            return False
        #if one feature is above
        if one.bottomright[1] <= two.topleft[1] or two.bottomright[1] <= one.topleft[1]:
            return False
        return True

    def do_features_overlap_inclusive(self, one, two):
        # if one feature is to the left
        if one.bottomright[0] < two.topleft[0] or two.bottomright[0] < one.topleft[0]:
            return False
        # if one feature is above
        if one.bottomright[1] < two.topleft[1] or two.bottomright[1] < one.topleft[1]:
            return False
        return True

    def does_vertical_line_intersect_feature(self, line_top, line_bottom, feature):
        # Unpack coordinates for readability
        line_x, line_y_top = line_top
        _, line_y_bottom = line_bottom

        rect_x_left, rect_y_top = feature.topleft
        rect_x_right, rect_y_bottom = feature.bottomright

        # Condition 1: The vertical line's x-coordinate must be strictly inside the rectangle's horizontal boundaries
        if line_x <= rect_x_left or line_x >= rect_x_right:
            return False

        # Condition 2: The line must overlap the rectangle vertically, excluding cases where it only touches the edges
        if line_y_bottom <= rect_y_top or line_y_top >= rect_y_bottom:
            return False

        # If both conditions are satisfied, the line intersects the rectangle
        return True

    def does_horizontal_line_intersect_feature(self, line_left, line_right, feature):
        # Unpack coordinates for readability
        line_x_left, line_y = line_left
        line_x_right, _ = line_right

        rect_x_left, rect_y_top = feature.topleft
        rect_x_right, rect_y_bottom = feature.bottomright

        # Condition 1: The horizontal line's y-coordinate must be strictly inside the rectangle's vertical boundaries
        if line_y <= rect_y_top or line_y >= rect_y_bottom:
            return False

        # Condition 2: The line must overlap the rectangle horizontally, excluding cases where it only touches the edges
        if line_x_right <= rect_x_left or line_x_left >= rect_x_right:
            return False

        # If both conditions are satisfied, the line intersects the rectangle
        return True

    def extend_notes(self, page_index, up, down, left, right, note_type=None):
        """
        Extend every note on page_index by 1 pixel in each requested direction
        (up, down, left, right) as long as the newly extended edge does not
        strictly intersect another note. Uses a 32x32 spatial hash grid for O(N)
        performance instead of O(N^2) pairwise checks.
        """
        notes = self.notes[page_index]
        if not self.is_list_iterable(notes):
            print("need to add notes to the page")
            return
        n = len(notes)
        if n == 0:
            return
        w_img = self.image_widths[page_index]
        h_img = self.image_heights[page_index]

        # Cache coordinates in flat lists to avoid repeated attribute lookups
        xs0 = [0] * n
        ys0 = [0] * n
        xs1 = [0] * n
        ys1 = [0] * n
        grid = {}
        grid_get = grid.get

        for i, note in enumerate(notes):
            x0, y0 = note.topleft
            x1, y1 = note.bottomright
            xs0[i] = x0
            ys0[i] = y0
            xs1[i] = x1
            ys1[i] = y1
            for gx in range(x0 >> 5, (x1 >> 5) + 1):
                for gy in range(y0 >> 5, (y1 >> 5) + 1):
                    cell = grid_get((gx, gy))
                    if cell is None:
                        grid[(gx, gy)] = [i]
                    else:
                        cell.append(i)

        if up == 1:
            for i in range(n):
                x0 = xs0[i]
                y0 = ys0[i]
                x1 = xs1[i]
                new_y0 = y0 - 1
                if new_y0 < 0:
                    continue
                gy = new_y0 >> 5
                blocked = False
                for gx in range(x0 >> 5, (x1 >> 5) + 1):
                    cell = grid_get((gx, gy))
                    if cell is None:
                        continue
                    for j in cell:
                        if j != i and ys0[j] < new_y0 < ys1[j] and x1 > xs0[j] and x0 < xs1[j]:
                            blocked = True
                            break
                    if blocked:
                        break
                if not blocked:
                    ys0[i] = new_y0
                    notes[i].topleft[1] = new_y0
                    if gy != (y0 >> 5):
                        for gx in range(x0 >> 5, (x1 >> 5) + 1):
                            cell = grid_get((gx, gy))
                            if cell is None:
                                grid[(gx, gy)] = [i]
                            else:
                                cell.append(i)

        if down == 1:
            for i in range(n):
                x0 = xs0[i]
                x1 = xs1[i]
                y1 = ys1[i]
                new_y1 = y1 + 1
                if new_y1 >= h_img:
                    continue
                gy = new_y1 >> 5
                blocked = False
                for gx in range(x0 >> 5, (x1 >> 5) + 1):
                    cell = grid_get((gx, gy))
                    if cell is None:
                        continue
                    for j in cell:
                        if j != i and ys0[j] < new_y1 < ys1[j] and x1 > xs0[j] and x0 < xs1[j]:
                            blocked = True
                            break
                    if blocked:
                        break
                if not blocked:
                    ys1[i] = new_y1
                    notes[i].bottomright[1] = new_y1
                    if gy != (y1 >> 5):
                        for gx in range(x0 >> 5, (x1 >> 5) + 1):
                            cell = grid_get((gx, gy))
                            if cell is None:
                                grid[(gx, gy)] = [i]
                            else:
                                cell.append(i)

        if left == 1:
            for i in range(n):
                x0 = xs0[i]
                y0 = ys0[i]
                y1 = ys1[i]
                new_x0 = x0 - 1
                if new_x0 < 0:
                    continue
                gx = new_x0 >> 5
                blocked = False
                for gy in range(y0 >> 5, (y1 >> 5) + 1):
                    cell = grid_get((gx, gy))
                    if cell is None:
                        continue
                    for j in cell:
                        if j != i and xs0[j] < new_x0 < xs1[j] and y1 > ys0[j] and y0 < ys1[j]:
                            blocked = True
                            break
                    if blocked:
                        break
                if not blocked:
                    xs0[i] = new_x0
                    notes[i].topleft[0] = new_x0
                    if gx != (x0 >> 5):
                        for gy in range(y0 >> 5, (y1 >> 5) + 1):
                            cell = grid_get((gx, gy))
                            if cell is None:
                                grid[(gx, gy)] = [i]
                            else:
                                cell.append(i)

        if right == 1:
            for i in range(n):
                y0 = ys0[i]
                x1 = xs1[i]
                y1 = ys1[i]
                new_x1 = x1 + 1
                if new_x1 >= w_img:
                    continue
                gx = new_x1 >> 5
                blocked = False
                for gy in range(y0 >> 5, (y1 >> 5) + 1):
                    cell = grid_get((gx, gy))
                    if cell is None:
                        continue
                    for j in cell:
                        if j != i and xs0[j] < new_x1 < xs1[j] and y1 > ys0[j] and y0 < ys1[j]:
                            blocked = True
                            break
                    if blocked:
                        break
                if not blocked:
                    xs1[i] = new_x1
                    notes[i].bottomright[0] = new_x1
                    if gx != (x1 >> 5):
                        for gy in range(y0 >> 5, (y1 >> 5) + 1):
                            cell = grid_get((gx, gy))
                            if cell is None:
                                grid[(gx, gy)] = [i]
                            else:
                                cell.append(i)

    def reduce_image_size(self, page_index, blackness):
        if self.is_list_iterable(self.staff_lines[page_index]):
            self.staff_lines[page_index] = []
        if self.is_list_iterable(self.treble_clefs[page_index]):
            self.treble_clefs[page_index] = []
        if self.is_list_iterable(self.bass_clefs[page_index]):
            self.bass_clefs[page_index] = []
        if self.is_list_iterable(self.barlines[page_index]):
            self.barlines[page_index] = []
        if self.is_list_iterable(self.barlines_2d[page_index]):
            self.barlines_2d[page_index] = []
        if self.is_list_iterable(self.accidentals[page_index]):
            self.accidentals[page_index] = []
        if self.is_list_iterable(self.notes[page_index]):
            self.notes[page_index] = []
        if self.is_list_iterable(self.all_clefs[page_index]):
            self.all_clefs[page_index] = []
        if self.is_list_iterable(self.regions[page_index]):
            self.regions[page_index] = []

        self.image_widths[page_index] = self.image_widths[page_index] // 2
        self.image_heights[page_index] = self.image_heights[page_index] // 2
        self.images[page_index] = cv.resize(self.images[page_index], (self.image_widths[page_index], self.image_heights[page_index]), interpolation=cv.INTER_AREA)
        cv.imwrite(self.images_filenames[page_index], self.images[page_index])
        self.regenerate_images(page_index, blackness)

    def regenerate_images(self, page_index, blackness):
        print("regenerating images ", page_index, "blackness: ", blackness)
        img = cv.imread(self.images_filenames[page_index])
        if img is None:
            print("Error: could not read image file", self.images_filenames[page_index])
            return
        h, w = img.shape[:2]
        if h == self.image_heights[page_index] and w == self.image_widths[page_index]:
            self.images[page_index] = img
            self.gray_images[page_index] = cv.cvtColor(self.images[page_index], cv.COLOR_BGR2GRAY)
            self.bw_images[page_index] = cv.threshold(self.gray_images[page_index], blackness, 255, cv.THRESH_BINARY)[1]
            self.invalidate_page_cache(page_index)
        else:
            print("Error. Current image dimensions", self.image_heights[page_index], self.image_widths[page_index], "Read in image dims", h, w)

    def load_sub_image(self, page_index, coord, sub_image, blackness):
        if sub_image is None:
            print("Error: sub_image is None")
            return
        h_img, w_img = self.images[page_index].shape[:2]
        x0 = max(0, min(w_img, int(coord[0])))
        y0 = max(0, min(h_img, int(coord[1])))
        x1 = max(0, min(w_img, int(coord[2])))
        y1 = max(0, min(h_img, int(coord[3])))
        target_h, target_w = y1 - y0, x1 - x0
        if target_h <= 0 or target_w <= 0:
            return
        if sub_image.shape[:2] != (target_h, target_w):
            print(f"Error: sub_image shape {sub_image.shape[:2]} does not match target {(target_h, target_w)}")
            return
        self.images[page_index][y0:y1, x0:x1] = sub_image
        self.gray_images[page_index][y0:y1, x0:x1] = cv.cvtColor(sub_image, cv.COLOR_BGR2GRAY)
        self.bw_images[page_index][y0:y1, x0:x1] = cv.threshold(self.gray_images[page_index][y0:y1, x0:x1], blackness, 255, cv.THRESH_BINARY)[1]
        self.invalidate_page_cache(page_index)

    def append_features(self, page_index, type, new_features):
        #TODO use this method in window.py
        #current_features = self.array_types_dict[type][page_index]
        if self.array_types_dict[type][page_index] is not None:
            self.array_types_dict[type][page_index] = self.array_types_dict[type][page_index] + new_features
        else:
            self.array_types_dict[type][page_index] = new_features
        self.sort_features(self.array_types_dict[type][page_index])

    def shift_note_and_accidental_colors(self, page_index, direction):
        notes = self.notes[page_index]
        accidentals = self.accidentals[page_index]
        if self.is_list_iterable(notes) == True:
            for i in range(len(notes)):
                if notes[i].letter != "":
                    number = ord(notes[i].letter.lower()) - ord('a')
                    number = (number + direction) % 7
                    notes[i].letter = chr(ord('a') + number)
        else:
            print("No notes to shift on page", page_index)
        if self.is_list_iterable(accidentals) == True:
            for i in range(len(accidentals)):
                if accidentals[i].letter != "":
                    number = ord(accidentals[i].letter.lower()) - ord('a')
                    number = (number + direction) % 7
                    accidentals[i].letter = chr(ord('a') + number)
        else:
            print("No accidentals to shift on page", page_index)
