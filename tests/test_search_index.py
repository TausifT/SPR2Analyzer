import os
import time

from spr2analyzer import search_index as si
from synth import write_spr2


def _folder(tmp_path):
    d = tmp_path / "Measured Data"
    (d / "sub").mkdir(parents=True)
    write_spr2(str(d / "a.spr2"), n_scans=5, user="Alice", liquid="PBS", comment_word="BSA")
    write_spr2(str(d / "b.spr2"), n_scans=5, user="Bob", liquid="HBS-EP", comment_word="IgG")
    write_spr2(str(d / "sub" / "c.spr2"), n_scans=5, user="Alice", liquid="HBS-EP", comment_word="Lysozyme")
    return d


def test_index_and_search(tmp_path):
    d = _folder(tmp_path)
    idx = si.update_index(str(d), {"version": si.INDEX_VERSION, "entries": {}})
    ents = si.entries_in(idx, str(d))
    assert len(ents) == 3
    e = next(x for x in ents if x["name"] == "a.spr2")
    assert e["user"] == "Alice" and e["n_injections"] == 2 and e["n_scans_est"] == 5
    names = lambda r: sorted(x["name"] for x in r)  # noqa: E731
    assert names(si.search(ents, {})) == ["a.spr2", "b.spr2", "c.spr2"]
    assert names(si.search(ents, {"user": "alice", "liquid": "hbs"}, "all")) == ["c.spr2"]
    assert names(si.search(ents, {"user": "alice", "liquid": "hbs"}, "any")) == ["a.spr2", "b.spr2", "c.spr2"]
    assert names(si.search(ents, {"comment": "IgG"})) == ["b.spr2"]
    assert names(si.search(ents, {"sample": "lysozyme 50"})) == ["c.spr2"]
    assert names(si.search(ents, {"any": "BSA"})) == ["a.spr2"]
    assert "Alice" in si.tooltip(e)


def test_incremental_refresh_and_deleted_files(tmp_path, monkeypatch):
    d = _folder(tmp_path)
    idx = si.update_index(str(d), {"version": si.INDEX_VERSION, "entries": {}})
    calls = []
    real = si.summarize
    monkeypatch.setattr(si, "summarize", lambda p: (calls.append(p), real(p))[1])
    si.update_index(str(d), idx)
    assert calls == []                                   # nothing changed -> nothing re-read
    os.remove(d / "b.spr2")
    idx = si.update_index(str(d), idx)
    assert sorted(e["name"] for e in si.entries_in(idx, str(d))) == ["a.spr2", "c.spr2"]
    si.update_index(str(d), idx, rebuild=True)
    assert len(calls) == 2


def test_index_file_roundtrip(tmp_path):
    d = _folder(tmp_path)
    idx = si.update_index(str(d), si.load_index())
    si.save_index(idx)
    assert os.path.isfile(si.index_path())
    assert len(si.entries_in(si.load_index(), str(d))) == 3


def test_non_recursive(tmp_path):
    d = _folder(tmp_path)
    idx = si.update_index(str(d), {"version": si.INDEX_VERSION, "entries": {}}, recursive=False)
    assert len(si.entries_in(idx, str(d))) == 2
