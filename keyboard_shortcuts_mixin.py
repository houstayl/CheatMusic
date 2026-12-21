import csv
import io
import sys
import tkinter as tk
from tkinter import ttk
from Note import Note


class KeyboardShortcutsMixin:
    """Keyboard shortcuts, splice range markers, tool selection, and feature nudging/editing."""

    def get_feature_color(self, feature_type):
        if "staff_line" in feature_type:
            feature_type = "staff_line"
        if feature_type == "key":
            return "#000000"
        ip = getattr(self, "image_processor", None)
        if ip is not None:
            return self.bgr_to_hex(ip.type_colors[feature_type])
        default_colors = {
            "bass_clef": (255, 0, 0),
            "treble_clef": (0, 125, 0),
            "note": (0, 0, 255),
            "barline": (0, 255, 255),
            "double_flat": (63, 0, 127),
            "flat": (127, 0, 0),
            "natural": (255, 255, 86),
            "sharp": (0, 127, 255),
            "double_sharp": (255, 0, 255),
            "staff_line": (0, 255, 0),
        }
        return self.bgr_to_hex(default_colors.get(feature_type, (0, 0, 0)))

    def set_feature_type(self, feature_name, note_type=None):
        if "staff_line" in feature_name:
            self.staff_line_diagonal_coordinates = []
        self.current_feature_type = feature_name
        color = self.get_feature_color(feature_name)
        self.canvas.config(highlightbackground=color, highlightcolor=color)
        if feature_name not in ("note", "barline", "double_flat", "flat", "natural", "sharp", "double_sharp"):
            self._clear_accidental_preview()

        if note_type is not None:
            self.set_note_type(note_type)
        nice_names = {
            "treble_clef": "Treble Clef",
            "bass_clef": "Bass Clef",
            "barline": "Barline",
            "staff_line": "Staff Line",
            "staff_line_diagonal": "Diagonal Staff",
            "double_sharp": "Double Sharp",
            "sharp": "Sharp",
            "natural": "Natural",
            "flat": "Flat",
            "double_flat": "Double Flat",
            "key": "Key",
        }
        if self.current_feature_type == "note":
            self.selected_label_text.set(f"{self.note_type.get().title()} Note")
        else:
            self.selected_label_text.set(nice_names.get(self.current_feature_type, self.current_feature_type))
        self._update_tool_palette_highlight()
        self._refresh_cursor_preview()

    def set_note_type(self, note_type):
        self.note_type.set(note_type)
        print("note type: ", self.note_type.get())
        self._clear_accidental_preview()
        if getattr(self, "current_feature_type", None) == "note":
            self.selected_label_text.set(f"{self.note_type.get().title()} Note")
            self._update_tool_palette_highlight()
            self._refresh_cursor_preview()

    def _reset_splice_marks(self):
        self._splice_start_page = None
        self._splice_ranges = []

    def _print_splice_ranges(self):
        path_str = self.current_file_path or self.file_name
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        for s_pg, e_pg in self._splice_ranges:
            writer.writerow([path_str, f"{s_pg}-{e_pg}"])
        print("\n--- Splice Ranges (CSV: filename,range) ---")
        print(buf.getvalue(), end="")
        print("-------------------------------------------")

    def on_alt_b_press(self, event=None):
        if not self._has_pages():
            return "break"
        if self._splice_start_page is not None and self.image_index > self._splice_start_page:
            prev_start = self._splice_start_page
            prev_end = self.image_index - 1
            self._splice_ranges.append((prev_start, prev_end))
            self._splice_start_page = self.image_index
            self._print_splice_ranges()
            msg = (
                f"Splice range added: {prev_start}-{prev_end} "
                f"({len(self._splice_ranges)} total) | New start: page {self.image_index}"
            )
            print(msg)
            self._set_status(msg)
            return "break"
        self._splice_start_page = self.image_index
        msg = f"Splice start marked: page {self.image_index}"
        print(msg)
        self._set_status(msg)
        return "break"

    def on_alt_e_press(self, event=None):
        if not self._has_pages():
            return "break"
        if self._splice_start_page is None:
            msg = "No splice start marked — press Alt+B first"
            print(msg)
            self._set_status(msg)
            return "break"
        start = self._splice_start_page
        end = self.image_index
        if end < start:
            start, end = end, start
        self._splice_ranges.append((start, end))
        self._splice_start_page = None

        self._print_splice_ranges()
        self._set_status(f"Splice range added: {start}-{end} ({len(self._splice_ranges)} total)")
        return "break"

    @staticmethod
    def _is_alt_pressed(event):
        state = getattr(event, "state", 0)
        if sys.platform == "win32":
            return bool(state & 0x20000)
        if sys.platform == "darwin":
            return bool(state & (0x0008 | 0x0010 | 0x20000))
        return bool(state & 0x0008)

    def keypress(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        state = getattr(event, "state", 0)
        ctrl_down = bool(state & 0x0004)
        alt_down = self._is_alt_pressed(event)
        # Ignore Ctrl/Alt-modified keypresses (e.g. Alt+B / Alt+E splice shortcuts),
        # while allowing Windows AltGr (Ctrl+Alt) when typing symbol characters.
        if ctrl_down and alt_down and sys.platform == "win32":
            if event.char not in ("[", "]", "{", "}", "\\", "|"):
                return
        elif ctrl_down or alt_down:
            return
        if event.char != "":
            print("keypress: ", event.char)
        c = event.char
        if c == 'i' or c == 'I':
            self.zoom_in()
        if c == 'o' or c == "O":
            self.zoom_out()
        if c == 's' or c == "S":
            self.set_feature_type("staff_line")
        if c == 'r' or c == "R":
            self.set_feature_type("bass_clef")
        if c == 't' or c == "T":
            self.set_feature_type("treble_clef")
        if c == 'q' or c == 'Q':
            self.set_note_type("quarter")
            self.set_feature_type("note")
            self.allow_note_to_be_auto_extended.set(True)
            self.threshold_scale.set(80)
        if c == 'h' or c == 'H':
            self.set_note_type("half")
            self.set_feature_type("note")
            self.allow_note_to_be_auto_extended.set(True)
            self.threshold_scale.set(80)
        if c == 'w' or c == "W":
            self.set_note_type("whole")
            self.set_feature_type("note")
            self.allow_note_to_be_auto_extended.set(True)
            self.threshold_scale.set(80)
        if c == 'y' or c == "Y":
            self.set_feature_type("barline")
        if c == 'k' or c == "K":
            self.set_feature_type("key")
        if c == 'm' or c == 'M':
            self.show_borders.set(not self.show_borders.get())
            self.show_crosshairs.set(not self.show_crosshairs.get())
            self.draw_image_with_filters()
        if c == 'P':
            self.take_first_grand_staff_screenshot()
        if c in ("[", "]", "{", "}") and self._has_pages():
            deltas = {"[": -5, "]": 5, "{": -10, "}": 10}
            self.go_to_page((self.image_index + deltas[c]) % self.num_pages)

        if self.current_feature is not None and self._has_pages():
            c_upper = c.upper()
            if c_upper in ('A', 'B', 'C', 'D', 'E', 'F', 'G'):
                self._set_current_feature_letter(c_upper)
            elif c == '\\':
                self._expand_current_feature_horizontal(1)
            elif c == '|':
                self._expand_current_feature_horizontal(5)
            elif c in ('1', '2', '3', '4', '5', '6'):
                acc_map = {
                    '1': "DOUBLE_SHARP",
                    '2': "SHARP",
                    '3': "NATURAL",
                    '4': "FLAT",
                    '5': "DOUBLE_FLAT",
                    '6': "",
                }
                self._set_current_feature_accidental(acc_map[c])
            elif c == 'v' or c == 'V':
                self.fill_holes_in_selected_quarter_note()
        else:
            acc_tool_map = {
                '1': "double_sharp",
                '2': "sharp",
                '3': "natural",
                '4': "flat",
                '5': "double_flat",
            }
            if c in acc_tool_map:
                self.set_feature_type(acc_tool_map[c])

    def _expand_current_feature_horizontal(self, step):
        if self.current_feature is None or not self._has_pages():
            return
        self._push_undo_state(f"Expand feature horizontally ({step}px)")
        if self.current_feature.topleft[0] >= step:
            self.current_feature.topleft[0] -= step
            if isinstance(self.current_feature, Note):
                self.current_feature.auto_extended = True
        else:
            self._set_status("Left edge out of bounds")
        image_width = self.image_processor.image_widths[self.image_index]
        if self.current_feature.bottomright[0] < image_width - step:
            self.current_feature.bottomright[0] += step
            if isinstance(self.current_feature, Note):
                self.current_feature.auto_extended = True
        else:
            self._set_status("Right edge out of bounds")
        self.draw_image_with_filters()

    def on_escape(self, event=None):
        had_active = (
            self.rect is not None
            or self.current_feature is not None
            or bool(self.staff_line_diagonal_coordinates)
        )
        self._clear_drag_rect()
        self._clear_current_feature()
        self.staff_line_diagonal_coordinates = []
        self.canvas.focus_set()
        if not had_active and self.only_show_this_note_type.get() != "none":
            self.clear_note_filter()
            return
        self._set_status("Selection cleared")

    def ctrl_a_key_press(self, event):
        self._toggle_note_filter('a')

    def ctrl_b_key_press(self, event):
        self._toggle_note_filter('b')

    def ctrl_c_key_press(self, event):
        self._toggle_note_filter('c')

    def ctrl_d_key_press(self, event):
        self._toggle_note_filter('d')

    def ctrl_e_key_press(self, event):
        self._toggle_note_filter('e')

    def ctrl_f_key_press(self, event):
        self._toggle_note_filter('f')

    def ctrl_g_key_press(self, event):
        self._toggle_note_filter('g')

    def ctrl_r_key_press(self, event):
        print("keypress: ctrl r toggle bass clefs")
        self.filter_list[2].set(not self.filter_list[2].get())
        self.draw_image_with_filters()

    def ctrl_t_key_press(self, event):
        print("keypress: ctrl t toggle treble clefs")
        self.filter_list[3].set(not self.filter_list[3].get())
        self.draw_image_with_filters()

    def ctrl_y_key_press(self, event):
        print("keypress: ctrl y toggle barlines")
        self.filter_list[4].set(not self.filter_list[4].get())
        self.draw_image_with_filters()

    def ctrl_s_key_press(self, event):
        print("keypress: ctrl s toggle staff lines")
        self.filter_list[0].set(not self.filter_list[0].get())
        self.draw_image_with_filters()

    def ctrl_n_key_press(self, event):
        print("keypress: ctrl n toggle notes")
        self.filter_list[5].set(not self.filter_list[5].get())
        self.draw_image_with_filters()

    def ctrl_1_key_press(self, event):
        print("keypress: ctrl 1 toggle accidentals")
        self.filter_list[6].set(not self.filter_list[6].get())
        self.draw_image_with_filters()

    def ctrl_2_key_press(self, event):
        print("keypress: ctrl 2 toggle accidentals")
        self.filter_list[6].set(not self.filter_list[6].get())
        self.draw_image_with_filters()

    def ctrl_3_key_press(self, event):
        print("keypress: ctrl 3 toggle accidentals")
        self.filter_list[6].set(not self.filter_list[6].get())
        self.draw_image_with_filters()

    def ctrl_4_key_press(self, event):
        print("keypress: ctrl 4 toggle accidentals")
        self.filter_list[6].set(not self.filter_list[6].get())
        self.draw_image_with_filters()

    def ctrl_5_key_press(self, event):
        print("keypress: ctrl 5 toggle accidentals")
        self.filter_list[6].set(not self.filter_list[6].get())
        self.draw_image_with_filters()

    def ctrl_h_key_press(self, event):
        #show color image
        print("keypress: ctrl h show color image")
        self.view_mode.set(self.view_mode_values[0])
        self.draw_image_with_filters()

    def ctrl_j_key_press(self, event):
        #show intersection iamge
        print("keypress: ctrl j show intersection image")
        self.view_mode.set(self.view_mode_values[1])
        self.draw_image_with_filters()

    def ctrl_k_key_press(self, event):
        #show bw image
        print("keypress: ctrl k show black and white image")
        self.view_mode.set(self.view_mode_values[2])
        self.draw_image_with_filters()

    def ctrl_l_key_press(self, event):
        #show horizontal image
        print("keypress: ctrl l show horizontal image")
        self.view_mode.set(self.view_mode_values[3])
        self.draw_image_with_filters()

    def ctrl_semi_colon_key_press(self, event):
        #show vertical image
        print("keypress: ctrl ; show vertical image")
        self.view_mode.set(self.view_mode_values[4])
        self.draw_image_with_filters()

    def ctrl_single_quote_key_press(self, event):
        print("keypress: ctrl ' show only keep pixels that are vertically eroded image")
        self.view_mode.set(self.view_mode_values[5])
        self.draw_image_with_filters()

    def ctrl_zero_key_press(self, event):
        self._toggle_note_filter('accidental_errors')

    def ctrl_nine_key_press(self, event):
        self._toggle_note_filter('chord_errors_improved')

    def ctrl_eight_key_press(self, event):
        self._toggle_note_filter('tie_errors')

    def on_f1_press(self, event):
        print("keypress: f1 generate staff lines using horizontal erode")
        #self.generate_staff_lines_diagonal_by_traversing_vertical_line()
        self.generate_staff_lines_diagonal_by_traversing_vertical_line_using_horizontal_erode(override=True)

    def on_f2_press(self, event):
        print("keypress: f2 extend notes")
        self.auto_extend_notes()

    def on_f3_press(self, event):
        print("keypress: f3 calculate note letters")
        self.calculate_notes_for_regions_using_staff_lines(overwrite=self.overwrite_regions.get())

    def on_f4_press(self, event):
        print("keypress: f4 calculate accidental letters")
        self.calculate_accidental_letter_by_finding_closest_note(overwrite=self.overwrite_regions.get())

    def on_f5_press(self, event):
        print("keypress: f5 regenerate image")
        self.regenerate_images()

    def on_f6_press(self, event):
        print("keypress: f6 open image in paint")
        self.open_paint()

    def on_f7_press(self, event):
        print("keypress: f7 handle halg and quarter note overlap")
        self.handle_half_and_quarter_note_overlap()

    def on_f9_press(self, event):
        print("keypress: f9 set add mode to \"This Page and Onward\"")
        self.add_mode_combobox.set("This Page and Onward")
        self.set_cursor()

    def on_f11_press(self, event):
        print("keypress: f11 set add mode to \"All pages\"")
        self.add_mode_combobox.set("All pages")
        self.set_cursor()

    def on_f12_press(self, event):
        print("keypress: f12 set add mode to \"This Page Only\"")
        self.add_mode_combobox.set("This Page Only")
        self.set_cursor()

    def _nudge_feature(self, dx_tl=0, dy_tl=0, dx_br=0, dy_br=0):
        if self.current_feature is None or not self._has_pages():
            return
        w = self.image_processor.image_widths[self.image_index]
        h = self.image_processor.image_heights[self.image_index]
        f = self.current_feature
        new_x0 = f.topleft[0] + dx_tl
        new_y0 = f.topleft[1] + dy_tl
        new_x1 = f.bottomright[0] + dx_br
        new_y1 = f.bottomright[1] + dy_br
        if 0 <= new_x0 < new_x1 - 1 and new_x1 < w and 0 <= new_y0 < new_y1 - 1 and new_y1 < h:
            self._push_undo_state("Resize feature border")
            f.topleft[0] = new_x0
            f.topleft[1] = new_y0
            f.bottomright[0] = new_x1
            f.bottomright[1] = new_y1
            if isinstance(f, Note) and (abs(dx_tl) == 1 or abs(dy_tl) == 1 or abs(dx_br) == 1 or abs(dy_br) == 1):
                f.auto_extended = True
            self.draw_image_with_filters()
        else:
            self._set_status("Feature nudge out of bounds")

    def _nudge_feature_center(self, dx, dy):
        if self.current_feature is not None and self._has_pages():
            self._push_undo_state("Move feature center")
            self.current_feature.set_center([self.current_feature.center[0] + dx, self.current_feature.center[1] + dy])
            self.draw_image_with_filters()

    def _set_current_feature_letter(self, letter):
        if self.current_feature is None or not self._has_pages():
            return
        if isinstance(self.current_feature, Note) or self.current_feature.is_accidental():
            self._push_undo_state(f"Set letter {letter}")
            self.current_feature.set_letter(letter)
            self.draw_image_with_filters()

    def _set_current_feature_accidental(self, accidental):
        if self.current_feature is None or not self._has_pages():
            return
        if isinstance(self.current_feature, Note):
            self._push_undo_state(f"Set accidental {accidental or 'None'}")
            self.current_feature.set_accidental(accidental)
            self.draw_image_with_filters()

    def on_delete_key_press(self, event=None):
        if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        self._delete_current_feature()

    def _delete_current_feature(self):
        if self.current_feature is None or not self._has_pages():
            return
        self._push_undo_state(f"Delete {self.current_feature.type}")
        self.image_processor.remove_feature(self.current_feature, self.image_index)
        self._set_status("Deleted feature")
        self._clear_current_feature()
        self.draw_image_with_filters()

    def left_key_press(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if self.current_feature is not None:
            self._nudge_feature(dx_tl=-1)
        else:
            self.previous_image()

    def right_key_press(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        if self.current_feature is not None:
            self._nudge_feature(dx_br=1)
        else:
            self.next_image()

    def up_key_press(self, event):
        if self.current_feature is not None:
            self._nudge_feature(dy_tl=-1)

    def down_key_press(self, event):
        if self.current_feature is not None:
            self._nudge_feature(dy_br=1)

    def shift_left_key_press(self, event):
        self._nudge_feature(dx_br=-1)

    def shift_right_key_press(self, event):
        self._nudge_feature(dx_tl=1)

    def shift_up_key_press(self, event):
        self._nudge_feature(dy_br=-1)

    def shift_down_key_press(self, event):
        self._nudge_feature(dy_tl=1)

    def ctrl_left_key_press(self, event):
        self._nudge_feature_center(-1, 0)

    def ctrl_right_key_press(self, event):
        self._nudge_feature_center(1, 0)

    def ctrl_up_key_press(self, event):
        self._nudge_feature_center(0, -1)

    def ctrl_down_key_press(self, event):
        self._nudge_feature_center(0, 1)

    def alt_left_key_press(self, event):
        self._nudge_feature(dx_tl=-5)

    def alt_right_key_press(self, event):
        self._nudge_feature(dx_br=5)

    def alt_up_key_press(self, event):
        self._nudge_feature(dy_tl=-5)

    def alt_down_key_press(self, event):
        self._nudge_feature(dy_br=5)
