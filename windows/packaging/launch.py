"""Entry point of the standalone Windows build (PyInstaller). Same as mac/packaging/launch.py."""
import multiprocessing
import sys

from spr2analyzer.ui.main_window import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
