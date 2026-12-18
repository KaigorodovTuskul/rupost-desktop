"""Where the bundled assets live, both from source and inside a frozen bundle."""

import sys
from pathlib import Path


def assets_dir() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen) / "rupost_desktop" / "assets"
    return Path(__file__).resolve().parent / "assets"


def icon_path() -> Path:
    return assets_dir() / "rupost.ico"
