"""Entry point for the bundled macOS app (PyInstaller)."""
import sys

from spr2analyzer.ui.main_window import main

if __name__ == "__main__":
    sys.exit(main())
