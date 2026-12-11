import csv
import os

import numpy as np
from openpyxl import load_workbook

from spr2analyzer import exporters


def test_meta_header_has_file_and_processing():
    m = exporters.meta_header("C:/data/run1.spr2", "Ch1", "reference none", ["extra line"])
    assert m[0] == "File: run1.spr2"
    assert any(x.startswith("Exported: ") for x in m)
    assert "Channel: Ch1" in m and "Processing: reference none" in m and "extra line" in m


def test_tables_to_tsv_pastes_into_excel():
    txt = exporters.tables_to_tsv([(None, ["t (s)", "y (deg)"], [[1, 0.5], [2, np.nan], [3, None]])])
    lines = txt.splitlines()
    assert lines[0] == "t (s)\ty (deg)"
    assert lines[1] == "1\t0.5"
    assert lines[2] == "2\t" and lines[3] == "3\t"


def test_write_tables_csv_with_meta(tmp_path):
    fn = str(tmp_path / "a.csv")
    exporters.write_tables_csv(fn, [("Block A", ["x (s)", "y (R)"], [[1.0, 2.0], [3.0, float("inf")]]),
                                    (None, ["k"], [["v"]])], meta=["File: x.spr2"])
    with open(fn, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["# File: x.spr2"]
    assert ["Block A"] in rows and ["x (s)", "y (R)"] in rows
    assert ["3", ""] in rows                       # inf -> empty cell
    assert rows[-1] == ["v"]


def test_tab_separated_by_extension(tmp_path):
    fn = str(tmp_path / "a.txt")
    exporters.write_tables_csv(fn, [(None, ["a", "b"], [[1, 2]])])
    assert open(fn, encoding="utf-8-sig").read().splitlines()[0] == "a\tb"


def test_write_workbook_numbers_stay_numbers(tmp_path):
    fn = str(tmp_path / "w.xlsx")
    sheets = {"Data": {"meta": ["File: f.spr2"], "tables": [(None, ["t", "y"], [[1, 2.5], [2, np.float32(3.5)]])]},
              "Two/blocks?": {"meta": [], "tables": [("A", ["a"], [[1]]), ("B", ["b"], [["text"]])]},
              "Single": (None, ["only"], [[np.int64(7)]])}
    exporters.write_workbook(fn, sheets)
    wb = load_workbook(fn)
    assert wb.sheetnames == ["Data", "Two_blocks_", "Single"]
    ws = wb["Data"]
    vals = [r for r in ws.iter_rows(values_only=True)]
    assert vals[0][0] == "File: f.spr2"
    assert vals[2] == ("t", "y")
    assert vals[3] == (1, 2.5) and isinstance(vals[4][1], float)
    assert wb["Single"]["A2"].value == 7
    assert [c.value for c in wb["Two_blocks_"]["A"]] == ["A", "a", 1, None, "B", "b", "text"]


def test_sheet_name_collisions(tmp_path):
    fn = str(tmp_path / "w.xlsx")
    exporters.write_workbook(fn, {"x" * 40: (None, ["a"], [[1]]), "x" * 41: (None, ["a"], [[2]])})
    names = load_workbook(fn).sheetnames
    assert len(set(names)) == 2 and all(len(n) <= 31 for n in names)


def test_csv_folder(tmp_path):
    out = exporters.write_sheets_csv_folder(str(tmp_path / "csv"), {"Temperature & Flow": (None, ["t"], [[1]])}, "run_")
    assert os.path.basename(out[0]) == "run_Temperature___Flow.csv"


def test_legacy_writers(tmp_path):
    curves = [dict(name="c1", t=np.array([0.0, 1.0]), y=np.array([0.1, np.nan]), conc=1e-9, t_inj_start=0, t_inj_end=1)]
    exporters.export_scrubber(str(tmp_path / "s.txt"), curves)
    exporters.export_tracedrawer_txt(str(tmp_path / "t.txt"), curves)
    s = open(tmp_path / "s.txt").read().splitlines()
    assert s[3].startswith("Conc\t1e-09")
    files = exporters.export_dto(str(tmp_path), "b", [0], [0], {0: np.array([60.0, 61.0])},
                                 lambda s_, c: np.array([0.5, 0.4]), [0])
    assert open(files[0]).read().splitlines() == ["60.000000\t0.500000", "61.000000\t0.400000"]
    exporters.export_xlsx(str(tmp_path / "l.xlsx"), {"S": (["a"], [[1.0, np.nan]], ["meta"])})
    assert load_workbook(str(tmp_path / "l.xlsx"))["S"]["A2"].value == "a"
