from decimal import Decimal
from pathlib import Path

from stashgamma.tax import parse_date, parse_money, preview_csv

HEADER = "Description,Symbol,Quantity,Date Acquired,Date Sold,Proceeds,Cost Basis,Adjustment Amount,Gain/Loss,Term,Box,Covered\n"


def test_sample_file_totals(sample_csv):
    p = preview_csv(sample_csv)
    assert len(p.rows) == 35
    assert {b: t.rows for b, t in p.by_box.items()} == {"A": 33, "D": 2}
    assert p.wash_rows == 1
    assert p.warnings == []
    # the sample's own identity: gain = proceeds - basis + adjustment, to the cent, in aggregate
    assert p.total.gain == sum((r.stated_gain for r in p.rows), Decimal("0"))


def test_preamble_lines_above_the_header_are_ignored(sample_csv):
    assert sample_csv.startswith("SAMPLE - NOT A REAL TAX DOCUMENT")
    assert preview_csv(sample_csv).rows


def test_not_a_1099b_is_reported_not_crashed():
    p = preview_csv("a,b,c\n1,2,3\n")
    assert not p.rows and "does not look like a 1099-B" in p.warnings[0]


def test_money_formats():
    assert parse_money("$1,234.50") == Decimal("1234.50")
    assert parse_money("(12.30)") == Decimal("-12.30")
    assert parse_money("") is None and parse_money("n/a") is None and parse_money("abc") is None


def test_date_formats():
    assert parse_date("01/06/2026") == parse_date("2026-01-06") == parse_date("1/6/26")
    assert parse_date("VARIOUS") is None


def test_term_mismatch_is_flagged():
    csv_text = HEADER + "10 SH X,X,10,01/02/2026,06/01/2026,100,90,,10,Long-term,D,Covered\n"
    w = preview_csv(csv_text).warnings
    assert any("short-term" in x for x in w)


def test_one_year_boundary_is_more_than_a_year():
    same_day = HEADER + "x,X,1,01/02/2025,01/02/2026,100,90,,10,Short-term,A,Covered\n"
    next_day = HEADER + "x,X,1,01/02/2025,01/03/2026,100,90,,10,Long-term,D,Covered\n"
    assert preview_csv(same_day).warnings == []
    assert preview_csv(next_day).warnings == []


def test_gain_that_does_not_add_up_is_flagged():
    csv_text = HEADER + "x,X,1,01/02/2026,01/05/2026,100,90,,99,Short-term,A,Covered\n"
    assert any("does not equal proceeds - basis" in x for x in preview_csv(csv_text).warnings)


def test_wash_adjustment_is_part_of_the_gain():
    csv_text = HEADER + "x,X,1,01/02/2026,01/05/2026,100,130,30,0,Short-term,A,Covered\n"
    p = preview_csv(csv_text)
    assert p.warnings == [] and p.total.gain == 0


def test_missing_box_is_inferred_and_said_so():
    csv_text = "Description,Symbol,Date Acquired,Date Sold,Proceeds,Cost Basis,Gain/Loss,Term,Covered\nx,X,01/02/2026,01/05/2026,100,90,10,Short-term,Noncovered\n"
    p = preview_csv(csv_text)
    assert list(p.by_box) == ["B"]
    assert any("inferred" in w for w in p.warnings)


def test_module_has_no_network_or_file_write_code():
    src = (Path(__file__).parent.parent / "src" / "stashgamma" / "tax.py").read_text(encoding="utf-8")
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("#", '"""')))
    for banned in ("import requests", "import socket", "import urllib", "import http", ".write(", '"w"', '"a"', "'w'"):
        assert banned not in code, banned
