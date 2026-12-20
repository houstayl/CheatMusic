import math
import cv2 as cv
import numpy as np
from FeatureObject import Feature
from StaffLine import StaffLine


class StaffDetectionMixin:
    """Staff-line and barline detection, placement, and geometric lookup."""

    def get_barline_bounds_at_click(self, page_index, x, y):
        """
        Return (top, bottom) y-coordinates spanning the closest pair of consecutive
        5-line staff sets (10 lines: top of upper staff to bottom of lower staff)
        to (x, y) — without requiring even/odd alignment. Falls back to a single
        5-line staff if fewer than 10 staff lines exist.
        """
        staff_lines = self.staff_lines[page_index]
        if not self.is_list_iterable(staff_lines) or len(staff_lines) < 5:
            return None
        img_h = self.image_heights[page_index]
        if len(staff_lines) < 10:
            top = staff_lines[0].calculate_y(x)
            bottom = staff_lines[4].calculate_y(x)
            if bottom < top:
                top, bottom = bottom, top
            return (max(0, int(top)), min(img_h - 1, int(bottom)))

        best_bounds = None
        best_key = None
        for i in range(0, len(staff_lines) - 9, 5):
            top = staff_lines[i].calculate_y(x)
            bottom = staff_lines[i + 9].calculate_y(x)
            if bottom < top:
                top, bottom = bottom, top
            if top <= y <= bottom:
                dist = 0
            else:
                dist = min(abs(y - top), abs(y - bottom))
            mid_dist = abs(y - (top + bottom) * 0.5)
            key = (dist, mid_dist)
            if best_key is None or key < best_key:
                best_key = key
                best_bounds = (max(0, int(top)), min(img_h - 1, int(bottom)))
        return best_bounds

    def add_barline_on_click(self, page_index, x, y):
        bounds = self.get_barline_bounds_at_click(page_index, x, y)
        if bounds is not None:
            top, bottom = bounds
            barline = Feature([x, top], [x + 4, bottom], "barline")
            self.append_features(page_index, "barline", [barline])
            return
        print("staff line error when adding barline")

    def get_barlines(self, page_index, erode_strength):
        existing_barlines = (
            list(self.barlines[page_index])
            if self.is_list_iterable(self.barlines[page_index])
            else []
        )
        print("getting barlines page", page_index)
        start_and_end_staff_lines = []
        #0 and 9th staff lines
        if self.is_list_iterable(self.staff_lines[page_index]):
            for i in range(0 ,len(self.staff_lines[page_index]), 10):
                if i + 9 < len(self.staff_lines[page_index]):
                    start_and_end_staff_lines.append([self.staff_lines[page_index][i], self.staff_lines[page_index][i + 9]])
        else:
            print("needs staff lines")
            return
        vertical = self.get_vertical_image(page_index, erode_strength)
        height, width = vertical.shape[:2]

        barlines = []
        error = 10
        if start_and_end_staff_lines:
            # Single C++ connected-components pass (4-connectivity matches cv.floodFill)
            num_labels, _, stats, _ = cv.connectedComponentsWithStats(vertical, connectivity=4)
            # Precompute rough vertical bounds for each system to skip non-matching components quickly
            mid_x = width / 2.0
            sys_info = []
            for start, end in start_and_end_staff_lines:
                min_h = max(10, int(abs(end.calculate_y(mid_x) - start.calculate_y(mid_x)) - error * 3))
                sys_info.append((start, end, min_h))

            for lbl in range(1, num_labels):
                w_cc = int(stats[lbl, cv.CC_STAT_WIDTH])
                if w_cc >= 10:
                    continue
                x_cc = int(stats[lbl, cv.CC_STAT_LEFT])
                y_cc = int(stats[lbl, cv.CC_STAT_TOP])
                h_cc = int(stats[lbl, cv.CC_STAT_HEIGHT])
                y_bot = y_cc + h_cc
                for start, end, min_h in sys_info:
                    if h_cc < min_h:
                        continue
                    y_probe = start.calculate_y(x_cc) + 10
                    if y_cc <= y_probe < y_bot and abs(end.calculate_y(x_cc + w_cc) - y_bot) < error:
                        barlines.append(Feature([x_cc, y_cc], [x_cc + 4, y_bot], "barline"))
                        break

        self.sort_features(barlines)
        self.remove_adjacent_matches(barlines, 10)

        # Keep all existing (e.g. user-added) barlines intact; only add non-duplicate generated barlines
        new_barlines = []
        for b in barlines:
            is_dup = False
            for ex in existing_barlines:
                ov_y = min(b.bottomright[1], ex.bottomright[1]) - max(b.topleft[1], ex.topleft[1])
                if abs(b.center[0] - ex.center[0]) <= 10 and ov_y > 0:
                    is_dup = True
                    break
            if not is_dup:
                new_barlines.append(b)

        self.barlines[page_index] = existing_barlines + new_barlines
        self.sort_barlines(page_index, error=30)

    def detect_staff_line_group(self, page_index, img, x, top_y, bottom_y, staff_line_thickness=5):
        points = []

        # Iterate through the y-axis in the column (x)

        # Extract the column slice for the given x-coordinate
        column_slice = img[top_y:bottom_y, x]
        # Check in-bounds for the entire column (boolean array)
        #in_bounds_mask = np.array([
        #    self.in_bounds(x, y, self.image_widths[page_index], self.image_heights[page_index])
        #    for y in range(top_y, bottom_y)
        #])

        # Identify white pixels (255) and apply the in-bounds mask
        white_pixels_mask = (column_slice == 255)# & in_bounds_mask

        # Find indices where white pixels start and end (by diffing the mask)
        diff = np.diff(np.concatenate(([0], white_pixels_mask.astype(int), [0])))

        # Indices where white regions start and end
        starts = np.where(diff == 1)[0]
        ends = np.where(diff == -1)[0]

        # Iterate over each detected white region
        for start, end in zip(starts, ends):
            y_start = start + top_y  # Adjust relative start index to absolute coordinate
            y_end = end + top_y  # Adjust relative end index to absolute coordinate

            # Check if the detected white region is too thick
            thickness = y_end - y_start
            if thickness > staff_line_thickness:
                return False

            # Store the midpoint of the valid white region
            midpoint = y_start + thickness // 2
            points.append(midpoint)

        # Ensure exactly 5 points were detected
        if len(points) != 5:
            return False

        # Calculate the expected spacing between points
        spacing = points[1] - points[0]

        # Check that the spacing between points is consistent
        for i in range(1, len(points) - 1):
            if abs((points[i + 1] - points[i]) - spacing) > 2:
                return False

        # Return the detected points if all conditions are met
        #print(points)
        return points

    def get_all_region_staff_line_groups(self, page_index):
        groups = []
        if self.is_list_iterable(self.regions[page_index]):
            for region in self.regions[page_index]:
                if self.is_list_iterable(region.staff_line_groups):
                    for group in region.staff_line_groups:
                        groups.append(group)
        return groups

    @staticmethod
    def _is_valid_staff_column(img, x, group, half_w=12):
        """
        Verify each of the 5 points in `group` lies on a locally continuous horizontal
        line (within y +/- 1 across [x - half_w, x + half_w]), rejecting curved ties,
        slurs, and isolated noise specks.
        """
        h, w = img.shape[:2]
        x0 = max(0, x - half_w)
        x1 = min(w, x + half_w + 1)
        if x1 - x0 < 5:
            return True
        span = float(x1 - x0)
        for y in group:
            y0 = max(0, y - 1)
            y1 = min(h, y + 2)
            col_has_ink = np.any(img[y0:y1, x0:x1] > 0, axis=0)
            if col_has_ink.sum() / span < 0.72:
                return False
        return True

    @staticmethod
    def _line_ink_coverage(img, x0, x1, y0, y1, n_samples=60):
        """Fraction of sampled points along the segment (x0,y0)->(x1,y1) hitting ink within y +/- 1."""
        h, w = img.shape[:2]
        xs = np.linspace(x0, x1, n_samples)
        ys = np.linspace(y0, y1, n_samples)
        xi = np.clip(np.round(xs).astype(np.int32), 0, w - 1)
        yi = np.clip(np.round(ys).astype(np.int32), 1, h - 2)
        hits = (img[yi, xi] > 0) | (img[yi - 1, xi] > 0) | (img[yi + 1, xi] > 0)
        return float(hits.mean())

    def _get_staff_lines_from_binary(self, page_index, check_num_clefs_and_staff_lines, treble_clef_margin, use_horizontal_erode, correct_staff_lines=False):
        mode_label = " using horizontal erode" if use_horizontal_erode else ""
        print(f"getting staff lines{mode_label} on page", page_index)
        self.sort_clefs(page_index)
        num_lines = len(self.staff_lines[page_index]) if self.is_list_iterable(self.staff_lines[page_index]) else 0
        if not self.is_list_iterable(self.all_clefs[page_index]):
            print("Need to add clefs")
            return

        staff_line_areas = []
        max_w = self.image_widths[page_index] - 1
        max_h = self.image_heights[page_index] - 1
        for row in self.all_clefs[page_index]:
            clef = row[0]
            adjustment = 0 if (clef.type == "treble_clef" and treble_clef_margin is False) else 20
            top = [max(0, clef.topleft[0]), max(0, clef.topleft[1] - adjustment)]
            bottom = [min(max_w, clef.topleft[0]), min(max_h, clef.bottomright[1] + adjustment)]
            staff_line_areas.append([top, bottom])

        if check_num_clefs_and_staff_lines and len(staff_line_areas) * 5 == num_lines:
            print("no new clefs")
            return

        current_staff_lines = []
        img = cv.bitwise_not(self.bw_images[page_index])
        if use_horizontal_erode:
            horizontal_structure = cv.getStructuringElement(cv.MORPH_RECT, (5, 1))
            img = cv.erode(img, horizontal_structure)
            img = cv.dilate(img, horizontal_structure)

        height, width = img.shape[:2]
        staff_models = []
        for top, bottom in staff_line_areas:
            # Collect up to 5 locally-horizontal candidate columns spaced apart near left & right ends
            # so a curved tie/slur at the edge is rejected in favor of continuous staff lines.
            left_cands = []
            x = top[0]
            while x < width:
                group = self.detect_staff_line_group(page_index, img, x, top[1], bottom[1])
                if group and self._is_valid_staff_column(img, x, group):
                    left_cands.append((x, group))
                    if len(left_cands) >= 5:
                        break
                    x += 8
                else:
                    x += 1
            if not left_cands:
                for x in range(top[0], width, 1):
                    group = self.detect_staff_line_group(page_index, img, x, top[1], bottom[1])
                    if group:
                        left_cands.append((x, group))
                        break
            if not left_cands:
                print("couldnt find left group")
                staff_models.append(None)
                continue

            left_span = left_cands[0][1][4] - left_cands[0][1][0]
            if left_span == 0:
                staff_models.append(None)
                continue

            right_cands = []
            x = width - 1
            while x > top[0]:
                group = self.detect_staff_line_group(page_index, img, x, top[1], bottom[1])
                if group and 0.7 < abs((group[4] - group[0]) / left_span) < 1.3 and self._is_valid_staff_column(img, x, group):
                    right_cands.append((x, group))
                    if len(right_cands) >= 5:
                        break
                    x -= 8
                else:
                    x -= 1
            if not right_cands:
                for x in range(width - 1, top[0], -1):
                    group = self.detect_staff_line_group(page_index, img, x, top[1], bottom[1])
                    if group and 0.7 < abs((group[4] - group[0]) / left_span) < 1.3:
                        right_cands.append((x, group))
                        break
            if not right_cands:
                print("Unable to generate staff lines on page " + str(page_index))
                staff_models.append(None)
                continue

            # Pick the (left, right) pair maximizing minimum continuous ink coverage across all 5 lines
            best_pair = None
            best_score = -1.0
            for lx, lg in left_cands:
                for rx, rg in right_cands:
                    if rx <= lx + 20:
                        continue
                    covs = [self._line_ink_coverage(img, lx, rx, lg[k], rg[k], 50) for k in range(5)]
                    score = min(covs) + 0.25 * (sum(covs) / 5.0)
                    if score > best_score:
                        best_score = score
                        best_pair = (lx, lg, rx, rg)

            if best_pair is None:
                print("Unable to generate staff lines on page " + str(page_index))
                staff_models.append(None)
                continue

            lx, lg, rx, rg = best_pair
            slope = ((rg[0] + rg[4]) / 2.0 - (lg[0] + lg[4]) / 2.0) / float(rx - lx)
            spacing = ((lg[4] - lg[0]) + (rg[4] - rg[0])) / 8.0
            staff_models.append({
                "lx": lx, "lg": list(lg), "rx": rx, "rg": list(rg),
                "slope": slope, "spacing": spacing,
            })

        # Cross-staff angle consistency check: detect (and optionally re-fit) any staff whose angle is contrary to the page median
        valid_models = [m for m in staff_models if m is not None]
        if len(valid_models) >= 3:
            slopes = np.array([m["slope"] for m in valid_models], dtype=np.float64)
            med_slope = float(np.median(slopes))
            mad = float(np.median(np.abs(slopes - med_slope)))
            ang_med = math.degrees(math.atan(med_slope))

            for idx, m in enumerate(staff_models):
                if m is None:
                    continue
                span_x = float(m["rx"] - m["lx"])
                div_px = abs(m["slope"] - med_slope) * span_x
                ang_j = math.degrees(math.atan(m["slope"]))
                contrary_sign = (abs(ang_med) >= 0.25 and abs(ang_j) >= 0.25 and (ang_j * ang_med < 0))
                thresh_px = max(8.0, 0.75 * m["spacing"], 3.5 * mad * span_x)
                if div_px > thresh_px or contrary_sign:
                    if correct_staff_lines:
                        print(
                            f"Page {page_index}: Staff #{idx + 1} angle ({ang_j:+.2f} deg) is contrary to "
                            f"page median ({ang_med:+.2f} deg) — correcting with page angle"
                        )
                        s_med = m["spacing"]
                        lx, rx = m["lx"], m["rx"]
                        y0_mid = (m["lg"][0] + m["rg"][0]) / 2.0
                        y0_base = y0_mid - med_slope * (span_x / 2.0)
                        best_y0 = y0_base
                        best_sc = -1.0
                        search_r = int(round(s_med * 1.5))
                        for dy in range(-search_r, search_r + 1):
                            cy0 = y0_base + dy
                            if cy0 < 0 or cy0 + 4 * s_med >= height:
                                continue
                            covs = [
                                self._line_ink_coverage(img, lx, rx, cy0 + k * s_med, cy0 + med_slope * span_x + k * s_med, 60)
                                for k in range(5)
                            ]
                            sc = min(covs) + 0.25 * (sum(covs) / 5.0)
                            if sc > best_sc:
                                best_sc = sc
                                best_y0 = cy0
                        m["lg"] = [int(round(best_y0 + k * s_med)) for k in range(5)]
                        m["rg"] = [int(round(best_y0 + med_slope * span_x + k * s_med)) for k in range(5)]
                        m["slope"] = med_slope
                    else:
                        print(
                            f"Page {page_index}: Staff #{idx + 1} angle ({ang_j:+.2f} deg) is contrary to "
                            f"page median ({ang_med:+.2f} deg)"
                        )

        for m in staff_models:
            if m is None:
                continue
            for i in range(5):
                current_staff_lines.append(StaffLine([m["lx"], m["lg"][i]], [m["rx"], m["rg"][i]], width, height))

        mid_x = width / 2.0
        current_staff_lines.sort(key=lambda line: line.calculate_y(mid_x))
        self.staff_lines[page_index] = current_staff_lines

    def get_staff_lines_diagonal_by_traversing_vertical_line(self, page_index, check_num_clefs_and_staff_lines, treble_clef_margin, correct_staff_lines=False):
        self._get_staff_lines_from_binary(page_index, check_num_clefs_and_staff_lines, treble_clef_margin, use_horizontal_erode=False, correct_staff_lines=correct_staff_lines)

    def get_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(self, page_index, check_num_clefs_and_staff_lines, treble_clef_margin, correct_staff_lines=False):
        self._get_staff_lines_from_binary(page_index, check_num_clefs_and_staff_lines, treble_clef_margin, use_horizontal_erode=True, correct_staff_lines=correct_staff_lines)

    def add_staff_line(self, page_index, staff_line):
        if self.staff_lines[page_index] is None:
            self.staff_lines[page_index] = [staff_line]
        else:
            self.staff_lines[page_index].append(staff_line)
        self.sort_staff_lines(page_index)

    def sort_staff_lines(self, page_index):
        self.staff_lines[page_index].sort(key=lambda x: x.topleft[1])

    def find_closest_staff_line(self, page_index, point):
        min_distance = 10000000
        closest_line = None
        for staff_line in self.staff_lines[page_index]:
            distance = abs(staff_line.calculate_y(point[0]) - point[1])
            if distance < min_distance:
                min_distance = distance
                closest_line = staff_line
        if min_distance < 20:
            return closest_line
        return None
