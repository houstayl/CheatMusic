import os
from concurrent.futures import ProcessPoolExecutor
import cv2 as cv
import numpy as np


def _viterbi_track_page_worker(args):
    """Top-level worker for multi-core Viterbi staff curve tracking across pages."""
    page_index, bw, staff_entries, staff_line_error = args
    cv.setNumThreads(1)
    if bw is None or not staff_entries:
        return page_index, []
    h_img, w_img = bw.shape[:2]
    mid_x = w_img / 2.0
    first_lines = staff_entries[0][0]
    s0_page = abs(first_lines[4].calculate_y(mid_x) - first_lines[0].calculate_y(mid_x)) / 4.0
    bw_inv = (bw == 0).astype(np.uint8)
    v_size = max(3, int(round(s0_page * 0.45)))
    thick = cv.morphologyEx(bw_inv, cv.MORPH_OPEN, np.ones((v_size, 1), dtype=np.uint8))
    staff_ink_u8 = bw_inv & (1 - thick)

    tracker = StaffViterbiMixin()
    tracked_list = []
    for lines_in_staff, x_left, x_right in staff_entries:
        tracked = tracker._track_staff_curve_viterbi(
            staff_ink_u8, lines_in_staff, x_left, x_right, staff_line_error=staff_line_error
        )
        tracked_list.append(tracked)
    return page_index, tracked_list


