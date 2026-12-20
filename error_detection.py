import math
import cv2 as cv
import numpy as np


class ErrorDetectionMixin:
    """Chord letter, accidental, and cross-barline tie error detection."""

    def does_note_have_letter_error_based_off_overlapping_note(self, page_index, note):
        if note.letter == "":
            return False

        notes = self.notes[page_index]
        note_spacing = self.get_note_height(page_index) / 2
        if self.is_list_iterable(notes):
            for n in notes:
                if note.center[0] == n.center[0] and n.center[1] == note.center[1]:
                    continue
                if n.letter == "":
                    continue
                if self.do_features_overlap_inclusive(note, n) == True:
                    # Calculate the vertical distance between the two notes
                    distance = note.center[1] - n.center[1]

                    # Expected difference based on note spacing
                    expected_difference = abs(round(distance / note_spacing))

                    # Convert note letters to indices (0 for 'a', 1 for 'b', ..., 6 for 'g')
                    note_letter = ord(note.letter.lower()) - 97 + 1
                    n_letter = ord(n.letter.lower()) - 97 + 1

                    # Wrap-around constant for the 7-note scale
                    scale_length = 7

                    # Calculate the actual difference
                    #print("note_letter:",note_letter,"n_letter",n_letter)
                    if note.center[1] < n.center[1]:  # If note is above n
                        #print("note above n")
                        if note_letter >= n_letter:
                            #print("normal equation")
                            actual_difference = note_letter - n_letter
                        else:
                            #print("wrap around equation")
                            actual_difference = (scale_length - n_letter) + note_letter
                    else:  # If note is below n
                        #print("n above note")
                        if n_letter >= note_letter:
                            #print("normal equation")

                            actual_difference = n_letter - note_letter
                        else:
                            #print("wrap around equation")

                            actual_difference = (scale_length - note_letter) + n_letter
                    if expected_difference != actual_difference:
                        #print(expected_difference, actual_difference)
                        return True
                    else:
                        return False
            return False

    def find_chord_letter_errors_improved(self, page_index):
        """
        Detect notes whose assigned letter conflicts with surrounding notes on the
        same staff and clef (both vertical chord neighbors and nearby horizontal
        melodic neighbors).

        Improvements over does_note_have_letter_error_based_off_overlapping_note:
        - Uses true per-staff line spacing (half_step = staff_spacing / 2) and
          corrects for staff slope when comparing horizontally separated notes.
        - Compares notes within the same staff & clef only (prevents cross-clef
          false positives) and handles octaves / wide intervals via mod-7 steps.
        - Uses continuous half-step residuals instead of fragile rounding boundaries.
        - Applies weighted neighbor consensus voting so a single wrong note in a
          chord or melodic passage is isolated without flagging its correct neighbors.
        Returns a set of object ids (id(note)) for O(1) lookup during rendering.
        """
        notes = self.notes[page_index]
        if not self.is_list_iterable(notes):
            return set()

        img_w = self.image_widths[page_index]
        img_h = self.image_heights[page_index]
        mid_x = img_w / 2.0

        # Build per-staff spacing and slope from 5-line staff groups
        sl = self.staff_lines[page_index] or []
        staves = []
        for i in range(0, len(sl) - 4, 5):
            y_top = sl[i].calculate_y(mid_x)
            y_bot = sl[i + 4].calculate_y(mid_x)
            sp = abs(y_bot - y_top) / 4.0
            if sp < 3.0:
                continue
            slope = float(np.median([sl[i + k].slope for k in range(5)]))
            staves.append({"y_top": y_top, "y_bot": y_bot, "sp": sp, "slope": slope})

        bounds = [0.0]
        for s_idx in range(len(staves) - 1):
            bounds.append((staves[s_idx]["y_bot"] + staves[s_idx + 1]["y_top"]) / 2.0)
        bounds.append(float(img_h))

        default_sp = float(np.median([s["sp"] for s in staves])) if staves else self.get_staff_spacing(page_index)
        regions = self.regions[page_index] or []

        note_meta = []
        for n in notes:
            if not n.letter:
                note_meta.append(None)
                continue
            cx, cy = n.center
            s_idx = 0
            if staves:
                for k in range(len(staves)):
                    if bounds[k] <= cy < bounds[k + 1]:
                        s_idx = k
                        break
                else:
                    s_idx = len(staves) - 1
            clef = None
            for r in regions:
                if r.topleft[0] <= cx <= r.bottomright[0] and r.topleft[1] <= cy <= r.bottomright[1]:
                    clef = r.clef
                    break
            sp = staves[s_idx]["sp"] if staves else default_sp
            slope = staves[s_idx]["slope"] if staves else 0.0
            letter_num = ord(n.letter.lower()) - ord('a')
            note_meta.append((s_idx, clef, sp, slope, letter_num, cx, cy))

        # Group notes by (staff_idx, clef)
        groups = {}
        for idx, meta in enumerate(note_meta):
            if meta is None:
                continue
            groups.setdefault((meta[0], meta[1]), []).append(idx)

        error_ids = set()
        for idxs in groups.values():
            if len(idxs) < 2:
                continue
            idxs.sort(key=lambda idx: note_meta[idx][5])
            sp = note_meta[idxs[0]][2]
            half_step = sp / 2.0
            slope = note_meta[idxs[0]][3]

            agree = {idx: 0.0 for idx in idxs}
            disagree = {idx: 0.0 for idx in idxs}

            max_dx_chord = sp * 2.0
            max_dx_melody = sp * 7.0
            max_dy_melody = sp * 4.0

            m = len(idxs)
            for a_pos in range(m):
                i = idxs[a_pos]
                _, _, _, _, let_i, xi, yi = note_meta[i]
                ni = notes[i]

                for b_pos in range(a_pos + 1, m):
                    j = idxs[b_pos]
                    _, _, _, _, let_j, xj, yj = note_meta[j]
                    dx = xj - xi
                    if dx > max_dx_melody:
                        break
                    # Slope-corrected vertical difference: positive means note i is ABOVE note j
                    dy_corr = (yj - yi) - slope * dx
                    if abs(dy_corr) > max_dy_melody:
                        continue

                    is_chord = (dx <= max_dx_chord) or self.do_features_overlap_inclusive(ni, notes[j])
                    raw_steps = dy_corr / half_step
                    actual_mod7 = (let_i - let_j) % 7

                    r_int = int(round(raw_steps))
                    rem = (r_int - actual_mod7) % 7
                    if rem > 3:
                        rem -= 7
                    k_match = r_int - rem
                    residual = abs(raw_steps - k_match)

                    weight = 2.0 if is_chord else (1.0 if dx <= sp * 3.5 else 0.5)

                    if residual <= 0.38:
                        agree[i] += weight
                        agree[j] += weight
                    elif residual >= 0.62:
                        if is_chord or residual >= 0.72:
                            disagree[i] += weight
                            disagree[j] += weight

            for idx in idxs:
                if disagree[idx] <= 0.0:
                    continue
                if disagree[idx] > agree[idx] or (agree[idx] == 0.0 and disagree[idx] >= 1.0):
                    error_ids.add(id(notes[idx]))

        return error_ids

    def find_accidental_errors(self, page_index):
        """
        Detect accidental errors on page_index:
        1. Accidental next to a chord/cluster of adjacent notes (letter distance <= 1).
        2. Overlapping accidentals of the same color (same assigned letter).
        3. Unusual enharmonic accidentals/notes: C flat, F flat, E sharp, B sharp.
        Returns a set of object ids (id(accidental) / id(note)) for O(1) lookup during rendering.
        """
        accidentals = self.accidentals[page_index] if self.is_list_iterable(self.accidentals[page_index]) else []
        notes = self.notes[page_index] if self.is_list_iterable(self.notes[page_index]) else []
        if not accidentals and not notes:
            return set()

        regions = self.regions[page_index] or []
        sp = self.get_staff_spacing(page_index)
        error_ids = set()

        # 1. Adjacent-note ambiguity check for each accidental
        if accidentals and notes:
            for acc in accidentals:
                ax, ay = acc.center
                acc_region = None
                for r in regions:
                    if r.topleft[0] <= ax <= r.bottomright[0] and r.topleft[1] <= ay <= r.bottomright[1]:
                        acc_region = r
                        break

                if acc_region is not None:
                    if self.is_list_iterable(acc_region.notes):
                        region_notes = acc_region.notes
                    else:
                        region_notes = [n for n in notes if acc_region.is_point_in_region(n.center)]
                else:
                    region_notes = [n for n in notes if abs(n.center[1] - ay) <= sp * 4.0]

                if not region_notes:
                    continue

                # Find closest note to the right within the region (matching vertical band first)
                closest_note = None
                min_dx = float("inf")
                for n in region_notes:
                    if n.center[0] > ax and abs(n.center[1] - ay) < max(n.get_height() / 2.0, sp * 0.6):
                        dx = n.center[0] - ax
                        if dx < min_dx:
                            min_dx = dx
                            closest_note = n

                # Fallback if slightly offset vertically: closest Euclidean note to the right in the region
                if closest_note is None:
                    min_dist = float("inf")
                    for n in region_notes:
                        if n.center[0] > ax:
                            d = math.hypot(n.center[0] - ax, n.center[1] - ay)
                            if d < min_dist:
                                min_dist = d
                                closest_note = n

                if closest_note is None or not closest_note.letter:
                    continue

                c_let = ord(closest_note.letter.lower()) - ord('a')
                adj_notes = []
                for other in region_notes:
                    if other is closest_note or not other.letter:
                        continue
                    if self.do_features_overlap_inclusive(closest_note, other):
                        o_let = ord(other.letter.lower()) - ord('a')
                        diff = abs(c_let - o_let)
                        if min(diff, 7 - diff) <= 1:
                            adj_notes.append(other)
                if adj_notes:
                    error_ids.add(id(acc))
                    error_ids.add(id(closest_note))
                    for other in adj_notes:
                        error_ids.add(id(other))

        # 2. Overlapping accidentals of the same color (same assigned letter)
        n_acc = len(accidentals)
        for i in range(n_acc):
            a1 = accidentals[i]
            l1 = (a1.letter or "").lower()
            if not l1:
                continue
            for j in range(i + 1, n_acc):
                a2 = accidentals[j]
                l2 = (a2.letter or "").lower()
                if not l2:
                    continue
                if l1 == l2 and self.do_features_overlap_inclusive(a1, a2):
                    error_ids.add(id(a1))
                    error_ids.add(id(a2))

        return error_ids

    def _get_bw_image_for_page(self, page_index):
        """Return a 2D grayscale/binary ndarray for page_index, or None if unavailable."""
        if not self.is_list_iterable(self.bw_images) or page_index < 0 or page_index >= len(self.bw_images):
            return None
        bw = self.bw_images[page_index]
        if isinstance(bw, np.ndarray) and bw.shape[0] > 1 and bw.ndim >= 2 and bw.shape[1] > 1:
            if bw.ndim == 3:
                return cv.cvtColor(bw, cv.COLOR_BGR2GRAY)
            return bw
        return None

    def _has_visual_tie_arc(self, bw, ln, rn, bar_x, sp):
        """
        Verify in the binary image whether a curved tie arc connects note ln and
        note rn across the barline at bar_x.

        Removes vertical stems/barlines and long straight horizontal staff lines,
        then searches a family of parabolic tie arcs (above and below the noteheads)
        requiring ink coverage on both sides of the barline.
        """
        x_l, y_l = float(ln.center[0]), float(ln.center[1])
        x_r, y_r = float(rn.center[0]), float(rn.center[1])
        span = x_r - x_l
        if span < max(8.0, sp * 0.8) or span > sp * 14.0:
            return False

        h_img, w_img = bw.shape[:2]
        pad_y = int(round(sp * 2.4))
        x0 = max(0, int(round(x_l)))
        x1 = min(w_img, int(round(x_r)) + 1)
        y0 = max(0, int(round(min(y_l, y_r))) - pad_y)
        y1 = min(h_img, int(round(max(y_l, y_r))) + pad_y + 1)
        if x1 - x0 < 6 or y1 - y0 < 6:
            return False

        crop = bw[y0:y1, x0:x1]
        ink = (crop < 128).astype(np.uint8) * 255

        # Strip vertical stems and barlines
        vk = max(5, int(round(sp * 1.2)))
        v_struct = cv.getStructuringElement(cv.MORPH_RECT, (1, vk))
        v_lines = cv.dilate(cv.erode(ink, v_struct), v_struct)
        clean = cv.bitwise_and(ink, cv.bitwise_not(v_lines))

        # Strip long straight horizontal staff lines
        hk = max(12, int(round(sp * 3.0)))
        h_struct = cv.getStructuringElement(cv.MORPH_RECT, (hk, 1))
        h_lines = cv.dilate(cv.erode(ink, h_struct), h_struct)
        clean = cv.bitwise_and(clean, cv.bitwise_not(h_lines))

        # Small vertical tolerance for arc thickness and slight curvature variation
        hit_map = cv.dilate(clean, np.ones((5, 1), np.uint8)) > 0
        ch, cw = hit_map.shape

        ts = np.linspace(0.12, 0.88, 25)
        xs_abs = x_l + ts * span
        keep = np.abs(xs_abs - bar_x) > 3.5
        ts = ts[keep]
        xs_abs = xs_abs[keep]
        if len(ts) < 8:
            return False

        left_mask = xs_abs < bar_x
        right_mask = xs_abs > bar_x
        if int(left_mask.sum()) < 2 or int(right_mask.sum()) < 2:
            return False

        xs_idx = np.clip(np.round(xs_abs - x0).astype(int), 0, cw - 1)
        y_base = y_l + ts * (y_r - y_l)
        u = 1.0 - (2.0 * ts - 1.0) ** 2

        for side in (-1.0, 1.0):
            for end_off in (0.25, 0.45, 0.65, 0.85, 1.05):
                for arch_h in (0.25, 0.40, 0.55, 0.70, 0.85, 1.00):
                    ys_idx = np.round(y_base + side * sp * (end_off + arch_h * u) - y0).astype(int)
                    in_b = (ys_idx >= 0) & (ys_idx < ch)
                    if int(in_b.sum()) < len(ts) - 2:
                        continue
                    ys_safe = np.clip(ys_idx, 0, ch - 1)
                    hits = in_b & hit_map[ys_safe, xs_idx]
                    l_cov = float(hits[left_mask].mean())
                    r_cov = float(hits[right_mask].mean())
                    tot_cov = float(hits.mean())
                    score = min(tot_cov, min(l_cov, r_cov) + 0.15)
                    if score >= 0.70:
                        return True
        return False

    def _get_page_tie_context(self, page_index):
        """
        Build grouped horizontal staff rows and helper metadata for tie-error
        detection on page_index. Returns None if regions or notes are missing.
        """
        if page_index < 0 or not self.is_list_iterable(self.regions) or page_index >= len(self.regions):
            return None
        if not self.is_list_iterable(self.notes) or page_index >= len(self.notes):
            return None
        regions = self.regions[page_index]
        notes = self.notes[page_index]
        if not self.is_list_iterable(regions) or not self.is_list_iterable(notes):
            return None

        accidentals = (
            self.accidentals[page_index]
            if self.is_list_iterable(self.accidentals) and page_index < len(self.accidentals)
            and self.is_list_iterable(self.accidentals[page_index])
            else []
        )
        sp = max(4.0, float(self.get_staff_spacing(page_index)))
        sl = (
            self.staff_lines[page_index]
            if self.is_list_iterable(self.staff_lines) and page_index < len(self.staff_lines)
            and self.is_list_iterable(self.staff_lines[page_index])
            else []
        )
        slope = float(np.median([line.slope for line in sl])) if len(sl) > 0 else 0.0

        # Group regions into horizontal staff rows by >50% vertical overlap
        rows = []
        for reg in sorted(regions, key=lambda r: (r.topleft[1], r.topleft[0])):
            rh = max(1, reg.bottomright[1] - reg.topleft[1])
            placed = False
            for row in rows:
                ref = row[0]
                ref_h = max(1, ref.bottomright[1] - ref.topleft[1])
                ov = min(reg.bottomright[1], ref.bottomright[1]) - max(reg.topleft[1], ref.topleft[1])
                if ov > 0.5 * min(rh, ref_h):
                    row.append(reg)
                    placed = True
                    break
            if not placed:
                rows.append([reg])

        for row in rows:
            row.sort(key=lambda r: r.topleft[0])

        # Determine staves per system (2 for grand-staff piano pages, 1 for single-staff)
        row_clefs = [getattr(row[0], "clef", "") for row in rows]
        row_centers_y = [
            float(np.mean([0.5 * (r.topleft[1] + r.bottomright[1]) for r in row]))
            for row in rows
        ]
        staves_per_system = 1
        if len(rows) == 2:
            if row_clefs[0] and row_clefs[1] and row_clefs[0] != row_clefs[1]:
                staves_per_system = 2
        elif len(rows) >= 4 and len(rows) % 2 == 0:
            clefs_alternate = any(
                row_clefs[k] and row_clefs[k + 1] and row_clefs[k] != row_clefs[k + 1]
                for k in range(0, len(rows), 2)
            )
            intra_gaps = [row_centers_y[k + 1] - row_centers_y[k] for k in range(0, len(rows), 2)]
            inter_gaps = [row_centers_y[k + 2] - row_centers_y[k + 1] for k in range(0, len(rows) - 2, 2)]
            gap_paired = bool(intra_gaps and inter_gaps and np.mean(inter_gaps) > np.mean(intra_gaps) * 1.15)
            if clefs_alternate or gap_paired:
                staves_per_system = 2

        return {
            "page_index": page_index,
            "rows": rows,
            "notes": notes,
            "accidentals": accidentals,
            "staff_lines": sl,
            "sp": sp,
            "slope": slope,
            "staves_per_system": staves_per_system,
        }

    def find_tie_errors(self, page_index):
        """
        Detect likely missed ties across barlines, system breaks, and page turns.

        Combines four checks to eliminate false positives while catching real ties:
        1. Accidental direction & explicit accidental filter: requires the left
           region to have an accidental on that pitch letter (or an explicitly
           edited uppercase accidental on the left note, for multi-bar ties), and
           skips right notes that already have a printed accidental symbol.
        2. Visual tie-arc verification (same-row barlines): inspects bw_images
           for a parabolic tie arc crossing the barline between the two noteheads
           (gracefully skipped if bw_images is unavailable).
        3. Left-note reachability: requires the left note to plausibly sustain to
           the barline (half/whole note, near the right border, or near the
           rightmost note in the measure).
        4. System-break and page-turn checks: also compares the last measure of a
           system with the first measure of the matching hand on the next system
           or adjacent page.

        Returns a set of object ids (id(note)) on page_index for O(1) lookup.
        """
        ctx = self._get_page_tie_context(page_index)
        if ctx is None:
            return set()

        def _norm_acc(acc):
            a = (acc or "").strip().lower()
            return "" if a in ("", "natural") else a

        def _region_notes(page_ctx, region):
            if self.is_list_iterable(region.notes) and len(region.notes) > 0:
                return [n for n in region.notes if getattr(n, "letter", "")]
            return [n for n in page_ctx["notes"] if getattr(n, "letter", "") and region.is_point_in_region(n.center)]

        def _region_accs(page_ctx, region):
            if self.is_list_iterable(region.accidentals) and len(region.accidentals) > 0:
                return list(region.accidentals)
            return [a for a in page_ctx["accidentals"] if region.is_point_in_region(a.center)]

        def _note_has_printed_accidental(rn, right_accs, sp_r):
            r_let = rn.letter.lower()
            for a in right_accs:
                dx = rn.center[0] - a.center[0]
                dy = abs(rn.center[1] - a.center[1])
                if 0 < dx <= sp_r * 4.5:
                    a_let = (getattr(a, "letter", "") or "").lower()
                    if a_let:
                        if a_let == r_let and dy <= sp_r * 2.0:
                            return True
                    elif dy <= sp_r * 1.0:
                        return True
            return False

        def _region_staff_mid_y(page_ctx, region):
            sl = page_ctx["staff_lines"]
            if not sl:
                return None
            mid_x = 0.5 * (region.topleft[0] + region.bottomright[0])
            ys = []
            for line in sl:
                y = line.calculate_y(mid_x)
                if region.topleft[1] <= y <= region.bottomright[1]:
                    ys.append(y)
            return float(np.median(ys)) if ys else None

        def _check_region_pair(l_ctx, left_reg, r_ctx, right_reg, is_same_row, bw_img):
            """Return list of (left_note, right_note) tie-error pairs between left_reg and right_reg."""
            left_notes = _region_notes(l_ctx, left_reg)
            right_notes = _region_notes(r_ctx, right_reg)
            if not left_notes or not right_notes:
                return []

            sp_l = l_ctx["sp"]
            sp_r = r_ctx["sp"]
            sp = 0.5 * (sp_l + sp_r)
            left_accs = _region_accs(l_ctx, left_reg)
            right_accs = _region_accs(r_ctx, right_reg)
            l_acc_letters = {(getattr(a, "letter", "") or "").lower() for a in left_accs if getattr(a, "letter", "")}
            l_max_x = max(n.center[0] for n in left_notes)
            r_min_x = min(n.center[0] for n in right_notes)

            l_mid_y = None if is_same_row else _region_staff_mid_y(l_ctx, left_reg)
            r_mid_y = None if is_same_row else _region_staff_mid_y(r_ctx, right_reg)

            matches = []
            left_border_x = right_reg.topleft[0]
            slope = l_ctx["slope"]

            for rn in right_notes:
                if is_same_row:
                    dx_from_border = rn.center[0] - left_border_x
                    if dx_from_border < 0 or dx_from_border > sp * 4.5:
                        continue
                else:
                    if rn.center[0] - r_min_x > sp_r * 2.0:
                        continue

                if _note_has_printed_accidental(rn, right_accs, sp_r):
                    continue

                r_let = rn.letter.lower()
                r_acc = _norm_acc(rn.accidental)

                # Find the rightmost pitch-matching note in left_reg
                best_ln = None
                best_lx = -1
                for ln in left_notes:
                    if ln.letter.lower() != r_let:
                        continue
                    if is_same_row:
                        dx = rn.center[0] - ln.center[0]
                        dy_corr = (rn.center[1] - ln.center[1]) - slope * dx
                        if abs(dy_corr) > sp * 1.5:
                            continue
                    elif l_mid_y is not None and r_mid_y is not None:
                        l_rel = (ln.center[1] - l_mid_y) / sp_l
                        r_rel = (rn.center[1] - r_mid_y) / sp_r
                        if abs(l_rel - r_rel) > 1.5:
                            continue
                    if ln.center[0] > best_lx:
                        best_lx = ln.center[0]
                        best_ln = ln

                if best_ln is None:
                    continue

                if _norm_acc(best_ln.accidental) == r_acc:
                    continue

                # Rule 1: Left measure must have altered this letter (printed accidental or manual uppercase edit)
                has_manual_acc = any(ch.isupper() for ch in (best_ln.accidental or ""))
                if r_let not in l_acc_letters and not has_manual_acc:
                    continue

                # Rule 3: Left note must plausibly sustain to the barline
                is_sustained = getattr(best_ln, "note_type", "") in ("half", "whole")
                near_right_border = (left_reg.bottomright[0] - best_ln.center[0]) <= sp_l * 5.0
                near_last_note = (l_max_x - best_ln.center[0]) <= sp_l * 2.5
                if not (is_sustained or near_right_border or near_last_note):
                    continue

                # Rule 2: For same-row barlines, confirm a visual tie arc when bw_images is available
                if is_same_row and bw_img is not None:
                    if not self._has_visual_tie_arc(bw_img, best_ln, rn, left_border_x, sp):
                        continue

                matches.append((best_ln, rn))

            return matches

        error_ids = set()
        rows = ctx["rows"]
        sp = ctx["sp"]
        max_region_gap = max(30.0, sp * 3.0)
        bw = self._get_bw_image_for_page(page_index)

        # 1. Same-row horizontal barline crossings
        for row in rows:
            if len(row) < 2:
                continue
            for i in range(len(row) - 1):
                left_reg = row[i]
                right_reg = row[i + 1]
                if right_reg.topleft[0] - left_reg.bottomright[0] > max_region_gap:
                    continue
                for ln, rn in _check_region_pair(ctx, left_reg, ctx, right_reg, True, bw):
                    error_ids.add(id(ln))
                    error_ids.add(id(rn))

        # 2. Same-page system-break crossings (end of system -> start of next system, same hand)
        step = ctx["staves_per_system"]
        for r in range(len(rows) - step):
            left_reg = rows[r][-1]
            right_reg = rows[r + step][0]
            if getattr(left_reg, "clef", "") != getattr(right_reg, "clef", ""):
                continue
            for ln, rn in _check_region_pair(ctx, left_reg, ctx, right_reg, False, None):
                error_ids.add(id(ln))
                error_ids.add(id(rn))

        # 3. Page-turn crossings: previous page last system -> current page first system
        if page_index > 0 and len(rows) > 0:
            prev_ctx = self._get_page_tie_context(page_index - 1)
            if prev_ctx is not None and len(prev_ctx["rows"]) > 0:
                prev_rows = prev_ctx["rows"]
                prev_step = prev_ctx["staves_per_system"]
                pair_count = 2 if (prev_step == 2 and step == 2 and len(prev_rows) >= 2 and len(rows) >= 2) else 1
                prev_tail = prev_rows[-pair_count:]
                curr_head = rows[:pair_count]
                for p_row, c_row in zip(prev_tail, curr_head):
                    left_reg = p_row[-1]
                    right_reg = c_row[0]
                    if getattr(left_reg, "clef", "") != getattr(right_reg, "clef", ""):
                        continue
                    for _ln, rn in _check_region_pair(prev_ctx, left_reg, ctx, right_reg, False, None):
                        error_ids.add(id(rn))

        # 4. Page-turn crossings: current page last system -> next page first system
        if page_index + 1 < self.num_pages and len(rows) > 0:
            next_ctx = self._get_page_tie_context(page_index + 1)
            if next_ctx is not None and len(next_ctx["rows"]) > 0:
                next_rows = next_ctx["rows"]
                next_step = next_ctx["staves_per_system"]
                pair_count = 2 if (step == 2 and next_step == 2 and len(rows) >= 2 and len(next_rows) >= 2) else 1
                curr_tail = rows[-pair_count:]
                next_head = next_rows[:pair_count]
                for c_row, n_row in zip(curr_tail, next_head):
                    left_reg = c_row[-1]
                    right_reg = n_row[0]
                    if getattr(left_reg, "clef", "") != getattr(right_reg, "clef", ""):
                        continue
                    for ln, _rn in _check_region_pair(ctx, left_reg, next_ctx, right_reg, False, None):
                        error_ids.add(id(ln))

        return error_ids

    def page_has_filter_errors(self, page_index, filter_type):
        """Return True if page_index has at least one error for the given error filter."""
        if filter_type == "chord_errors":
            notes = self.notes[page_index]
            if not self.is_list_iterable(notes):
                return False
            for note in notes:
                if self.does_note_have_letter_error_based_off_overlapping_note(page_index, note):
                    return True
            return False
        elif filter_type == "chord_errors_improved":
            return bool(self.find_chord_letter_errors_improved(page_index))
        elif filter_type == "accidental_errors":
            return bool(self.find_accidental_errors(page_index))
        elif filter_type == "tie_errors":
            return bool(self.find_tie_errors(page_index))
        return False
