import json
import os
import platform
import shutil
import sys


DEFAULT_SETTINGS = {
    "ui_theme": "dark",
    "last_dir": "",
    "eye_comfort_mode": "0",
}


def get_app_dir(anchor_file=None):
    """Return the persistent directory containing the executable (frozen) or script."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    target = anchor_file if anchor_file else __file__
    return os.path.dirname(os.path.abspath(target))


def get_work_dir(anchor_file=None):
    """
    Return a guaranteed-writable working directory for SheetsMusic/ and Screenshots/.
    In a frozen .exe, uses the per-user config directory so running from read-only
    locations like Program Files never fails with PermissionError.
    """
    if getattr(sys, "frozen", False):
        return get_config_dir()
    return get_app_dir(anchor_file)


def get_bundled_asset_path(filename, work_dir=None):
    """
    Locate a static asset (e.g. cover_page.jpg) by checking:
    1. Next to the executable / script (allows user overrides)
    2. Inside work_dir (if different)
    3. Inside PyInstaller's sys._MEIPASS bundle (for --onefile --add-data)
    """
    candidates = []
    app_dir = get_app_dir()
    candidates.append(os.path.join(app_dir, filename))
    if work_dir and work_dir != app_dir:
        candidates.append(os.path.join(work_dir, filename))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, filename))
    for path in candidates:
        if os.path.exists(path):
            return path
    return candidates[0]


def get_config_dir():
    """Return a persistent per-user config directory for settings like colors.txt and settings.json."""
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif system == "Darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    config_dir = os.path.join(base, "CheatMusic")
    os.makedirs(config_dir, exist_ok=True)
    return config_dir


def get_colors_file_path(legacy_dir=None):
    """Return the persistent path to colors.txt, migrating a legacy local file on first run."""
    target = os.path.join(get_config_dir(), "colors.txt")
    if not os.path.exists(target) and legacy_dir:
        legacy = os.path.join(legacy_dir, "colors.txt")
        if os.path.exists(legacy):
            try:
                shutil.copy2(legacy, target)
            except OSError:
                pass
    return target


def get_settings_file_path():
    """Return the persistent path to settings.json."""
    return os.path.join(get_config_dir(), "settings.json")


def load_settings():
    """Load persisted user settings merged onto DEFAULT_SETTINGS."""
    merged = dict(DEFAULT_SETTINGS)
    path = get_settings_file_path()
    if not os.path.exists(path):
        return merged
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            for k, default_val in DEFAULT_SETTINGS.items():
                if k in loaded and loaded[k] is not None:
                    merged[k] = loaded[k]
    except Exception as e:
        print(f"Warning: could not load settings from {path}: {e}")
    return merged


def save_settings(settings_dict):
    """Persist user settings atomically to settings.json."""
    path = get_settings_file_path()
    tmp_path = path + ".tmp"
    payload = {}
    for k, default_val in DEFAULT_SETTINGS.items():
        payload[k] = settings_dict.get(k, default_val)
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, path)
        return True
    except OSError as e:
        print(f"Warning: could not save settings to {path}: {e}")
        return False
