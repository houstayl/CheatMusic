from bisect import bisect_right
from Region import Region


class RegionCalculationMixin:
    """Clef/barline sorting, region construction, note/accidental pitch & key calculation."""

    def sort_clefs(self, page_index):
        clef_error = 100
        if self.treble_clefs[page_index] is not None and len(self.treble_clefs[page_index]) > 0:
            clef_error = abs(self.treble_clefs[page_index][0].topleft[1] -
                        self.treble_clefs[page_index][0].bottomright[1]) / 2
        elif self.bass_clefs[page_index] is not None and len(self.bass_clefs[page_index]) > 0:
            clef_error = abs(self.bass_clefs[page_index][0].topleft[1] -
                        self.bass_clefs[page_index][0].bottomright[1]) * 3 / 4

        if self.all_clefs[page_index] is None:
            self.all_clefs[page_index] = []
        if self.is_list_iterable(self.bass_clefs[page_index]) or self.is_list_iterable(self.treble_clefs[page_index]):
            pass
        else:
            print("no clefs on page")
            return


        multiple_in_row = False
        # Combine treble and bass clefs
        if self.is_list_iterable(self.bass_clefs[page_index]) and self.is_list_iterable(self.treble_clefs[page_index]):
            self.all_clefs[page_index] = self.treble_clefs[page_index] + self.bass_clefs[page_index]
        elif self.is_list_iterable(self.bass_clefs[page_index]):
            self.all_clefs[page_index] =self.bass_clefs[page_index]
        elif self.is_list_iterable(self.treble_clefs[page_index]):
            self.all_clefs[page_index] = self.treble_clefs[page_index]
        self.sort_features(self.all_clefs[page_index])

        temp = []
        i = 0
        if self.is_list_iterable(self.all_clefs[page_index]):
            while i < len(self.all_clefs[page_index]) - 1:
                current_row = [self.all_clefs[page_index][i]]

                # Check if the next clefs are in the same row
                while (i + 1 < len(self.all_clefs[page_index]) and
                       abs(self.all_clefs[page_index][i].topleft[1] - self.all_clefs[page_index][i + 1].topleft[1]) < clef_error):
                    i += 1
                    current_row.append(self.all_clefs[page_index][i])

                # Sort current row from left to right
                current_row.sort(key=lambda x: x.topleft[0])
                temp.append(current_row)

                # Move to the next clef
                i += 1
        else:
            print("Unable to sort clefs")
            return

        # Handle the last clef if it wasn't processed
        if i == len(self.all_clefs[page_index]) - 1:
            temp.append([self.all_clefs[page_index][i]])

        self.all_clefs[page_index] = temp

    def get_clef_regions(self, page_index):
        # finding top and bottom of regions
        region_lines = [0]  # Start of first region will always be from top of page
        if self.is_list_iterable(self.staff_lines[page_index]):
            for i in range(4, len(self.staff_lines[page_index]), 5):
                # find midpoint between staff lines
                if i + 1 < len(self.staff_lines[page_index]):
                    midpoint = self.image_widths[page_index] / 2
                    region_lines.append(int((self.staff_lines[page_index][i].calculate_y(midpoint) + self.staff_lines[page_index][i + 1].calculate_y(midpoint)) / 2))
        else:
            print("no staff lines on page", page_index, "cannot generate clef regions")
        region_lines.append(self.image_heights[page_index])
        #print("Image height: ", self.image_heights[page_index])

        if self.all_clefs[page_index] != None:
            #print("Clefs not empty")
            for i in range(len(self.all_clefs[page_index])):
                for j in range(len(self.all_clefs[page_index][i])):
                    for k in range(len(region_lines)):
                        # find vertical region that clef lands in
                        if self.all_clefs[page_index][i][j].center[1] < region_lines[k]:
                            # top left corner and bottom right corner
                            top_left = (self.all_clefs[page_index][i][j].topleft[0], region_lines[k - 1])
                            bottom_right = (self.image_widths[page_index], region_lines[k])
                            # if there are multiple clefs on this staff line, bottom right of region stops at next staff line
                            if len(self.all_clefs[page_index][i]) > 1:
                                # if this staff isnt the right most staff that already goes to the end of the page
                                #print("multiple clefs on same line")
                                if j != len(self.all_clefs[page_index][i]) - 1:
                                    bottom_right = (self.all_clefs[page_index][i][j + 1].topleft[0], region_lines[k])
                                    #print("Multiple clefs on same line: bottom right: ", bottom_right)

                            r = Region(top_left, bottom_right, self.all_clefs[page_index][i][j].type)
                            if self.regions[page_index] is None:
                                self.regions[page_index] = [r]
                            else:
                                self.regions[page_index].append(r)

                            break
        else:
            print("clefs are empty")

    def sort_barlines(self, page_index, error=30):
        # Sort first by top to bottom, then left to right
        current_row = []
        sorted_bars = []
        if self.barlines[page_index] is not None and len(self.barlines[page_index]) > 0:
            ordered = sorted(self.barlines[page_index], key=lambda b: b.topleft[1])
            for i in range(len(ordered)):
                if i < len(ordered) - 1:
                    # Check if barlines are on the same line
                    if abs(ordered[i].topleft[1] - ordered[i + 1].topleft[1]) < error:
                        current_row.append(ordered[i])
                    else:
                        current_row.append(ordered[i])
                        sorted_bars.append(sorted(current_row, key=lambda tup: tup.topleft[0]))
                        current_row = []
                else:
                    # Handle the last element
                    current_row.append(ordered[i])
                    sorted_bars.append(sorted(current_row, key=lambda tup: tup.topleft[0]))
        self.barlines_2d[page_index] = sorted_bars

    def split_regions_by_bar(self, page_index):
        # TODO only call when regions are already split up by clef and barlines are sorted
        regions = self.regions[page_index]
        if regions is None:
            return
        barlines_2d = self.barlines_2d[page_index]
        if not barlines_2d:
            return

        # Pre-extract barline spans once: (x, y_top, y_bottom)
        bars = [
            (bar.topleft[0], bar.topleft[1], bar.bottomright[1])
            for row in barlines_2d
            for bar in row
        ]
        if not bars:
            return

        new_regions = []
        for reg in regions:
            rx0, ry0 = reg.topleft
            rx1, ry1 = reg.bottomright
            split_xs = sorted({
                bx for bx, by0, by1 in bars
                if rx0 < bx < rx1 and by1 > ry0 and by0 < ry1
            })
            if not split_xs:
                new_regions.append(reg)
                continue
            reg.bottomright = (split_xs[0], ry1)
            new_regions.append(reg)
            for idx, sx in enumerate(split_xs):
                sub = reg.copy()
                sub.type = "new region \n\n"
                sub.topleft = (sx, ry0)
                sub.bottomright = (split_xs[idx + 1] if idx + 1 < len(split_xs) else rx1, ry1)
                new_regions.append(sub)
        self.regions[page_index] = new_regions

    def find_notes_and_accidentals_in_region(self, page_index):
        regions = self.regions[page_index]
        if regions is None:
            print("regions empty on page", page_index)
            return

        # Group regions by Y-band and sort each band by left x for O(log K) point lookup
        y_bands = {}
        for region in regions:
            region.notes = []
            region.accidentals = []
            y_key = (region.topleft[1], region.bottomright[1])
            band = y_bands.get(y_key)
            if band is None:
                band = []
                y_bands[y_key] = band
            band.append(region)

        band_entries = []
        for (y0, y1), band_regs in y_bands.items():
            band_regs.sort(key=lambda r: r.topleft[0])
            xs = [r.topleft[0] for r in band_regs]
            band_entries.append((y0, y1, xs, band_regs))

        notes = self.notes[page_index]
        if notes is not None:
            for note in notes:
                px, py = note.center
                for y0, y1, xs, band_regs in band_entries:
                    if y0 < py < y1:
                        # Regions with topleft[0] < px have index < bisect_right(xs, px - 1)
                        # Check backward from bisect_right(xs, px) while regions could still cover px
                        idx = bisect_right(xs, px) - 1
                        while idx >= 0:
                            reg = band_regs[idx]
                            if reg.topleft[0] < px < reg.bottomright[0]:
                                reg.notes.append(note)
                                break
                            if reg.bottomright[0] <= px:
                                break
                            idx -= 1
        else:
            print("notes empty on page", page_index)

        accidentals = self.accidentals[page_index]
        if accidentals is not None:
            for accidental in accidentals:
                px, py = accidental.center
                for y0, y1, xs, band_regs in band_entries:
                    if y0 < py < y1:
                        idx = bisect_right(xs, px) - 1
                        while idx >= 0:
                            reg = band_regs[idx]
                            if reg.topleft[0] < px < reg.bottomright[0]:
                                reg.accidentals.append(accidental)
                                break
                            if reg.bottomright[0] <= px:
                                break
                            idx -= 1

    def _get_clef_start_letter_index(self, clef):
        if clef == "treble_clef":
            return 6 if getattr(self, "interpret_treble_as_alto", False) else 5
        return 4 if getattr(self, "interpret_bass_as_tenor", False) else 0

    def calculate_note_or_accidental_using_staff_lines(self, note, staff_lines_in_region, clef, overwrite):
        spacing = abs(staff_lines_in_region[4].calculate_y(note.center[0]) - staff_lines_in_region[0].calculate_y(note.center[0])) / 8
        if spacing <= 0:
            return False
        distance = note.center[1] - staff_lines_in_region[0].calculate_y(note.center[0])
        letters = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
        letter_index = self._get_clef_start_letter_index(clef)
        note_shift = round(distance / spacing)
        is_on_line = note_shift % 2 == 0
        #print(distance, spacing)
        if note.is_on_line != None and is_on_line != note.is_on_line:
            if distance / spacing > note_shift:
                note_shift += 1
            else:
                note_shift -= 1
        letter_index = (letter_index - note_shift) % len(letters)
        if note.letter == "":
            note.letter = letters[letter_index]
            return True
        elif note.letter.islower() and overwrite == True:
            note.letter = letters[letter_index]
            return True
        return False

    def calculate_all_notes_using_staff_lines(self, page_index, overwrite):
        """Calculate note letters for all regions on page_index, caching the 5 staff lines per Y-band."""
        regions = self.regions[page_index]
        staff_lines = self.staff_lines[page_index]
        if not regions or not self.is_list_iterable(staff_lines):
            return 0
        mid_x = self.image_widths[page_index] / 2
        lines_with_y = [(line.calculate_y(mid_x), line) for line in staff_lines]
        band_cache = {}
        assigned = 0
        for region in regions:
            notes = region.notes
            if not notes:
                continue
            y_band = (region.topleft[1], region.bottomright[1])
            lines_in_region = band_cache.get(y_band)
            if lines_in_region is None:
                y0, y1 = y_band
                lines_in_region = [line for y_mid, line in lines_with_y if y0 < y_mid < y1]
                band_cache[y_band] = lines_in_region
            if len(lines_in_region) != 5:
                print("missing staff line")
                continue
            clef = region.clef
            for note in notes:
                if self.calculate_note_or_accidental_using_staff_lines(note, lines_in_region, clef, overwrite):
                    assigned += 1
        return assigned

    def calculate_accidental_letter_by_finding_closest_note(self, page_index, overwrite):
        assigned = 0
        accidentals = self.accidentals[page_index]
        notes = self.notes[page_index]
        if not self.is_list_iterable(accidentals) or not self.is_list_iterable(notes):
            return 0

        # Pre-extract and stably sort notes by center x so we can binary-search
        # for the first note to the right of each accidental (O((N + A) log N) vs O(A * N)).
        sorted_notes = [
            (n.center[0], n.center[1], n.get_height() * 0.5, n)
            for n in notes
        ]
        sorted_notes.sort(key=lambda item: item[0])
        note_xs = [item[0] for item in sorted_notes]
        n_count = len(sorted_notes)

        for accidental in accidentals:
            # Don't override capital letters (manually set), and skip early if not overwriting
            if accidental.letter.isupper() or (not overwrite and accidental.letter != ""):
                continue
            ax, ay = accidental.center
            idx = bisect_right(note_xs, ax)
            closest_note = None
            while idx < n_count:
                _nx, ny, half_h, note = sorted_notes[idx]
                if abs(ny - ay) < half_h:
                    closest_note = note
                    break
                idx += 1
            if closest_note is not None and closest_note.letter != "":
                accidental.letter = closest_note.letter
                assigned += 1
        return assigned

    def reset_accidentals(self, page_index, topleft, bottomright):
        if self.notes[page_index] is not None and len(self.notes[page_index]) > 0:
            for note in self.notes[page_index]:
                if self.is_feature_in_rectangle(note, topleft, bottomright) == True:
                    if note.accidental.isupper() == True:
                        continue
                    note.accidental = ""

    def set_key(self, page_index, topleft, bottomright, accidental_type, key):
        if self.notes[page_index] is not None and len(self.notes[page_index]) > 0:
            for note in self.notes[page_index]:
                if self.is_feature_in_rectangle(note, topleft, bottomright) == True:
                    if note.letter.lower() in key:
                        if note.accidental == "":
                            note.accidental = accidental_type
                        elif note.accidental.lower() == accidental_type:#note already assigned accidental
                            x = int(note.center[0] / self.image_widths[page_index] * 100)
                            y = int(note.center[1] / self.image_heights[page_index] * 100)
                            print("x%", x, "y%", y, note.letter, " redundant accidental")
