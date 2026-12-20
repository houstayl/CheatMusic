from pdf2image import convert_from_path
import os
import sys
def filename_to_images(dirname, filename):
    print("Converting PDF to images")
    kwargs = {"use_cropbox": True}
    if getattr(sys, 'frozen', False):  # Running as a PyInstaller-built executable
        kwargs["poppler_path"] = os.path.join(sys._MEIPASS, "bin")
    images = convert_from_path(filename, **kwargs)
    for i, img in enumerate(images):
        img.save(os.path.join(dirname, 'SheetsMusic', f'page{i}.jpg'), 'JPEG')
    return len(images)
