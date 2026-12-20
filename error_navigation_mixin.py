import tkinter as tk


class ErrorNavigationMixin:
    """Active note/error filter banner, error clustering, focus highlight, and navigation."""

    def _toggle_note_filter(self, filter_value):
        if self.only_show_this_note_type.get() == filter_value:
            self.only_show_this_note_type.set("none")
        else:
            self.only_show_this_note_type.set(filter_value)
        self.draw_image_with_filters()

    def clear_note_filter(self):
        if self.only_show_this_note_type.get() != "none":
            self.only_show_this_note_type.set("none")
            self._error_nav_index = -1
            self._current_error_clusters = []
            self._clear_error_focus_rect()
            self.draw_image_with_filters()
            self._set_status("Filter cleared — showing all notes")

    def _clear_error_focus_rect(self):
        if getattr(self, "_error_focus_rect_id", None) is not None and hasattr(self, "canvas"):
            try:
                self.canvas.delete(self._error_focus_rect_id)
            except tk.TclError:
                pass
        self._error_focus_rect_id = None
        self._error_focus_bounds = None

    def _draw_error_focus_rect(self):
        if self._error_focus_rect_id is not None:
            try:
                self.canvas.delete(self._error_focus_rect_id)
            except tk.TclError:
                pass
            self._error_focus_rect_id = None
        if self._error_focus_bounds is None or not self._has_pages():
            return
        x0, y0, x1, y1 = self._error_focus_bounds
        pad = 10
        sx0 = max(0, x0 * self.scale - pad)
        sy0 = max(0, y0 * self.scale - pad)
        sx1 = x1 * self.scale + pad
        sy1 = y1 * self.scale + pad
        self._error_focus_rect_id = self.canvas.create_rectangle(
            sx0, sy0, sx1, sy1, outline="#D9534F", width=3, dash=(6, 3)
        )

    def _get_page_error_clusters(self, page_index, filter_type):
        """
        Return ordered error clusters on page_index for an error filter.
        Each cluster is a list of flagged features belonging to one visual error
        site (e.g. a tie pair or an accidental + its conflicting chord), sorted
        top-to-bottom by staff band and left-to-right within each band.
        """
        ip = self.image_processor
        if not self._has_pages() or page_index < 0 or page_index >= self.num_pages:
            return []

        notes = ip.notes[page_index] if ip.is_list_iterable(ip.notes) and page_index < len(ip.notes) and ip.is_list_iterable(ip.notes[page_index]) else []
        accs = ip.accidentals[page_index] if ip.is_list_iterable(ip.accidentals) and page_index < len(ip.accidentals) and ip.is_list_iterable(ip.accidentals[page_index]) else []

        flagged = []
        if filter_type == "chord_errors":
            for n in notes:
                if getattr(n, "letter", "") and ip.does_note_have_letter_error_based_off_overlapping_note(page_index, n):
                    flagged.append(n)
        elif filter_type == "chord_errors_improved":
            err_ids = ip.find_chord_letter_errors_improved(page_index)
            flagged = [n for n in notes if getattr(n, "letter", "") and id(n) in err_ids]
        elif filter_type == "accidental_errors":
            err_ids = ip.find_accidental_errors(page_index)
            flagged = [a for a in accs if getattr(a, "letter", "") and id(a) in err_ids]
            flagged += [n for n in notes if getattr(n, "letter", "") and id(n) in err_ids]
        elif filter_type == "tie_errors":
            err_ids = ip.find_tie_errors(page_index)
            flagged = [n for n in notes if getattr(n, "letter", "") and id(n) in err_ids]

        if not flagged:
            return []

        sp = max(4.0, float(ip.get_staff_spacing(page_index)))
        dx_thresh = sp * 14.5 if filter_type == "tie_errors" else sp * 4.5
        dy_thresh = sp * 2.5 if filter_type == "tie_errors" else sp * 3.5

        # Connected-component clustering of nearby flagged items
        visited = [False] * len(flagged)
        clusters = []
        for i in range(len(flagged)):
            if visited[i]:
                continue
            comp = []
            stack = [i]
            visited[i] = True
            while stack:
                cur = stack.pop()
                comp.append(flagged[cur])
                cx, cy = flagged[cur].center
                for j in range(len(flagged)):
                    if not visited[j]:
                        ox, oy = flagged[j].center
                        if abs(cx - ox) <= dx_thresh and abs(cy - oy) <= dy_thresh:
                            visited[j] = True
                            stack.append(j)
            clusters.append(comp)

        # Sort clusters in reading order: group into staff-row bands, then left-to-right
        band_tol = sp * 4.5
        cluster_meta = []
        for comp in clusters:
            mx = sum(f.center[0] for f in comp) / len(comp)
            my = sum(f.center[1] for f in comp) / len(comp)
            cluster_meta.append((my, mx, comp))
        cluster_meta.sort(key=lambda item: (item[0], item[1]))

        bands = []
        for my, mx, comp in cluster_meta:
            if bands and abs(my - bands[-1]["ref_y"]) <= band_tol:
                bands[-1]["items"].append((mx, comp))
            else:
                bands.append({"ref_y": my, "items": [(mx, comp)]})

        ordered = []
        for band in bands:
            band["items"].sort(key=lambda item: item[0])
            for _, comp in band["items"]:
                ordered.append(comp)
        return ordered

    def _get_cached_error_pages(self, filter_type, current_page_has_errors):
        """Return set of page indices with errors for filter_type, using cache when valid."""
        if (
            self._filter_error_pages_cache is None
            or self._filter_error_pages_cache[0] != filter_type
        ):
            pages = set()
            for p in range(self.num_pages):
                if p == self.image_index:
                    if current_page_has_errors:
                        pages.add(p)
                elif self.image_processor.page_has_filter_errors(p, filter_type):
                    pages.add(p)
            self._filter_error_pages_cache = (filter_type, pages)
        else:
            pages = self._filter_error_pages_cache[1]
            if current_page_has_errors:
                pages.add(self.image_index)
            else:
                pages.discard(self.image_index)
        return pages

    def _update_filter_banner(self):
        """Show, update, or hide the active filter banner above the canvas."""
        filter_type = self.only_show_this_note_type.get()
        if filter_type != self._last_active_filter_type:
            self._last_active_filter_type = filter_type
            self._error_nav_index = -1
            self._clear_error_focus_rect()

        if filter_type == "none":
            if self.filter_banner.winfo_manager():
                self.filter_banner.pack_forget()
            self._current_error_clusters = []
            self._error_nav_index = -1
            self._clear_error_focus_rect()
            return

        label_name = self._filter_display_names.get(filter_type, filter_type)
        is_error_filter = filter_type in self._error_filter_types

        if is_error_filter:
            if self._has_pages():
                clusters = self._get_page_error_clusters(self.image_index, filter_type)
                self._current_error_clusters = clusters
                error_pages = self._get_cached_error_pages(filter_type, bool(clusters))
                num_clusters = len(clusters)
                num_flagged_items = sum(len(c) for c in clusters)
                num_err_pages = len(error_pages)

                if self._error_nav_index >= num_clusters:
                    self._error_nav_index = num_clusters - 1
                if num_clusters == 0:
                    self._error_nav_index = -1
                    self._clear_error_focus_rect()
                elif self._error_focus_bounds is not None:
                    fx0, fy0, fx1, fy1 = self._error_focus_bounds
                    still_present = any(
                        any(fx0 <= f.center[0] <= fx1 and fy0 <= f.center[1] <= fy1 for f in comp)
                        for comp in clusters
                    )
                    if not still_present:
                        self._clear_error_focus_rect()

                if num_err_pages == 0:
                    bg, fg = "#D4EDDA", "#155724"
                    msg = f"✓ Filter: {label_name} — 0 errors found across all {self.num_pages} page(s)"
                else:
                    bg, fg = "#FFF3CD", "#664D03"
                    if num_clusters > 0:
                        pos_part = f" ({self._error_nav_index + 1}/{num_clusters})" if self._error_nav_index >= 0 else ""
                        msg = (
                            f"⚠ Filter: {label_name} — {num_clusters} error(s) ({num_flagged_items} item(s)) "
                            f"on page {self.image_index}{pos_part}  •  {num_err_pages} page(s) with errors"
                        )
                    else:
                        msg = (
                            f"⚠ Filter: {label_name} — 0 on page {self.image_index}  •  "
                            f"{num_err_pages} page(s) with errors (click Next Error to jump)"
                        )
                nav_state = tk.NORMAL if num_err_pages > 0 else tk.DISABLED
            else:
                bg, fg = "#FFF3CD", "#664D03"
                msg = f"⚠ Filter: {label_name} (no document loaded)"
                self._current_error_clusters = []
                nav_state = tk.DISABLED

            self.prev_error_btn.config(state=nav_state)
            self.next_error_btn.config(state=nav_state)
            if not self.prev_error_btn.winfo_manager():
                self.prev_error_btn.pack(side="left", padx=2, before=self.clear_filter_btn)
            if not self.next_error_btn.winfo_manager():
                self.next_error_btn.pack(side="left", padx=2, before=self.clear_filter_btn)
        else:
            bg, fg = "#DCEEFF", "#084298"
            self._current_error_clusters = []
            self._error_nav_index = -1
            self._clear_error_focus_rect()
            if self._has_pages():
                ip = self.image_processor
                notes = ip.notes[self.image_index] if ip.is_list_iterable(ip.notes) and self.image_index < len(ip.notes) and ip.is_list_iterable(ip.notes[self.image_index]) else []
                match_count = sum(
                    1 for n in notes
                    if getattr(n, "letter", "")
                    and ip.does_note_match_only_show_this_note_type(n, filter_type, self.image_index)
                )
                msg = f"Filter: {label_name} — {match_count} matching note(s) on page {self.image_index}"
            else:
                msg = f"Filter: {label_name}"
            if self.prev_error_btn.winfo_manager():
                self.prev_error_btn.pack_forget()
            if self.next_error_btn.winfo_manager():
                self.next_error_btn.pack_forget()

        self.filter_banner.config(bg=bg)
        self.filter_banner_label.config(bg=bg, fg=fg)
        self.filter_banner_btns.config(bg=bg)
        self.filter_banner_text.set(msg)
        if not self.filter_banner.winfo_manager():
            self.filter_banner.pack(side="top", fill="x", before=self.canvas)

    def _focus_error_cluster(self, cluster):
        """Center the canvas viewport on the given error cluster and outline it."""
        if not cluster or self._cached_rgb is None:
            return
        x0 = min(f.topleft[0] for f in cluster)
        y0 = min(f.topleft[1] for f in cluster)
        x1 = max(f.bottomright[0] for f in cluster)
        y1 = max(f.bottomright[1] for f in cluster)
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)

        img_h, img_w = self._cached_rgb.shape[:2]
        scaled_w = max(1.0, img_w * self.scale)
        scaled_h = max(1.0, img_h * self.scale)
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())

        target_x = max(0.0, min(1.0, (cx * self.scale - view_w / 2.0) / scaled_w))
        target_y = max(0.0, min(1.0, (cy * self.scale - view_h / 2.0) / scaled_h))
        self.canvas.xview_moveto(target_x)
        self.canvas.yview_moveto(target_y)

        self._error_focus_bounds = (x0, y0, x1, y1)
        self._draw_error_focus_rect()

    def navigate_error(self, direction):
        """Jump to the next (+1) or previous (-1) error cluster, advancing pages automatically."""
        if not self._has_pages():
            return
        filter_type = self.only_show_this_note_type.get()
        if filter_type not in self._error_filter_types:
            return

        clusters = self._current_error_clusters
        if not clusters:
            clusters = self._get_page_error_clusters(self.image_index, filter_type)
            self._current_error_clusters = clusters

        if clusters:
            if self._error_nav_index < 0:
                next_idx = 0 if direction > 0 else len(clusters) - 1
            else:
                next_idx = self._error_nav_index + direction

            if 0 <= next_idx < len(clusters):
                self._error_nav_index = next_idx
                self._focus_error_cluster(clusters[next_idx])
                self._update_filter_banner()
                self._set_status(f"Error {next_idx + 1} of {len(clusters)} on page {self.image_index}")
                return

            # Stepped past first/last error on this page -> move to next/prev error page
            target_page = self._find_next_error_page(direction, filter_type)
            if target_page is not None:
                self.go_to_page(target_page)
                new_clusters = self._current_error_clusters
                if new_clusters:
                    self._error_nav_index = 0 if direction > 0 else len(new_clusters) - 1
                    self._focus_error_cluster(new_clusters[self._error_nav_index])
                    self._update_filter_banner()
                    self._set_status(
                        f"Error {self._error_nav_index + 1} of {len(new_clusters)} on page {self.image_index}"
                    )
                return

            # Only this page has errors -> wrap within page
            self._error_nav_index = 0 if direction > 0 else len(clusters) - 1
            self._focus_error_cluster(clusters[self._error_nav_index])
            self._update_filter_banner()
            self._set_status(f"Error {self._error_nav_index + 1} of {len(clusters)} on page {self.image_index}")
            return

        # Current page has 0 errors -> jump straight to the next/prev error page
        target_page = self._find_next_error_page(direction, filter_type)
        if target_page is not None:
            self.go_to_page(target_page)
            new_clusters = self._current_error_clusters
            if new_clusters:
                self._error_nav_index = 0 if direction > 0 else len(new_clusters) - 1
                self._focus_error_cluster(new_clusters[self._error_nav_index])
                self._update_filter_banner()
                self._set_status(
                    f"Error {self._error_nav_index + 1} of {len(new_clusters)} on page {self.image_index}"
                )
        else:
            self._set_status(f"No errors found ({self._filter_display_names.get(filter_type, filter_type)})")

    def _find_next_error_page(self, direction, filter_type):
        """
        Return the next page index in `direction` (+1 or -1, wrapping around)
        that has at least one error for `filter_type`, or None if no other page has errors.
        """
        for step in range(1, self.num_pages):
            candidate = (self.image_index + direction * step) % self.num_pages
            if self.image_processor.page_has_filter_errors(candidate, filter_type):
                return candidate
        return None
