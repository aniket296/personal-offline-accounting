"""Entry point for Personal Offline Double-Entry Accounting Software."""

from __future__ import annotations

import ctypes
import sys

from src.gui.app import PersonalAccountingApp
from src.utils.config import load_config


def enable_windows_high_dpi() -> None:
    """Enable per-monitor High-DPI awareness on Windows 10/11."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    """Launch the Personal Offline Double-Entry Accounting Studio."""
    enable_windows_high_dpi()
    cfg = load_config()
    app = PersonalAccountingApp(config=cfg)
    app.mainloop()


if __name__ == "__main__":
    main()
