import glob
import os
from PIL import Image


def crop_treble_clef_from_chords(chords_dir="chords", left_crop_ratio=0.4):
    """
    Crop the treble clef out of all chord stamp PNGs in chords_dir by removing
    the left 2/5 (40%) of each 600px-wide image. Idempotent: skips already-cropped images.
    """
    pattern = os.path.join(chords_dir, "*.png")
    files = sorted(glob.glob(pattern))
    cropped_count = 0
    skipped_count = 0

    for path in files:
        with Image.open(path) as im:
            w, h = im.size
            # Original uncropped chord stamps are 600x450; skip if already cropped
            if w < 500:
                skipped_count += 1
                continue
            x0 = int(round(w * left_crop_ratio))
            cropped = im.crop((x0, 0, w, h))
            cropped.save(path, "PNG")
            cropped_count += 1

    print(f"Cropped {cropped_count} stamp image(s) in '{chords_dir}' (skipped {skipped_count} already-cropped).")


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    crop_treble_clef_from_chords(os.path.join(base_dir, "chords"))
