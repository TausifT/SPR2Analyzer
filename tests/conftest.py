import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform.startswith("win"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")


@pytest.fixture(autouse=True)
def _isolated(tmp_path_factory, monkeypatch):
    """Per-user data, cache and settings go to a temporary folder."""
    base = tmp_path_factory.getbasetemp() / "userdata"
    base.mkdir(exist_ok=True)
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    monkeypatch.setenv("SPR2_DATA_DIR", str(base / "data"))
    monkeypatch.setenv("SPR2_CACHE_DIR", str(base / "cache"))
    monkeypatch.setenv("SPR2_SETTINGS_INI", str(base / "settings.ini"))
    yield


@pytest.fixture
def spr2_file(tmp_path):
    from synth import write_spr2
    return write_spr2(str(tmp_path / "synthetic.spr2"))


@pytest.fixture(scope="session")
def qapp():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])
    yield app