class StaffViterbiMixin:
    """Viterbi curved-staff tracking and distorted-score note calculation."""

    def _track_staff_curve_viterbi(self, staff_ink_u8, lines_in_staff, x_left, x_right, staff_line_error=0):
        """
        Track a distorted/warped 5-line staff across [x_left, x_right] using a
        5-line comb matched filter + Viterbi dynamic programming + sub-pixel
        5-line weighted linear regression.

        Returns (xs, top_y_arr, spacing_arr) or None if staff spacing is invalid.
        """
        h_img, w_img = staff_ink_u8.shape[:2]
        mid_x = w_img / 2.0
        s0 = abs(lines_in_staff[4].calculate_y(mid_x) - lines_in_staff[0].calculate_y(mid_x)) / 4.0
        if s0 < 3.0:
            return None

        step = max(8, int(round(s0 * 0.75)))
        half_w = max(8, int(round(s0 * 0.9)))
        x_left = max(0, int(x_left))
        x_right = min(w_img - 1, int(x_right))
        if x_right <= x_left:
            return None

        xs = np.arange(x_left, x_right + 1, step, dtype=np.int32)
        if xs[-1] != x_right:
            xs = np.append(xs, x_right)
        T = len(xs)

        y_init = np.array([lines_in_staff[0].calculate_y(float(x)) for x in xs], dtype=np.float32)
        max_shift = max(12, int(round(s0 * 2.5)), int(staff_line_error))
        dys = np.arange(-max_shift, max_shift + 1, dtype=np.int32)
        D = len(dys)

        line_offsets = np.array([int(round(k * s0)) for k in range(5)], dtype=np.int32)
        inner_spaces = np.array([int(round((k + 0.5) * s0)) for k in range(4)], dtype=np.int32)
        outer_spaces = np.array([int(round(-0.5 * s0)), int(round(4.5 * s0))], dtype=np.int32)
        staff_span = int(line_offsets[-1])
        pad_top = max(2, int(-outer_spaces[0]) + 1)
        pad_bot = max(3, int(outer_spaces[1]) - staff_span + 2)

        scores = np.zeros((T, D), dtype=np.float32)
        profiles = [None] * T
        prof_y0s = np.zeros(T, dtype=np.int32)
        smooth_k = np.array([0.25, 0.5, 0.25], dtype=np.float32)
        prior_pen = 0.005 * np.abs(dys).astype(np.float32)

        for t in range(T):
            x = int(xs[t])
            x0 = max(0, x - half_w)
            x1 = min(w_img, x + half_w + 1)
            yc = int(round(float(y_init[t])))
            y_min = max(0, yc - max_shift - pad_top)
            y_max = min(h_img, yc + max_shift + staff_span + pad_bot)
            if y_max <= y_min or x1 <= x0:
                continue
            prof = staff_ink_u8[y_min:y_max, x0:x1].sum(axis=1, dtype=np.float32) * (1.0 / (x1 - x0))
            prof_s = np.convolve(prof, smooth_k, mode='same') if len(prof) >= 3 else prof
            profiles[t] = prof
            prof_y0s[t] = y_min

            L = len(prof_s)
            base_ys = (yc + dys) - y_min
            valid = (base_ys + outer_spaces[0] >= 0) & (base_ys + outer_spaces[1] < L)
            sc = np.zeros(D, dtype=np.float32)
            if np.any(valid):
                vb = base_ys[valid]
                line_sum = (
                    prof_s[vb + line_offsets[0]]
                    + prof_s[vb + line_offsets[1]]
                    + prof_s[vb + line_offsets[2]]
                    + prof_s[vb + line_offsets[3]]
                    + prof_s[vb + line_offsets[4]]
                )
                in_sum = (
                    prof_s[vb + inner_spaces[0]]
                    + prof_s[vb + inner_spaces[1]]
                    + prof_s[vb + inner_spaces[2]]
                    + prof_s[vb + inner_spaces[3]]
                )
                out_sum = prof_s[vb + outer_spaces[0]] + prof_s[vb + outer_spaces[1]]
                sc[valid] = line_sum - 0.6 * in_sum - 0.25 * out_sum
            sc -= prior_pen
            scores[t] = sc

        # Viterbi dynamic programming for globally smooth staff trajectory
        max_step_dy = 3
        trans_pen = 0.15
        dp = np.full((T, D), -1e9, dtype=np.float32)
        back = np.zeros((T, D), dtype=np.int32)
        dp[0] = scores[0]
        offsets = np.arange(-max_step_dy, max_step_dy + 1, dtype=np.int32)
        penalties = trans_pen * (offsets.astype(np.float32) ** 2)
        idx_all = np.arange(D, dtype=np.int32)

        for t in range(1, T):
            prev = dp[t - 1]
            best_val = np.full(D, -1e9, dtype=np.float32)
            best_idx = np.zeros(D, dtype=np.int32)
            for off, pen in zip(offsets, penalties):
                off_i = int(off)
                if off_i >= 0:
                    cand = prev[:D - off_i] - pen
                    mask = cand > best_val[off_i:]
                    best_val[off_i:] = np.where(mask, cand, best_val[off_i:])
                    best_idx[off_i:] = np.where(mask, idx_all[:D - off_i], best_idx[off_i:])
                else:
                    k = -off_i
                    cand = prev[k:] - pen
                    mask = cand > best_val[:D - k]
                    best_val[:D - k] = np.where(mask, cand, best_val[:D - k])
                    best_idx[:D - k] = np.where(mask, idx_all[k:], best_idx[:D - k])
            dp[t] = scores[t] + best_val
            back[t] = best_idx

        path_d = np.zeros(T, dtype=np.int32)
        path_d[T - 1] = int(np.argmax(dp[T - 1]))
        for t in range(T - 2, -1, -1):
            path_d[t] = back[t + 1, path_d[t + 1]]

        # Sub-pixel 5-line weighted linear regression along the tracked trajectory
        raw_top = y_init + dys[path_d]
        top_y_arr = raw_top.copy()
        spacing_arr = np.full(T, s0, dtype=np.float32)
        weights = np.zeros(T, dtype=np.float32)
        r_win = max(2, int(round(s0 * 0.28)))

        for t in range(T):
            prof = profiles[t]
            if prof is None:
                continue
            y_min = int(prof_y0s[t])
            L = len(prof)
            ks = []
            ys_obs = []
            ws_obs = []
            for k in range(5):
                c = int(round(float(raw_top[t]) + k * s0)) - y_min
                lo = max(0, c - r_win)
                hi = min(L, c + r_win + 1)
                if hi <= lo:
                    continue
                seg = prof[lo:hi]
                s_sum = float(seg.sum())
                if s_sum > 0.15:
                    idxs = np.arange(lo, hi, dtype=np.float32) + y_min
                    ks.append(float(k))
                    ys_obs.append(float((idxs * seg).sum() / s_sum))
                    ws_obs.append(s_sum)
            if len(ks) >= 3:
                ks_a = np.array(ks, dtype=np.float64)
                ys_a = np.array(ys_obs, dtype=np.float64)
                ws_a = np.array(ws_obs, dtype=np.float64)
                W = ws_a.sum()
                km = (ws_a * ks_a).sum() / W
                ym = (ws_a * ys_a).sum() / W
                denom = (ws_a * (ks_a - km) ** 2).sum()
                if denom > 1e-6:
                    slope = (ws_a * (ks_a - km) * (ys_a - ym)).sum() / denom
                    if abs(slope - s0) <= max(1.5, 0.15 * s0):
                        top_y_arr[t] = ym - slope * km
                        spacing_arr[t] = slope
                        weights[t] = float(W)

        good = weights > 0
        if np.any(good):
            med_s = float(np.median(spacing_arr[good]))
            spacing_arr = np.where(good, 0.5 * spacing_arr + 0.5 * med_s, med_s)
            top_y_interp = np.interp(xs, xs[good], top_y_arr[good])
            top_y_arr = np.where(good, top_y_arr, top_y_interp)
            if T >= 3:
                top_y_arr = np.convolve(
                    np.pad(top_y_arr, 1, mode='edge'),
                    np.array([0.2, 0.6, 0.2], dtype=np.float32),
                    mode='valid'
                )
        else:
            spacing_arr[:] = s0

        return xs, top_y_arr, spacing_arr

    def calculate_notes_for_distorted_staff_lines_viterbi(self, page_index, staff_line_error=0, overwrite=True):
        """
        Calculate note letters across all regions on page_index for distorted/warped
        scans by tracking each 5-line staff across its full width using a 5-line comb
        filter + Viterbi DP + sub-pixel 5-line regression.
        """
        if not self.is_list_iterable(self.regions[page_index]) or not self.is_list_iterable(self.staff_lines[page_index]):
            return 0
        bw = self.bw_images[page_index]
        if bw is None:
            return 0
        h_img, w_img = bw.shape[:2]
        mid_x = w_img / 2.0

        # Group regions by their 5 staff lines so each staff is tracked end-to-end
        staff_groups = {}
        for region in self.regions[page_index]:
            lines_in_region = tuple(
                line for line in self.staff_lines[page_index]
                if region.topleft[1] < line.calculate_y(mid_x) < region.bottomright[1]
            )
            if len(lines_in_region) != 5:
                continue
            key = tuple(id(l) for l in lines_in_region)
            if key not in staff_groups:
                staff_groups[key] = [lines_in_region, []]
            staff_groups[key][1].append(region)

        if not staff_groups:
            return 0

        # Compute thin-ink staff map once per page (removes noteheads/thick vertical blobs)
        first_lines = next(iter(staff_groups.values()))[0]
        s0_page = abs(first_lines[4].calculate_y(mid_x) - first_lines[0].calculate_y(mid_x)) / 4.0
        bw_inv = (bw == 0).astype(np.uint8)
        v_size = max(3, int(round(s0_page * 0.45)))
        thick = cv.morphologyEx(bw_inv, cv.MORPH_OPEN, np.ones((v_size, 1), dtype=np.uint8))
        staff_ink_u8 = bw_inv & (1 - thick)

        assigned = 0
        tracked_curves = []
        letters = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
        for lines_in_staff, regs in staff_groups.values():
            x_left = min(r.topleft[0] for r in regs)
            x_right = max(r.bottomright[0] for r in regs)
            tracked = self._track_staff_curve_viterbi(staff_ink_u8, lines_in_staff, x_left, x_right, staff_line_error=staff_line_error)
            if tracked is None:
                continue
            xs, top_y_arr, spacing_arr = tracked
            tracked_curves.append((xs, top_y_arr, spacing_arr))
            for region in regs:
                if not region.notes:
                    continue
                base_idx = self._get_clef_start_letter_index(region.clef)
                for note in region.notes:
                    nx, ny = note.center
                    top_y = float(np.interp(nx, xs, top_y_arr))
                    half_spacing = float(np.interp(nx, xs, spacing_arr)) / 2.0
                    if half_spacing <= 0:
                        continue
                    distance = ny - top_y
                    note_shift = round(distance / half_spacing)
                    is_on_line = (note_shift % 2 == 0)
                    if note.is_on_line is not None and is_on_line != note.is_on_line:
                        if distance / half_spacing > note_shift:
                            note_shift += 1
                        else:
                            note_shift -= 1
                    letter = letters[(base_idx - note_shift) % 7]
                    if note.letter == "":
                        note.letter = letter
                        assigned += 1
                    elif note.letter.islower() and overwrite:
                        note.letter = letter
                        assigned += 1
        self._ensure_caches()
        self._morph_cache[(page_index, "viterbi_curves", int(staff_line_error))] = tracked_curves
        return assigned

    def calculate_notes_for_distorted_staff_lines_viterbi_batch(self, page_indices, staff_line_error=0, overwrite=True):
        """
        Multi-core parallel Viterbi curved-staff note calculation across multiple pages.
        Uses ProcessPoolExecutor to bypass the Python GIL for the heavy curve-tracking DP,
        then assigns note letters and populates the visual curve cache for every page.
        Returns a list of (page_index, assigned_count) in the same order as page_indices.
        """
        pages = list(page_indices)
        if not pages:
            return []
        if len(pages) == 1:
            p = pages[0]
            return [(p, self.calculate_notes_for_distorted_staff_lines_viterbi(p, staff_line_error=staff_line_error, overwrite=overwrite))]

        page_staff_groups = {}
        tasks = []
        for p in pages:
            if not self.is_list_iterable(self.regions[p]) or not self.is_list_iterable(self.staff_lines[p]):
                continue
            bw = self.bw_images[p]
            if bw is None:
                continue
            h_img, w_img = bw.shape[:2]
            mid_x = w_img / 2.0
            staff_groups = {}
            for region in self.regions[p]:
                lines_in_region = tuple(
                    line for line in self.staff_lines[p]
                    if region.topleft[1] < line.calculate_y(mid_x) < region.bottomright[1]
                )
                if len(lines_in_region) != 5:
                    continue
                key = tuple(id(l) for l in lines_in_region)
                if key not in staff_groups:
                    staff_groups[key] = [lines_in_region, []]
                staff_groups[key][1].append(region)
            if not staff_groups:
                continue
            ordered_groups = list(staff_groups.values())
            page_staff_groups[p] = ordered_groups
            staff_entries = [
                (lines_in_staff, min(r.topleft[0] for r in regs), max(r.bottomright[0] for r in regs))
                for lines_in_staff, regs in ordered_groups
            ]
            tasks.append((p, bw, staff_entries, staff_line_error))

        tracked_by_page = {}
        if len(tasks) >= 2:
            workers = min(len(tasks), max(2, (os.cpu_count() or 4)))
            try:
                with ProcessPoolExecutor(max_workers=workers) as executor:
                    for p, tracked_list in executor.map(_viterbi_track_page_worker, tasks):
                        tracked_by_page[p] = tracked_list
            except Exception as e:
                print(f"Viterbi process pool unavailable ({e}); falling back to sequential")
                for t in tasks:
                    p, tracked_list = _viterbi_track_page_worker(t)
                    tracked_by_page[p] = tracked_list
        else:
            for t in tasks:
                p, tracked_list = _viterbi_track_page_worker(t)
                tracked_by_page[p] = tracked_list

        self._ensure_caches()
        letters = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
        results = []
        for p in pages:
            ordered_groups = page_staff_groups.get(p)
            tracked_list = tracked_by_page.get(p)
            if not ordered_groups or not tracked_list:
                results.append((p, 0))
                continue
            assigned = 0
            tracked_curves = []
            for (_lines_in_staff, regs), tracked in zip(ordered_groups, tracked_list):
                if tracked is None:
                    continue
                xs, top_y_arr, spacing_arr = tracked
                tracked_curves.append((xs, top_y_arr, spacing_arr))
                for region in regs:
                    if not region.notes:
                        continue
                    base_idx = self._get_clef_start_letter_index(region.clef)
                    for note in region.notes:
                        nx, ny = note.center
                        top_y = float(np.interp(nx, xs, top_y_arr))
                        half_spacing = float(np.interp(nx, xs, spacing_arr)) / 2.0
                        if half_spacing <= 0:
                            continue
                        distance = ny - top_y
                        note_shift = round(distance / half_spacing)
                        is_on_line = (note_shift % 2 == 0)
                        if note.is_on_line is not None and is_on_line != note.is_on_line:
                            if distance / half_spacing > note_shift:
                                note_shift += 1
                            else:
                                note_shift -= 1
                        letter = letters[(base_idx - note_shift) % 7]
                        if note.letter == "":
                            note.letter = letter
                            assigned += 1
                        elif note.letter.islower() and overwrite:
                            note.letter = letter
                            assigned += 1
            self._morph_cache[(p, "viterbi_curves", int(staff_line_error))] = tracked_curves
            results.append((p, assigned))
        return results

    def compute_viterbi_staff_curves(self, page_index, staff_line_error=0):
        """
        Compute and cache Viterbi tracked curves (xs, top_y_arr, spacing_arr)
        for every 5-line staff on page_index (for visual overlay inspection).
        """
        self._ensure_caches()
        cache_key = (page_index, "viterbi_curves", int(staff_line_error))
        cached = self._morph_cache.get(cache_key)
        if cached is not None:
            return cached

        if not self.is_list_iterable(self.staff_lines[page_index]):
            return []
        bw = self.bw_images[page_index]
        if bw is None:
            return []
        h_img, w_img = bw.shape[:2]
        mid_x = w_img / 2.0

        # Build list of (5_lines, x_left, x_right) using regions if present, else 5-line chunks
        staff_entries = []
        if self.is_list_iterable(self.regions[page_index]):
            grouped = {}
            for region in self.regions[page_index]:
                lines_in_region = tuple(
                    line for line in self.staff_lines[page_index]
                    if region.topleft[1] < line.calculate_y(mid_x) < region.bottomright[1]
                )
                if len(lines_in_region) != 5:
                    continue
                key = tuple(id(l) for l in lines_in_region)
                if key not in grouped:
                    grouped[key] = [lines_in_region, region.topleft[0], region.bottomright[0]]
                else:
                    grouped[key][1] = min(grouped[key][1], region.topleft[0])
                    grouped[key][2] = max(grouped[key][2], region.bottomright[0])
            staff_entries = list(grouped.values())
        if not staff_entries:
            sl = self.staff_lines[page_index]
            for idx in range(0, len(sl) - 4, 5):
                grp = tuple(sl[idx:idx + 5])
                xl = min(l.topleft[0] for l in grp)
                xr = max(l.bottomright[0] for l in grp)
                staff_entries.append((grp, xl, xr))
        if not staff_entries:
            return []

        first_lines = staff_entries[0][0]
        s0_page = abs(first_lines[4].calculate_y(mid_x) - first_lines[0].calculate_y(mid_x)) / 4.0
        bw_inv = (bw == 0).astype(np.uint8)
        v_size = max(3, int(round(s0_page * 0.45)))
        thick = cv.morphologyEx(bw_inv, cv.MORPH_OPEN, np.ones((v_size, 1), dtype=np.uint8))
        staff_ink_u8 = bw_inv & (1 - thick)

        curves = []
        for lines_in_staff, x_left, x_right in staff_entries:
            tracked = self._track_staff_curve_viterbi(
                staff_ink_u8, lines_in_staff, x_left, x_right, staff_line_error=staff_line_error
            )
            if tracked is not None:
                curves.append(tracked)
        self._morph_cache[cache_key] = curves
        return curves

    def draw_viterbi_staff_curves_without_writing(self, page_index, img, staff_line_error=0):
        """Draw only the top (line 0) and bottom (line 4) Viterbi-tracked staff curves."""
        curves = self.compute_viterbi_staff_curves(page_index, staff_line_error=staff_line_error)
        if not curves:
            return
        h_img, w_img = img.shape[:2]
        for xs, top_y_arr, spacing_arr in curves:
            if len(xs) < 2:
                continue
            xs_i = np.clip(np.round(xs), 0, w_img - 1).astype(np.int32)
            y_top = np.clip(np.round(top_y_arr), 0, h_img - 1).astype(np.int32)
            y_bot = np.clip(np.round(top_y_arr + 4.0 * spacing_arr), 0, h_img - 1).astype(np.int32)
            pts_top = np.column_stack([xs_i, y_top]).reshape((-1, 1, 2))
            pts_bot = np.column_stack([xs_i, y_bot]).reshape((-1, 1, 2))
            cv.polylines(img, [pts_top, pts_bot], False, (255, 0, 255), 2, lineType=cv.LINE_AA)
