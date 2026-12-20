"""
CheatMusic (.cmusic) portable archive format.

A .cmusic file is a standard ZIP archive containing:
  - annotations.json : UTF-8 JSON (DEFLATED) with all sheet metadata, colors,
                       staff lines, clefs, barlines, notes, accidentals, and regions.
  - images/page_<i>.png : Color page images (STORED, already PNG-compressed).
  - bw/page_<i>.png     : Binary thresholded page images (STORED, already PNG-compressed).

Because it uses only standard ZIP + JSON + PNG, any desktop or mobile app
(Flutter, React Native, Swift, Kotlin, Web) can read and edit .cmusic files
without Python or pickle.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
import os
import pickle
import re
import zipfile
import cv2 as cv
import numpy as np
from PIL import Image

from FeatureObject import Feature
from ImageProcces import ImageProcessing
from Note import Note
from Region import Region
from StaffLine import StaffLine
from settings_manager import get_colors_file_path, get_work_dir

FORMAT_VERSION = 1
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _to_jsonable(val):
    """Recursively convert numpy scalars/arrays and tuples into JSON-serializable Python types."""
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, np.bool_):
        return bool(val)
    if isinstance(val, np.integer):
        return int(val)
    if isinstance(val, np.floating):
        return float(val)
    if isinstance(val, np.ndarray):
        return val.tolist()
    if isinstance(val, (list, tuple)):
        return [_to_jsonable(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _to_jsonable(v) for k, v in val.items()}
    return val


def _pt_list(pt):
    if pt is None:
        return None
    return [_to_jsonable(pt[0]), _to_jsonable(pt[1])]


def _serialize_feature(feat):
    return {
        "topleft": _pt_list(feat.topleft),
        "bottomright": _pt_list(feat.bottomright),
        "center": _pt_list(feat.center),
        "type": str(getattr(feat, "type", "")),
        "letter": str(getattr(feat, "letter", "")),
        "accidental": str(getattr(feat, "accidental", "")),
    }


def _deserialize_feature(d):
    tl = list(d["topleft"])
    br = list(d["bottomright"])
    feat = Feature(tl, br, d.get("type", ""))
    if d.get("center") is not None:
        feat.center = list(d["center"])
    feat.letter = d.get("letter", "")
    feat.accidental = d.get("accidental", "")
    return feat


def _serialize_note(note):
    return {
        "topleft": _pt_list(note.topleft),
        "bottomright": _pt_list(note.bottomright),
        "center": _pt_list(note.center),
        "letter": str(getattr(note, "letter", "")),
        "accidental": str(getattr(note, "accidental", "")),
        "note_type": _to_jsonable(getattr(note, "note_type", "quarter")),
        "auto_extended": bool(getattr(note, "auto_extended", False)),
        "is_on_line": None if getattr(note, "is_on_line", None) is None else bool(note.is_on_line),
    }


def _deserialize_note(d):
    tl = list(d["topleft"])
    br = list(d["bottomright"])
    note_type = d.get("note_type", d.get("is_half_note", "quarter"))
    note = Note(
        tl,
        br,
        note_type,
        auto_extended=bool(d.get("auto_extended", False)),
        is_on_line=d.get("is_on_line", None),
    )
    if d.get("center") is not None:
        note.center = list(d["center"])
    note.letter = d.get("letter", "")
    note.accidental = d.get("accidental", "")
    return note


def _serialize_staff_line(sl):
    return {
        "topleft": _pt_list(sl.topleft),
        "bottomright": _pt_list(sl.bottomright),
        "center": _pt_list(sl.center),
        "slope": _to_jsonable(getattr(sl, "slope", 0)),
        "y_intercept": _to_jsonable(getattr(sl, "y_intercept", 0)),
        "is_on_line": bool(getattr(sl, "is_on_line", False)),
        "letter": str(getattr(sl, "letter", "")),
        "accidental": str(getattr(sl, "accidental", "")),
    }


def _deserialize_staff_line(d):
    """Reconstruct StaffLine directly without extend_line clamping drift."""
    sl = StaffLine.__new__(StaffLine)
    sl.topleft = list(d["topleft"])
    sl.bottomright = list(d["bottomright"])
    sl.type = "staff_line"
    if d.get("center") is not None:
        sl.center = list(d["center"])
    else:
        sl.center = [
            round((sl.topleft[0] + sl.bottomright[0]) / 2),
            round((sl.topleft[1] + sl.bottomright[1]) / 2),
        ]
    sl.slope = d.get("slope", 0)
    sl.y_intercept = d.get("y_intercept", 0)
    sl.is_on_line = bool(d.get("is_on_line", False))
    sl.letter = d.get("letter", "")
    sl.accidental = d.get("accidental", "")
    return sl


def _serialize_region(reg, note_id_to_idx, acc_id_to_idx):
    note_indices = []
    for n in getattr(reg, "notes", None) or []:
        idx = note_id_to_idx.get(id(n))
        if idx is not None:
            note_indices.append(idx)
    acc_indices = []
    for a in getattr(reg, "accidentals", None) or []:
        idx = acc_id_to_idx.get(id(a))
        if idx is not None:
            acc_indices.append(idx)
    out = {
        "topleft": _pt_list(reg.topleft),
        "bottomright": _pt_list(reg.bottomright),
        "clef": str(getattr(reg, "clef", "")),
        "note_indices": note_indices,
        "accidental_indices": acc_indices,
    }
    sl_groups = getattr(reg, "staff_line_groups", None)
    if sl_groups:
        out["staff_line_groups"] = _to_jsonable(sl_groups)
    return out


def _deserialize_region(d, page_notes, page_accs):
    tl = tuple(d["topleft"])
    br = tuple(d["bottomright"])
    reg = Region(tl, br, d.get("clef", ""))
    reg.staff_line_groups = d.get("staff_line_groups") or []

    if page_notes is not None and "note_indices" in d:
        n_len = len(page_notes)
        reg.notes = [page_notes[idx] for idx in d["note_indices"] if 0 <= idx < n_len]
    else:
        reg.notes = []

    if page_accs is not None and "accidental_indices" in d:
        a_len = len(page_accs)
        reg.accidentals = [page_accs[idx] for idx in d["accidental_indices"] if 0 <= idx < a_len]
    else:
        reg.accidentals = []

    return reg


def _serialize_feature_list(items, serializer):
    if items is None:
        return None
    return [serializer(x) for x in items]


def _is_encoded_png_buffer(arr):
    """Return True if arr is already a 1D uint8 PNG buffer (as stored in compressed .pkl files)."""
    if arr is None:
        return False
    if isinstance(arr, (bytes, bytearray)):
        return bytes(arr[:8]) == _PNG_MAGIC
    if isinstance(arr, np.ndarray) and arr.ndim == 1 and arr.dtype == np.uint8 and arr.size >= 8:
        return arr[:8].tobytes() == _PNG_MAGIC
    return False


def _encode_image_to_png_bytes(arr, compression=3):
    """Return PNG bytes for either an already-encoded PNG buffer or a decoded OpenCV ndarray."""
    if arr is None:
        return None
    if _is_encoded_png_buffer(arr):
        return arr.tobytes() if isinstance(arr, np.ndarray) else bytes(arr)
    ok, buf = cv.imencode(".png", arr, [int(cv.IMWRITE_PNG_COMPRESSION), int(compression)])
    if not ok:
        raise RuntimeError("Failed to encode image to PNG")
    return buf.tobytes()


def build_annotations_dict(ip, file_name, has_color_flags=None, has_bw_flags=None, page_indices=None):
    """Build the JSON-serializable annotations dictionary from an ImageProcessing instance."""
    indices = list(range(int(ip.num_pages))) if page_indices is None else [int(i) for i in page_indices]
    num_pages = len(indices)
    pages = []
    for new_idx, i in enumerate(indices):
        page_notes = ip.notes[i] if ip.notes and i < len(ip.notes) else None
        page_accs = ip.accidentals[i] if ip.accidentals and i < len(ip.accidentals) else None
        note_id_to_idx = {id(n): idx for idx, n in enumerate(page_notes)} if page_notes else {}
        acc_id_to_idx = {id(a): idx for idx, a in enumerate(page_accs)} if page_accs else {}

        page_regions = ip.regions[i] if ip.regions and i < len(ip.regions) else None
        serialized_regions = (
            [_serialize_region(r, note_id_to_idx, acc_id_to_idx) for r in page_regions]
            if page_regions is not None
            else None
        )

        has_color = (
            has_color_flags[new_idx]
            if has_color_flags is not None
            else (bool(ip.images) and i < len(ip.images) and ip.images[i] is not None)
        )
        has_bw = (
            has_bw_flags[new_idx]
            if has_bw_flags is not None
            else (bool(ip.bw_images) and i < len(ip.bw_images) and ip.bw_images[i] is not None)
        )

        pages.append({
            "index": new_idx,
            "image": f"images/page_{new_idx}.png" if has_color else None,
            "bw_image": f"bw/page_{new_idx}.png" if has_bw else None,
            "staff_lines": _serialize_feature_list(
                ip.staff_lines[i] if ip.staff_lines and i < len(ip.staff_lines) else None,
                _serialize_staff_line,
            ),
            "treble_clefs": _serialize_feature_list(
                ip.treble_clefs[i] if ip.treble_clefs and i < len(ip.treble_clefs) else None,
                _serialize_feature,
            ),
            "bass_clefs": _serialize_feature_list(
                ip.bass_clefs[i] if ip.bass_clefs and i < len(ip.bass_clefs) else None,
                _serialize_feature,
            ),
            "barlines": _serialize_feature_list(
                ip.barlines[i] if ip.barlines and i < len(ip.barlines) else None,
                _serialize_feature,
            ),
            "accidentals": _serialize_feature_list(page_accs, _serialize_feature),
            "notes": _serialize_feature_list(page_notes, _serialize_note),
            "regions": serialized_regions,
        })

    letter_colors = {
        str(k): [int(c) for c in v]
        for k, v in (getattr(ip, "letter_colors", None) or {}).items()
    }
    type_colors = {
        str(k): [int(c) for c in v]
        for k, v in (getattr(ip, "type_colors", None) or {}).items()
    }

    src_widths = ip.image_widths or []
    src_heights = ip.image_heights or []
    out_widths = [int(src_widths[i]) if i < len(src_widths) else 0 for i in indices]
    out_heights = [int(src_heights[i]) if i < len(src_heights) else 0 for i in indices]

    return {
        "format_version": FORMAT_VERSION,
        "file_name": str(file_name or ""),
        "num_pages": num_pages,
        "image_widths": out_widths,
        "image_heights": out_heights,
        "letter_colors": letter_colors,
        "type_colors": type_colors,
        "interpret_treble_as_alto": bool(getattr(ip, "interpret_treble_as_alto", False)),
        "interpret_bass_as_tenor": bool(getattr(ip, "interpret_bass_as_tenor", False)),
        "pages": pages,
    }


def save_cmusic(path, ip, file_name, progress_cb=None, png_compression=3):
    """
    Save an ImageProcessing instance and file_name to a .cmusic ZIP archive.

    progress_cb(completed, total), if provided, is called as each page finishes PNG encoding.
    """
    num_pages = int(ip.num_pages)
    color_pngs = [None] * num_pages
    bw_pngs = [None] * num_pages

    def _encode_page(idx):
        c_arr = ip.images[idx] if ip.images and idx < len(ip.images) else None
        b_arr = ip.bw_images[idx] if ip.bw_images and idx < len(ip.bw_images) else None
        return idx, _encode_image_to_png_bytes(c_arr, png_compression), _encode_image_to_png_bytes(b_arr, png_compression)

    if num_pages > 1:
        orig_cv_threads = cv.getNumThreads()
        cv.setNumThreads(1)
        try:
            workers = min(num_pages, max(2, os.cpu_count() or 4))
            completed = 0
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(_encode_page, i) for i in range(num_pages)]
                for fut in as_completed(futures):
                    idx, c_bytes, b_bytes = fut.result()
                    color_pngs[idx] = c_bytes
                    bw_pngs[idx] = b_bytes
                    completed += 1
                    if progress_cb is not None:
                        progress_cb(completed, num_pages)
        finally:
            cv.setNumThreads(orig_cv_threads)
    elif num_pages == 1:
        _, c_bytes, b_bytes = _encode_page(0)
        color_pngs[0] = c_bytes
        bw_pngs[0] = b_bytes
        if progress_cb is not None:
            progress_cb(1, 1)

    annotations = build_annotations_dict(
        ip,
        file_name,
        has_color_flags=[b is not None for b in color_pngs],
        has_bw_flags=[b is not None for b in bw_pngs],
    )
    json_bytes = json.dumps(annotations, separators=(",", ":")).encode("utf-8")

    out_dir = os.path.dirname(os.path.abspath(path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    tmp_path = path + ".tmp"
    try:
        with zipfile.ZipFile(tmp_path, "w") as zf:
            zf.writestr("annotations.json", json_bytes, compress_type=zipfile.ZIP_DEFLATED)
            for i in range(num_pages):
                if color_pngs[i] is not None:
                    zf.writestr(f"images/page_{i}.png", color_pngs[i], compress_type=zipfile.ZIP_STORED)
                if bw_pngs[i] is not None:
                    zf.writestr(f"bw/page_{i}.png", bw_pngs[i], compress_type=zipfile.ZIP_STORED)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def save_cmusic_page_ranges(ip, ranges, out_dir, base_name, progress_cb=None, png_compression=3):
    """
    Split an in-memory ImageProcessing instance into multiple .cmusic archives
    using inclusive 0-based (start, end) page ranges.

    Saves files as <out_dir>/<base_name>_1.cmusic, <base_name>_2.cmusic, ...
    Returns the list of created .cmusic file paths.
    """
    num_pages = int(ip.num_pages)
    if num_pages <= 0:
        raise ValueError("No pages to split")
    if not ranges:
        raise ValueError("No page ranges provided")

    normalized_ranges = []
    unique_pages = set()
    for start, end in ranges:
        s = int(start)
        e = int(end)
        if e < s:
            s, e = e, s
        if s < 0 or e >= num_pages:
            raise ValueError(
                f"Page range {s}-{e} is out of bounds for document with {num_pages} page(s) (0..{num_pages - 1})"
            )
        normalized_ranges.append((s, e))
        unique_pages.update(range(s, e + 1))

    sorted_unique = sorted(unique_pages)
    color_pngs = {}
    bw_pngs = {}

    def _encode_page(idx):
        c_arr = ip.images[idx] if ip.images and idx < len(ip.images) else None
        b_arr = ip.bw_images[idx] if ip.bw_images and idx < len(ip.bw_images) else None
        return idx, _encode_image_to_png_bytes(c_arr, png_compression), _encode_image_to_png_bytes(b_arr, png_compression)

    total_encode = len(sorted_unique)
    if total_encode > 1:
        orig_cv_threads = cv.getNumThreads()
        cv.setNumThreads(1)
        try:
            workers = min(total_encode, max(2, os.cpu_count() or 4))
            completed = 0
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(_encode_page, i) for i in sorted_unique]
                for fut in as_completed(futures):
                    idx, c_bytes, b_bytes = fut.result()
                    color_pngs[idx] = c_bytes
                    bw_pngs[idx] = b_bytes
                    completed += 1
                    if progress_cb is not None:
                        progress_cb(completed, total_encode)
        finally:
            cv.setNumThreads(orig_cv_threads)
    elif total_encode == 1:
        idx, c_bytes, b_bytes = _encode_page(sorted_unique[0])
        color_pngs[idx] = c_bytes
        bw_pngs[idx] = b_bytes
        if progress_cb is not None:
            progress_cb(1, 1)

    safe_base = re.sub(r'[\\/:*?"<>|]+', "_", str(base_name or "untitled").strip()).strip(".") or "untitled"
    os.makedirs(out_dir, exist_ok=True)

    saved_paths = []
    for part_idx, (start, end) in enumerate(normalized_ranges, start=1):
        page_slice = list(range(start, end + 1))
        part_stem = f"{safe_base}_{part_idx}"
        out_path = os.path.join(out_dir, f"{part_stem}.cmusic")

        has_color_flags = [color_pngs.get(p) is not None for p in page_slice]
        has_bw_flags = [bw_pngs.get(p) is not None for p in page_slice]
        annotations = build_annotations_dict(
            ip,
            part_stem,
            has_color_flags=has_color_flags,
            has_bw_flags=has_bw_flags,
            page_indices=page_slice,
        )
        json_bytes = json.dumps(annotations, separators=(",", ":")).encode("utf-8")

        tmp_path = out_path + ".tmp"
        try:
            with zipfile.ZipFile(tmp_path, "w") as zf:
                zf.writestr("annotations.json", json_bytes, compress_type=zipfile.ZIP_DEFLATED)
                for new_idx, old_idx in enumerate(page_slice):
                    c_bytes = color_pngs.get(old_idx)
                    b_bytes = bw_pngs.get(old_idx)
                    if c_bytes is not None:
                        zf.writestr(f"images/page_{new_idx}.png", c_bytes, compress_type=zipfile.ZIP_STORED)
                    if b_bytes is not None:
                        zf.writestr(f"bw/page_{new_idx}.png", b_bytes, compress_type=zipfile.ZIP_STORED)
            os.replace(tmp_path, out_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

        saved_paths.append(out_path)

    return saved_paths


def load_cmusic(path, work_dir, write_sheet_jpgs=True):
    """
    Load a .cmusic ZIP archive and return (image_processor, file_name).

    Reconstructs all Feature/Note/StaffLine/Region objects, decodes images in parallel,
    and writes SheetsMusic/page<i>.jpg into work_dir when write_sheet_jpgs is True.
    """
    with zipfile.ZipFile(path, "r") as zf:
        raw_json = zf.read("annotations.json")
        data = json.loads(raw_json.decode("utf-8"))

        num_pages = int(data["num_pages"])
        pages_data = data.get("pages") or []
        raw_color_bytes = [None] * num_pages
        raw_bw_bytes = [None] * num_pages
        namelist = set(zf.namelist())
        for i in range(num_pages):
            p_info = pages_data[i] if i < len(pages_data) else {}
            c_name = p_info.get("image")
            b_name = p_info.get("bw_image")
            if c_name and c_name in namelist:
                raw_color_bytes[i] = zf.read(c_name)
            if b_name and b_name in namelist:
                raw_bw_bytes[i] = zf.read(b_name)

    base_name = os.path.basename(path)
    file_name = base_name[:-7] if base_name.lower().endswith(".cmusic") else os.path.splitext(base_name)[0]

    ip = ImageProcessing.__new__(ImageProcessing)
    ip.dirname = work_dir
    ip.filename = path
    ip.num_pages = num_pages
    ip.image_widths = [int(w) for w in (data.get("image_widths") or [0] * num_pages)]
    ip.image_heights = [int(h) for h in (data.get("image_heights") or [0] * num_pages)]

    default_letter_colors = {
        "a": (182, 58, 103),
        "b": (160, 66, 216),
        "c": (62, 47, 246),
        "d": (41, 152, 254),
        "e": (1, 224, 255),
        "f": (52, 202, 119),
        "g": (136, 151, 1),
    }
    default_type_colors = {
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
    raw_lc = data.get("letter_colors")
    ip.letter_colors = (
        {str(k): tuple(int(c) for c in v) for k, v in raw_lc.items()}
        if raw_lc
        else default_letter_colors
    )
    raw_tc = data.get("type_colors")
    ip.type_colors = (
        {str(k): tuple(int(c) for c in v) for k, v in raw_tc.items()}
        if raw_tc
        else default_type_colors
    )

    ip.interpret_treble_as_alto = bool(data.get("interpret_treble_as_alto", False))
    ip.interpret_bass_as_tenor = bool(data.get("interpret_bass_as_tenor", False))

    ip.staff_lines = [None] * num_pages
    ip.treble_clefs = [None] * num_pages
    ip.bass_clefs = [None] * num_pages
    ip.barlines = [None] * num_pages
    ip.barlines_2d = [None] * num_pages
    ip.accidentals = [None] * num_pages
    ip.notes = [None] * num_pages
    ip.regions = [None] * num_pages
    ip.all_clefs = [None] * num_pages

    ip.images_filenames = []
    ip.annotated_images_filenames = []
    ip.images = [None] * num_pages
    ip.gray_images = [None] * num_pages
    ip.bw_images = [None] * num_pages

    if write_sheet_jpgs and work_dir:
        os.makedirs(os.path.join(work_dir, "SheetsMusic", "Annotated"), exist_ok=True)
    for i in range(num_pages):
        ip.images_filenames.append(os.path.join(work_dir, "SheetsMusic", f"page{i}.jpg"))
        ip.annotated_images_filenames.append(os.path.join(work_dir, "SheetsMusic", "Annotated", f"annotated{i}.png"))

    ip.array_types_dict = {
        "treble_clef": ip.treble_clefs,
        "bass_clef": ip.bass_clefs,
        "barline": ip.barlines,
        "double_flat": ip.accidentals,
        "flat": ip.accidentals,
        "natural": ip.accidentals,
        "sharp": ip.accidentals,
        "double_sharp": ip.accidentals,
        "note": ip.notes,
        "staff_line": ip.staff_lines,
    }
    ip._eye_comfort_cache = {}
    ip._morph_cache = {}
    ip._half_gray_cache = {}

    # Reconstruct feature objects
    for i in range(num_pages):
        p_info = pages_data[i] if i < len(pages_data) else {}
        if p_info.get("staff_lines") is not None:
            ip.staff_lines[i] = [_deserialize_staff_line(d) for d in p_info["staff_lines"]]
        if p_info.get("treble_clefs") is not None:
            ip.treble_clefs[i] = [_deserialize_feature(d) for d in p_info["treble_clefs"]]
        if p_info.get("bass_clefs") is not None:
            ip.bass_clefs[i] = [_deserialize_feature(d) for d in p_info["bass_clefs"]]
        if p_info.get("barlines") is not None:
            ip.barlines[i] = [_deserialize_feature(d) for d in p_info["barlines"]]
        if p_info.get("accidentals") is not None:
            ip.accidentals[i] = [_deserialize_feature(d) for d in p_info["accidentals"]]
        if p_info.get("notes") is not None:
            ip.notes[i] = [_deserialize_note(d) for d in p_info["notes"]]
        if p_info.get("regions") is not None:
            ip.regions[i] = [
                _deserialize_region(r, ip.notes[i], ip.accidentals[i])
                for r in p_info["regions"]
            ]

    # Decode PNG images in parallel
    def _decode_page(i):
        c_bytes = raw_color_bytes[i]
        b_bytes = raw_bw_bytes[i]
        img = None
        gray = None
        bw = None
        if c_bytes is not None:
            arr = np.frombuffer(c_bytes, dtype=np.uint8)
            img = cv.imdecode(arr, cv.IMREAD_COLOR)
            if img is not None:
                gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
                if write_sheet_jpgs and work_dir:
                    cv.imwrite(ip.images_filenames[i], img)
                if ip.image_heights[i] == 0:
                    ip.image_heights[i] = img.shape[0]
                if ip.image_widths[i] == 0:
                    ip.image_widths[i] = img.shape[1]
        elif work_dir and os.path.exists(ip.images_filenames[i]):
            img = cv.imread(ip.images_filenames[i], cv.IMREAD_COLOR)
            if img is not None:
                gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)

        if b_bytes is not None:
            b_arr = np.frombuffer(b_bytes, dtype=np.uint8)
            bw = cv.imdecode(b_arr, cv.IMREAD_GRAYSCALE)
        elif gray is not None:
            bw = cv.threshold(gray, 210, 255, cv.THRESH_BINARY)[1]

        ip.images[i] = img
        ip.gray_images[i] = gray
        ip.bw_images[i] = bw

    if num_pages > 1:
        orig_cv_threads = cv.getNumThreads()
        cv.setNumThreads(1)
        try:
            workers = min(num_pages, max(2, os.cpu_count() or 4))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                list(executor.map(_decode_page, range(num_pages)))
        finally:
            cv.setNumThreads(orig_cv_threads)
    elif num_pages == 1:
        _decode_page(0)

    # Rebuild derived per-page structures (all_clefs, barlines_2d)
    for i in range(num_pages):
        if ip.treble_clefs[i] or ip.bass_clefs[i]:
            try:
                ip.sort_clefs(i)
            except Exception:
                pass
        if ip.barlines[i]:
            try:
                ip.sort_barlines(i)
            except Exception:
                pass

    return ip, file_name


def convert_pkl_to_cmusic(pkl_path, cmusic_path=None):
    """
    Convert a legacy .pkl file directly into a .cmusic archive without requiring Tk.

    For compressed .pkl files whose images are already PNG-encoded 1D uint8 arrays,
    the raw PNG bytes are copied straight into the ZIP without decoding/re-encoding.
    Returns the written cmusic_path.
    """
    if cmusic_path is None:
        cmusic_path = os.path.splitext(pkl_path)[0] + ".cmusic"
    with open(pkl_path, "rb") as f:
        ip = pickle.load(f)
    file_name = os.path.splitext(os.path.basename(pkl_path))[0]
    save_cmusic(cmusic_path, ip, file_name)
    return cmusic_path


def combine_cmusic_files(cmusic_paths, output_path=None):
    """
    Append multiple .cmusic archives in order and save as a single combined .cmusic file.

    By default, saves alongside the first input file with '_combined' appended to its stem
    (e.g. 'song.cmusic' + 'song2.cmusic' -> 'song_combined.cmusic').
    Copies PNG bytes directly between ZIP archives without decoding or re-encoding.
    """
    paths = [p for p in cmusic_paths if p]
    if len(paths) < 2:
        raise ValueError("combine_cmusic_files requires at least 2 .cmusic files")

    first_path = paths[0]
    if output_path is None:
        stem, ext = os.path.splitext(first_path)
        output_path = f"{stem}_combined{ext or '.cmusic'}"

    combined_pages = []
    combined_widths = []
    combined_heights = []
    first_meta = None

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    tmp_path = output_path + ".tmp"

    try:
        with zipfile.ZipFile(tmp_path, "w") as out_zf:
            next_page_idx = 0
            for src_path in paths:
                with zipfile.ZipFile(src_path, "r") as src_zf:
                    src_data = json.loads(src_zf.read("annotations.json").decode("utf-8"))
                    if first_meta is None:
                        first_meta = src_data
                    src_names = set(src_zf.namelist())
                    src_num_pages = int(src_data.get("num_pages", 0))
                    src_pages = src_data.get("pages") or []
                    src_widths = src_data.get("image_widths") or [0] * src_num_pages
                    src_heights = src_data.get("image_heights") or [0] * src_num_pages

                    for i in range(src_num_pages):
                        p_info = dict(src_pages[i]) if i < len(src_pages) else {}
                        new_idx = next_page_idx
                        next_page_idx += 1

                        c_name = p_info.get("image")
                        b_name = p_info.get("bw_image")
                        new_c_name = None
                        new_b_name = None

                        if c_name and c_name in src_names:
                            new_c_name = f"images/page_{new_idx}.png"
                            out_zf.writestr(new_c_name, src_zf.read(c_name), compress_type=zipfile.ZIP_STORED)
                        if b_name and b_name in src_names:
                            new_b_name = f"bw/page_{new_idx}.png"
                            out_zf.writestr(new_b_name, src_zf.read(b_name), compress_type=zipfile.ZIP_STORED)

                        p_info["index"] = new_idx
                        p_info["image"] = new_c_name
                        p_info["bw_image"] = new_b_name
                        combined_pages.append(p_info)
                        combined_widths.append(int(src_widths[i]) if i < len(src_widths) else 0)
                        combined_heights.append(int(src_heights[i]) if i < len(src_heights) else 0)

            base_file_name = (
                (first_meta or {}).get("file_name")
                or os.path.splitext(os.path.basename(first_path))[0]
            )
            combined_annotations = {
                "format_version": FORMAT_VERSION,
                "file_name": f"{base_file_name}_combined",
                "num_pages": len(combined_pages),
                "image_widths": combined_widths,
                "image_heights": combined_heights,
                "letter_colors": (first_meta or {}).get("letter_colors") or {},
                "type_colors": (first_meta or {}).get("type_colors") or {},
                "interpret_treble_as_alto": bool((first_meta or {}).get("interpret_treble_as_alto", False)),
                "interpret_bass_as_tenor": bool((first_meta or {}).get("interpret_bass_as_tenor", False)),
                "pages": combined_pages,
            }
            json_bytes = json.dumps(combined_annotations, separators=(",", ":")).encode("utf-8")
            out_zf.writestr("annotations.json", json_bytes, compress_type=zipfile.ZIP_DEFLATED)

        os.replace(tmp_path, output_path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise

    return output_path


_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(name):
    """
    Sanitize a filename stem (without extension) so it is valid on Windows, macOS, and Linux.
    Removes invalid characters, control chars, trailing dots/spaces, and Windows reserved names.
    """
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = "untitled"
    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def _parse_page_spec(spec_str):
    """
    Parse a page spec like '0-3', '5', '4-8 OVERLAP_ALLOW', or '14-27 LAST_PAGE_REMOVE'.
    Returns (start_page, end_page, overlap_allow, last_page_remove).
    """
    raw = (spec_str or "").strip()
    if not raw:
        raise ValueError("Empty page specification")
    overlap_allow = False
    if re.search(r"\bOVERLAP_ALLOW\b", raw, re.IGNORECASE):
        overlap_allow = True
        raw = re.sub(r"\bOVERLAP_ALLOW\b", "", raw, flags=re.IGNORECASE).strip()

    last_page_remove = False
    if re.search(r"\bLAST_PAGE_REMOVE\b", raw, re.IGNORECASE):
        last_page_remove = True
        raw = re.sub(r"\bLAST_PAGE_REMOVE\b", "", raw, flags=re.IGNORECASE).strip()

    m = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+))?", raw)
    if not m:
        raise ValueError(f"Invalid page range syntax: {spec_str!r}")
    start_p = int(m.group(1))
    end_p = int(m.group(2)) if m.group(2) is not None else start_p
    if end_p < start_p:
        raise ValueError(f"End page ({end_p}) is less than start page ({start_p}) in {spec_str!r}")
    return start_p, end_p, overlap_allow, last_page_remove


def _read_split_csv(csv_path):
    """
    Read a 3-column CSV/TSV file (.cmusic, pages, new filename) and return an ordered
    list of (src_cmusic_path, [(row_num, start, end, overlap_allow, new_name), ...]).
    """
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        lines = f.readlines()

    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty:
        return []

    # Auto-detect tab vs comma delimiter (Google Sheets/Excel copies use tabs)
    delimiter = "\t" if any("\t" in ln for ln in non_empty) else ","
    reader = csv.reader(lines, delimiter=delimiter)

    grouped = {}
    order = []
    for row_num, row in enumerate(reader, 1):
        if not row or all(not c.strip() for c in row):
            continue
        if len(row) < 3:
            raise ValueError(f"CSV row {row_num} has fewer than 3 columns: {row!r}")
        src_path = row[0].strip().strip('"').strip("'")
        page_spec = row[1].strip()
        new_name = row[2].strip()

        # Skip optional header row (column 2 of a real data row always starts with a page number)
        if row_num == 1 and not re.match(r"^\d", page_spec):
            print(f"Skipping header row {row_num}: {row}")
            continue

        if not src_path or not page_spec or not new_name:
            raise ValueError(f"CSV row {row_num} has empty required field(s): {row!r}")

        start_p, end_p, overlap_allow, last_page_remove = _parse_page_spec(page_spec)
        if src_path not in grouped:
            grouped[src_path] = []
            order.append(src_path)
        grouped[src_path].append((row_num, start_p, end_p, overlap_allow, last_page_remove, new_name))

    return [(p, grouped[p]) for p in order]


def split_cmusic_from_csv(csv_path):
    """
    Split .cmusic archives according to a 3-column CSV/TSV (source .cmusic, pages, new filename).

    - Validates page bounds and disallows page overlap unless overlapping entries specify OVERLAP_ALLOW.
    - Warns if any pages in a source .cmusic are skipped.
    - Copies raw PNG bytes directly between ZIP archives (lossless & fast).
    - Sanitizes output filenames for cross-OS safety and sets annotations.json file_name to match.
    - Places split files in a subfolder named after the original .cmusic stem.
    - Deletes the original unsplit .cmusic file only after all its splits succeed.
    - Prints every step and a final total count of split pages.
    """
    print(f"=== Split .cmusic from CSV: {csv_path} ===")
    if not os.path.isfile(csv_path):
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    groups = _read_split_csv(csv_path)
    total_jobs = sum(len(entries) for _, entries in groups)
    print(f"Loaded {len(groups)} source .cmusic file(s) with {total_jobs} split target(s).")

    total_split_pages = 0
    total_files_created = 0
    total_sources_deleted = 0
    failed_sources = []

    for src_idx, (src_path, entries) in enumerate(groups, 1):
        print(f"\n[{src_idx}/{len(groups)}] Processing: {src_path}")
        if not os.path.isfile(src_path):
            print(f"  ERROR: Source .cmusic file not found — skipping: {src_path}")
            failed_sources.append((src_path, "File not found"))
            continue

        try:
            with zipfile.ZipFile(src_path, "r") as src_zf:
                src_data = json.loads(src_zf.read("annotations.json").decode("utf-8"))
                src_names = set(src_zf.namelist())
                src_num_pages = int(src_data.get("num_pages", 0))
                src_pages = src_data.get("pages") or []
                src_widths = src_data.get("image_widths") or [0] * src_num_pages
                src_heights = src_data.get("image_heights") or [0] * src_num_pages
                print(f"  Opened source archive: {src_num_pages} page(s) (valid indices 0..{max(0, src_num_pages - 1)})")

                # 1. Validate bounds, overlaps, and output filenames BEFORE writing anything
                page_owners = {}  # page_idx -> (row_num, overlap_allow, new_name)
                validated_entries = []
                seen_out_names = set()
                has_last_page_remove = False

                for row_num, start_p, end_p, overlap_allow, last_page_remove, raw_name in entries:
                    if last_page_remove:
                        has_last_page_remove = True
                    if start_p < 0 or end_p >= src_num_pages:
                        raise ValueError(
                            f"Row {row_num} ({raw_name!r}): page range {start_p}-{end_p} is out of bounds "
                            f"for {src_num_pages} page(s) (valid: 0..{src_num_pages - 1})"
                        )
                    for p in range(start_p, end_p + 1):
                        if p in page_owners:
                            prev_row, prev_allow, prev_name = page_owners[p]
                            if not (overlap_allow or prev_allow):
                                raise ValueError(
                                    f"Row {row_num} ({raw_name!r}) overlaps page {p} with row {prev_row} ({prev_name!r}) "
                                    f"without OVERLAP_ALLOW"
                                )
                        page_owners[p] = (row_num, overlap_allow, raw_name)

                    stem_input = raw_name[:-7] if raw_name.lower().endswith(".cmusic") else raw_name
                    safe_stem = sanitize_filename(stem_input)
                    if safe_stem != stem_input.strip():
                        print(f"  Sanitized filename (row {row_num}): {stem_input!r} -> {safe_stem!r}")
                    if safe_stem.lower() in seen_out_names:
                        raise ValueError(f"Row {row_num}: duplicate output filename {safe_stem!r} in same folder")
                    seen_out_names.add(safe_stem.lower())
                    validated_entries.append((row_num, start_p, end_p, overlap_allow, safe_stem))

                # 2. Warn about any skipped pages (note trailing skipped page when LAST_PAGE_REMOVE is set)
                covered_pages = set(page_owners.keys())
                skipped_pages = sorted(set(range(src_num_pages)) - covered_pages)
                if skipped_pages:
                    if has_last_page_remove and skipped_pages == [src_num_pages - 1]:
                        print(f"  Note: Trailing page {skipped_pages[0]} intentionally omitted (LAST_PAGE_REMOVE).")
                    else:
                        print(f"  WARNING: Skipped {len(skipped_pages)} page(s) in {os.path.basename(src_path)}: {skipped_pages}")

                # 3. Create output directory named after original .cmusic filename stem
                src_base = os.path.basename(src_path)
                src_stem = src_base[:-7] if src_base.lower().endswith(".cmusic") else os.path.splitext(src_base)[0]
                safe_folder_name = sanitize_filename(src_stem)
                out_dir = os.path.join(os.path.dirname(os.path.abspath(src_path)), safe_folder_name)
                os.makedirs(out_dir, exist_ok=True)
                print(f"  Output folder: {out_dir}")

                # 4. Write each split .cmusic file atomically (direct PNG byte copy)
                file_split_pages = 0
                for entry_idx, (row_num, start_p, end_p, _allow, safe_stem) in enumerate(validated_entries, 1):
                    out_path = os.path.join(out_dir, f"{safe_stem}.cmusic")
                    tmp_path = out_path + ".tmp"
                    page_slice = list(range(start_p, end_p + 1))
                    range_label = f"{start_p}" if start_p == end_p else f"{start_p}-{end_p}"
                    print(f"  [{entry_idx}/{len(validated_entries)}] Creating '{safe_stem}.cmusic' (pages {range_label}, {len(page_slice)} page(s))...")

                    split_pages = []
                    split_widths = []
                    split_heights = []
                    try:
                        with zipfile.ZipFile(tmp_path, "w") as out_zf:
                            for new_idx, old_idx in enumerate(page_slice):
                                p_info = dict(src_pages[old_idx]) if old_idx < len(src_pages) else {}
                                c_name = p_info.get("image")
                                b_name = p_info.get("bw_image")
                                new_c_name = None
                                new_b_name = None

                                if c_name and c_name in src_names:
                                    new_c_name = f"images/page_{new_idx}.png"
                                    out_zf.writestr(new_c_name, src_zf.read(c_name), compress_type=zipfile.ZIP_STORED)
                                if b_name and b_name in src_names:
                                    new_b_name = f"bw/page_{new_idx}.png"
                                    out_zf.writestr(new_b_name, src_zf.read(b_name), compress_type=zipfile.ZIP_STORED)

                                p_info["index"] = new_idx
                                p_info["image"] = new_c_name
                                p_info["bw_image"] = new_b_name
                                split_pages.append(p_info)
                                split_widths.append(int(src_widths[old_idx]) if old_idx < len(src_widths) else 0)
                                split_heights.append(int(src_heights[old_idx]) if old_idx < len(src_heights) else 0)

                            out_annotations = {
                                "format_version": FORMAT_VERSION,
                                "file_name": safe_stem,
                                "num_pages": len(split_pages),
                                "image_widths": split_widths,
                                "image_heights": split_heights,
                                "letter_colors": src_data.get("letter_colors") or {},
                                "type_colors": src_data.get("type_colors") or {},
                                "interpret_treble_as_alto": bool(src_data.get("interpret_treble_as_alto", False)),
                                "interpret_bass_as_tenor": bool(src_data.get("interpret_bass_as_tenor", False)),
                                "pages": split_pages,
                            }
                            json_bytes = json.dumps(out_annotations, separators=(",", ":")).encode("utf-8")
                            out_zf.writestr("annotations.json", json_bytes, compress_type=zipfile.ZIP_DEFLATED)

                        os.replace(tmp_path, out_path)
                    except Exception:
                        if os.path.exists(tmp_path):
                            try:
                                os.remove(tmp_path)
                            except OSError:
                                pass
                        raise

                    file_split_pages += len(page_slice)
                    total_files_created += 1

            # 5. All splits for this source succeeded — delete the original unsplit .cmusic file
            os.remove(src_path)
            total_sources_deleted += 1
            total_split_pages += file_split_pages
            print(f"  Deleted original unsplit file: {src_path}")
            print(f"  Completed {len(validated_entries)} split file(s) ({file_split_pages} page(s) written).")

        except Exception as e:
            print(f"  ERROR processing {src_path}: {e}")
            print(f"  Original file was NOT deleted: {src_path}")
            failed_sources.append((src_path, str(e)))

    print("\n================ SPLIT SUMMARY ================")
    print(f"Source .cmusic files processed & deleted: {total_sources_deleted} / {len(groups)}")
    print(f"New split .cmusic files created:          {total_files_created}")
    print(f"Total number of split pages:              {total_split_pages}")
    if failed_sources:
        print(f"Failed source files ({len(failed_sources)}):")
        for fp, err in failed_sources:
            print(f"  - {fp}: {err}")
    print("===============================================")
    return {
        "sources_deleted": total_sources_deleted,
        "files_created": total_files_created,
        "total_split_pages": total_split_pages,
        "failed_sources": failed_sources,
    }


def _load_letter_colors_from_config():
    """Read user letter colors (A-G BGR tuples) from colors.txt if available."""
    try:
        file_path = get_colors_file_path(legacy_dir=get_work_dir())
    except OSError:
        file_path = os.path.join(get_work_dir(), "colors.txt")
    if not os.path.exists(file_path):
        return None
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        numbers = [int(n) for n in re.findall(r"\d+", content)]
        if any(n < 0 or n > 255 for n in numbers):
            return None
        rgb_tuples = [tuple(numbers[i : i + 3]) for i in range(0, len(numbers), 3)]
        if len(rgb_tuples) != 7:
            return None
        return dict(zip(("a", "b", "c", "d", "e", "f", "g"), rgb_tuples))
    except Exception as exc:
        print(f"Warning: could not read colors from {file_path}: {exc}")
        return None


def _page_has_features(ip, page_idx):
    """Return True if page_idx contains any annotated musical features."""
    for attr in ("notes", "accidentals", "treble_clefs", "bass_clefs", "barlines", "staff_lines"):
        arr = getattr(ip, attr, None)
        if arr and page_idx < len(arr) and arr[page_idx]:
            return True
    return False


def _find_first_feature_page(ip):
    """Return the index of the first page with features, or None if none have features."""
    for i in range(ip.num_pages):
        if _page_has_features(ip, i):
            return i
    return None


def _render_pages_rgb(ip, page_indices, filter_list):
    """Render the given page indices into RGB PIL Images, using threads when >1 page."""
    pages = list(page_indices)
    if not pages:
        return []

    def _render_one(i):
        bgr = ip.draw_image_without_writing(filter_list, i, False, False, False, None, 1)
        return Image.fromarray(cv.cvtColor(bgr, cv.COLOR_BGR2RGB))

    if len(pages) == 1:
        return [_render_one(pages[0])]

    if hasattr(ip, "_ensure_caches"):
        ip._ensure_caches()
    orig_cv_threads = cv.getNumThreads()
    cv.setNumThreads(1)
    try:
        workers = min(len(pages), max(2, os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(_render_one, pages))
    finally:
        cv.setNumThreads(orig_cv_threads)


def generate_files_from_cmusic(cmusic_root):
    """
    Generate/sync adjacent 'CheatMusic PDFs' and 'CheatMusic Cover Images' folders
    from a folder hierarchy of .cmusic files:
      - Mirrors the folder hierarchy of cmusic_root into both output folders.
      - Exports each .cmusic file to '<stem>_cheatmusic.pdf' (score pages only).
      - Exports the first page with features on it as '<stem>.jpg' (full page).
      - Only regenerates a PDF or JPG if missing or older than the .cmusic file.
      - Deletes any PDF or JPG files (and stale empty dirs) with no matching .cmusic file.
    """
    source_root = os.path.abspath(os.path.normpath(cmusic_root))
    if not os.path.isdir(source_root):
        raise FileNotFoundError(f".cmusic folder not found: {source_root}")

    parent_dir = os.path.dirname(source_root)
    pdfs_root = os.path.join(parent_dir, "CheatMusic PDFs")
    covers_root = os.path.join(parent_dir, "CheatMusic Cover Images")
    os.makedirs(pdfs_root, exist_ok=True)
    os.makedirs(covers_root, exist_ok=True)

    print(f"Source .cmusic folder: {source_root}", flush=True)
    print(f"PDF output folder:     {pdfs_root}", flush=True)
    print(f"Cover image folder:    {covers_root}", flush=True)

    letter_colors = _load_letter_colors_from_config()
    # Export only notes (5) and accidentals (6), matching ImageEditor._export_filter_flags()
    export_filter_flags = [0, 0, 0, 0, 0, 1, 1, 0]

    expected_pdfs = set()
    expected_jpgs = set()
    expected_rel_dirs = {os.path.normcase("")}

    cmusic_entries = []
    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        filenames.sort()
        rel_dir = os.path.relpath(dirpath, source_root)
        rel_dir_clean = "" if rel_dir == "." else rel_dir
        expected_rel_dirs.add(os.path.normcase(rel_dir_clean))

        pdf_dir = os.path.join(pdfs_root, rel_dir_clean) if rel_dir_clean else pdfs_root
        cover_dir = os.path.join(covers_root, rel_dir_clean) if rel_dir_clean else covers_root
        if not os.path.isdir(pdf_dir):
            os.makedirs(pdf_dir, exist_ok=True)
            print(f"Created folder: {pdf_dir}", flush=True)
        if not os.path.isdir(cover_dir):
            os.makedirs(cover_dir, exist_ok=True)
            print(f"Created folder: {cover_dir}", flush=True)

        for filename in filenames:
            if not filename.lower().endswith(".cmusic"):
                continue
            stem = filename[:-7]
            cmusic_path = os.path.join(dirpath, filename)
            pdf_path = os.path.join(pdf_dir, f"{stem}_cheatmusic.pdf")
            jpg_path = os.path.join(cover_dir, f"{stem}.jpg")

            expected_pdfs.add(os.path.normcase(os.path.abspath(pdf_path)))
            expected_jpgs.add(os.path.normcase(os.path.abspath(jpg_path)))
            cmusic_entries.append((cmusic_path, pdf_path, jpg_path))

    pdfs_written = 0
    jpgs_written = 0
    skipped = 0
    created_files = []
    updated_files = []
    deleted_files = []
    errors = []

    total = len(cmusic_entries)
    for idx, (cmusic_path, pdf_path, jpg_path) in enumerate(cmusic_entries, start=1):
        rel_display = os.path.relpath(cmusic_path, source_root)
        try:
            cmusic_mtime = os.path.getmtime(cmusic_path)
            pdf_existed = os.path.exists(pdf_path)
            jpg_existed = os.path.exists(jpg_path)
            need_pdf = (not pdf_existed) or (cmusic_mtime > os.path.getmtime(pdf_path))
            need_jpg = (not jpg_existed) or (cmusic_mtime > os.path.getmtime(jpg_path))

            if not need_pdf and not need_jpg:
                skipped += 1
                print(f"[{idx}/{total}] {rel_display} -> up-to-date (skipped)", flush=True)
                continue

            actions = []
            if need_pdf:
                actions.append("update PDF" if pdf_existed else "create PDF")
            if need_jpg:
                actions.append("update JPG" if jpg_existed else "create JPG")
            print(f"[{idx}/{total}] {rel_display} -> {', '.join(actions)}", flush=True)

            ip, _ = load_cmusic(cmusic_path, work_dir="", write_sheet_jpgs=False)
            if letter_colors:
                ip.letter_colors.update(letter_colors)

            if ip.num_pages == 0:
                print(f"  Warning: {rel_display} has 0 pages; skipping", flush=True)
                continue

            cover_idx = None
            if need_jpg:
                cover_idx = _find_first_feature_page(ip)
                if cover_idx is None:
                    print(f"  Warning: no features found on any page of {rel_display}; using page 0 for cover JPG", flush=True)
                    cover_idx = 0

            if need_pdf:
                images = _render_pages_rgb(ip, range(ip.num_pages), export_filter_flags)
                if images:
                    tmp_pdf = pdf_path + ".tmp"
                    try:
                        images[0].save(
                            tmp_pdf,
                            "PDF",
                            resolution=100.0,
                            save_all=True,
                            append_images=images[1:],
                        )
                        os.replace(tmp_pdf, pdf_path)
                    except Exception:
                        if os.path.exists(tmp_pdf):
                            try:
                                os.remove(tmp_pdf)
                            except OSError:
                                pass
                        raise
                    pdfs_written += 1
                    if pdf_existed:
                        updated_files.append(pdf_path)
                        print(f"  Updated PDF ({ip.num_pages} pages): {pdf_path}", flush=True)
                    else:
                        created_files.append(pdf_path)
                        print(f"  Created PDF ({ip.num_pages} pages): {pdf_path}", flush=True)

                    if need_jpg:
                        tmp_jpg = jpg_path + ".tmp"
                        try:
                            images[cover_idx].convert("RGB").save(tmp_jpg, "JPEG", quality=100)
                            os.replace(tmp_jpg, jpg_path)
                        except Exception:
                            if os.path.exists(tmp_jpg):
                                try:
                                    os.remove(tmp_jpg)
                                except OSError:
                                    pass
                            raise
                        jpgs_written += 1
                        if jpg_existed:
                            updated_files.append(jpg_path)
                            print(f"  Updated JPG (page {cover_idx}): {jpg_path}", flush=True)
                        else:
                            created_files.append(jpg_path)
                            print(f"  Created JPG (page {cover_idx}): {jpg_path}", flush=True)
            elif need_jpg:
                cover_img = _render_pages_rgb(ip, [cover_idx], export_filter_flags)[0]
                tmp_jpg = jpg_path + ".tmp"
                try:
                    cover_img.convert("RGB").save(tmp_jpg, "JPEG", quality=100)
                    os.replace(tmp_jpg, jpg_path)
                except Exception:
                    if os.path.exists(tmp_jpg):
                        try:
                            os.remove(tmp_jpg)
                        except OSError:
                            pass
                    raise
                jpgs_written += 1
                if jpg_existed:
                    updated_files.append(jpg_path)
                    print(f"  Updated JPG (page {cover_idx}): {jpg_path}", flush=True)
                else:
                    created_files.append(jpg_path)
                    print(f"  Created JPG (page {cover_idx}): {jpg_path}", flush=True)

        except Exception as exc:
            print(f"  ERROR processing {cmusic_path}: {exc}", flush=True)
            errors.append((cmusic_path, str(exc)))

    # Delete orphaned PDFs and stale empty directories in CheatMusic PDFs
    pdfs_deleted = 0
    for dirpath, _dirnames, filenames in os.walk(pdfs_root, topdown=False):
        for filename in sorted(filenames):
            if filename.lower().endswith(".pdf"):
                full_path = os.path.join(dirpath, filename)
                if os.path.normcase(os.path.abspath(full_path)) not in expected_pdfs:
                    os.remove(full_path)
                    pdfs_deleted += 1
                    deleted_files.append(full_path)
                    print(f"Deleted orphaned PDF: {full_path}", flush=True)
        if dirpath != pdfs_root:
            rel_dir = os.path.relpath(dirpath, pdfs_root)
            if os.path.normcase(rel_dir) not in expected_rel_dirs:
                try:
                    if not os.listdir(dirpath):
                        os.rmdir(dirpath)
                        print(f"Removed empty folder: {dirpath}", flush=True)
                except OSError:
                    pass

    # Delete orphaned JPGs and stale empty directories in CheatMusic Cover Images
    jpgs_deleted = 0
    for dirpath, _dirnames, filenames in os.walk(covers_root, topdown=False):
        for filename in sorted(filenames):
            if filename.lower().endswith((".jpg", ".jpeg")):
                full_path = os.path.join(dirpath, filename)
                if os.path.normcase(os.path.abspath(full_path)) not in expected_jpgs:
                    os.remove(full_path)
                    jpgs_deleted += 1
                    deleted_files.append(full_path)
                    print(f"Deleted orphaned JPG: {full_path}", flush=True)
        if dirpath != covers_root:
            rel_dir = os.path.relpath(dirpath, covers_root)
            if os.path.normcase(rel_dir) not in expected_rel_dirs:
                try:
                    if not os.listdir(dirpath):
                        os.rmdir(dirpath)
                        print(f"Removed empty folder: {dirpath}", flush=True)
                except OSError:
                    pass

    print("\n================ GENERATE FILES SUMMARY ================", flush=True)
    print(f".cmusic files scanned:    {total}", flush=True)
    print(f"Up-to-date skipped:       {skipped}", flush=True)
    print(f"PDFs generated/updated:   {pdfs_written}", flush=True)
    print(f"JPGs generated/updated:   {jpgs_written}", flush=True)
    print(f"Orphaned PDFs deleted:    {pdfs_deleted}", flush=True)
    print(f"Orphaned JPGs deleted:    {jpgs_deleted}", flush=True)

    print(f"\nCreated files ({len(created_files)}):", flush=True)
    if created_files:
        for fp in created_files:
            print(f"  + {fp}", flush=True)
    else:
        print("  (none)", flush=True)

    print(f"\nUpdated files ({len(updated_files)}):", flush=True)
    if updated_files:
        for fp in updated_files:
            print(f"  ~ {fp}", flush=True)
    else:
        print("  (none)", flush=True)

    print(f"\nDeleted files ({len(deleted_files)}):", flush=True)
    if deleted_files:
        for fp in deleted_files:
            print(f"  - {fp}", flush=True)
    else:
        print("  (none)", flush=True)

    if errors:
        print(f"\nErrors ({len(errors)}):", flush=True)
        for fp, err in errors:
            print(f"  ! {fp}: {err}", flush=True)
    print("========================================================", flush=True)

    return {
        "scanned": total,
        "skipped": skipped,
        "pdfs_written": pdfs_written,
        "jpgs_written": jpgs_written,
        "pdfs_deleted": pdfs_deleted,
        "jpgs_deleted": jpgs_deleted,
        "created_files": created_files,
        "updated_files": updated_files,
        "deleted_files": deleted_files,
        "errors": errors,
    }


def count_cmusic_pages(cmusic_root):
    """
    Walk cmusic_root (and all subfolders) for .cmusic files, read only
    annotations.json from each archive (without decoding images), print each
    file's page count, and print the total page count at the end.
    """
    source_root = os.path.abspath(os.path.normpath(cmusic_root))
    if not os.path.isdir(source_root):
        raise FileNotFoundError(f".cmusic folder not found: {source_root}")

    file_count = 0
    total_pages = 0
    errors = []

    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        filenames.sort()
        for filename in filenames:
            if not filename.lower().endswith(".cmusic"):
                continue
            cmusic_path = os.path.join(dirpath, filename)
            rel_path = os.path.relpath(cmusic_path, source_root)
            try:
                with zipfile.ZipFile(cmusic_path, "r") as zf:
                    data = json.loads(zf.read("annotations.json").decode("utf-8"))
                num_pages = int(data.get("num_pages", len(data.get("pages") or [])))
                file_count += 1
                total_pages += num_pages
                print(f"{rel_path}: {num_pages} page(s)")
            except Exception as exc:
                print(f"{rel_path}: ERROR ({exc})")
                errors.append((cmusic_path, str(exc)))

    print("\n================ PAGE COUNT SUMMARY ================")
    print(f".cmusic files counted: {file_count}")
    print(f"Total pages:           {total_pages}")
    if errors:
        print(f"Errors ({len(errors)}):")
        for fp, err in errors:
            print(f"  - {fp}: {err}")
    print("====================================================")

    return {
        "files": file_count,
        "total_pages": total_pages,
        "errors": errors,
    }

