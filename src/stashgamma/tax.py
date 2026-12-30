"""Offline preflight for a broker 1099-B CSV: read it, total it, flag rows that look wrong.

This module touches no network and writes no files. It exists so you can look at a CSV BEFORE you load it
into the StashGamma Tax Center (https://www.stashgamma.com/tax-1099b), which does the real combining and
exports Form 8949 / Schedule D / TXF in your browser.

It is arithmetic on the rows in your file. It is not tax advice, not a Form 8949, and it does not compute
wash sales: it only counts the rows where your broker already reported one.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_NORM = re.compile(r"[^a-z0-9]")

# normalized header -> canonical field. First match wins; extend as you meet new broker layouts.
_SYNONYMS = {
    "description": ("description", "descriptionofproperty", "propertydescription", "security", "securitydescription"),
    "symbol": ("symbol", "ticker", "tickersymbol"),
    "quantity": ("quantity", "qty", "shares"),
    "acquired": ("dateacquired", "acquired", "acquisitiondate", "dateopened", "opendate"),
    "sold": ("datesold", "sold", "datesolddisposed", "dateclosed", "closedate", "saledate"),
    "proceeds": ("proceeds", "grossproceeds", "salesprice", "netproceeds"),
    "basis": ("costbasis", "cost", "costorotherbasis", "basis"),
    "wash": ("washsalelossdisallowed", "washsaleloss", "washsale"),
    "adj_code": ("adjustmentcode", "adjcode", "code"),
    "adj_amount": ("adjustmentamount", "adjustment", "adjamount"),
    "gain": ("gainloss", "gainorloss", "realizedgainloss", "gain", "netgainloss"),
    "term": ("term", "shortlongterm", "holdingperiod", "longshort"),
    "box": ("box", "form8949box", "8949box"),
    "covered": ("covered", "basisreported", "basisreportedtoirs"),
}
_REQUIRED = ("sold", "proceeds")


@dataclass
class Row:
    line: int
    description: str = ""
    symbol: str = ""
    acquired: date | None = None
    sold: date | None = None
    proceeds: Decimal | None = None
    basis: Decimal | None = None
    adjustment: Decimal = Decimal("0")
    wash: bool = False
    stated_gain: Decimal | None = None
    term: str = ""  # "short" | "long" | ""
    box: str = ""
    box_derived: bool = False
    covered: bool | None = None

    @property
    def computed_gain(self) -> Decimal | None:
        if self.proceeds is None or self.basis is None:
            return None
        return self.proceeds - self.basis + self.adjustment


@dataclass
class BoxTotals:
    rows: int = 0
    proceeds: Decimal = Decimal("0")
    basis: Decimal = Decimal("0")
    adjustment: Decimal = Decimal("0")
    gain: Decimal = Decimal("0")


@dataclass
class TaxPreview:
    rows: list[Row] = field(default_factory=list)
    by_box: dict[str, BoxTotals] = field(default_factory=dict)
    wash_rows: int = 0
    warnings: list[str] = field(default_factory=list)
    skipped_lines: int = 0

    @property
    def total(self) -> BoxTotals:
        t = BoxTotals()
        for b in self.by_box.values():
            t.rows += b.rows
            t.proceeds += b.proceeds
            t.basis += b.basis
            t.adjustment += b.adjustment
            t.gain += b.gain
        return t

    def format(self) -> str:
        money = lambda d: f"{d:>14,.2f}"  # noqa: E731
        out = [
            f"{'Box':<5}{'Rows':>6}{'Proceeds':>15}{'Cost basis':>15}{'Adjustments':>15}{'Gain/loss':>15}",
            "-" * 71,
        ]
        for box in sorted(self.by_box):
            b = self.by_box[box]
            out.append(f"{box:<5}{b.rows:>6}{money(b.proceeds)} {money(b.basis)} {money(b.adjustment)} {money(b.gain)}")
        t = self.total
        out += ["-" * 71, f"{'All':<5}{t.rows:>6}{money(t.proceeds)} {money(t.basis)} {money(t.adjustment)} {money(t.gain)}"]
        out.append(f"\nRows your broker flagged as wash sales: {self.wash_rows}")
        if self.warnings:
            out.append(f"\n{len(self.warnings)} thing(s) to look at before you upload:")
            out += [f"  - {w}" for w in self.warnings[:25]]
            if len(self.warnings) > 25:
                out.append(f"  ... and {len(self.warnings) - 25} more")
        else:
            out.append("\nNo row-level problems found.")
        out.append(
            "\nPreflight only: arithmetic on the rows in your file, not tax advice and not a Form 8949. "
            "The StashGamma Tax Center combines files and exports in your browser."
        )
        return "\n".join(out)


# ------------------------------------------------------------------------ parsing
def _norm(s: str) -> str:
    return _NORM.sub("", s.lower())


def parse_money(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    s = raw.strip().replace("$", "").replace(",", "")
    if not s or s in {"-", "--", "N/A", "n/a"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -d if neg else d


def parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%m-%d-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _is_long_term(acquired: date, sold: date) -> bool:
    """Held MORE than one year: sold after the one-year anniversary of the acquisition date."""
    try:
        anniversary = acquired.replace(year=acquired.year + 1)
    except ValueError:  # acquired on Feb 29
        anniversary = acquired.replace(year=acquired.year + 1, day=28)
    return sold > anniversary


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    for i, row in enumerate(rows):
        cols: dict[str, int] = {}
        for j, cell in enumerate(row):
            n = _norm(cell)
            for canon, names in _SYNONYMS.items():
                if canon not in cols and n in names:
                    cols[canon] = j
        if all(k in cols for k in _REQUIRED):
            return i, cols
    return None


def preview_csv(text: str) -> TaxPreview:
    """Parse 1099-B CSV text. Lines above the header (titles, notices) are ignored."""
    raw_rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    found = _find_header(raw_rows)
    prev = TaxPreview()
    if not found:
        prev.warnings.append(
            "No header row with 'Proceeds' and a date-sold column was found. This does not look like a 1099-B export."
        )
        return prev
    header_idx, cols = found

    def cell(row: list[str], key: str) -> str:
        j = cols.get(key)
        return row[j].strip() if j is not None and j < len(row) else ""

    for offset, row in enumerate(raw_rows[header_idx + 1 :], start=header_idx + 2):
        if not any(c.strip() for c in row):
            continue
        sold_raw, proceeds_raw = cell(row, "sold"), cell(row, "proceeds")
        if not sold_raw and not proceeds_raw:
            prev.skipped_lines += 1
            continue
        r = Row(line=offset, description=cell(row, "description"), symbol=cell(row, "symbol"))
        r.sold = parse_date(sold_raw)
        r.acquired = parse_date(cell(row, "acquired"))
        r.proceeds = parse_money(proceeds_raw)
        r.basis = parse_money(cell(row, "basis"))
        r.stated_gain = parse_money(cell(row, "gain"))
        wash = parse_money(cell(row, "wash"))
        adj = parse_money(cell(row, "adj_amount"))
        code = cell(row, "adj_code").upper()
        r.wash = bool((wash and wash != 0) or "W" in code)
        r.adjustment = adj if adj is not None else (wash or Decimal("0"))
        term = cell(row, "term").lower()
        r.term = "short" if term.startswith("s") else "long" if term.startswith("l") else ""
        cov = cell(row, "covered").lower()
        r.covered = True if cov.startswith(("cov", "y", "true")) else False if cov.startswith(("non", "n", "false", "unc")) else None
        r.box = cell(row, "box").upper()[:1]
        _check(prev, r, acquired_raw=cell(row, "acquired"), sold_raw=sold_raw)
        prev.rows.append(r)

    for r in prev.rows:
        if not r.box:
            r.box = _derive_box(r)
            r.box_derived = True
        b = prev.by_box.setdefault(r.box or "?", BoxTotals())
        b.rows += 1
        b.proceeds += r.proceeds or Decimal("0")
        b.basis += r.basis or Decimal("0")
        b.adjustment += r.adjustment
        b.gain += r.computed_gain if r.computed_gain is not None else (r.stated_gain or Decimal("0"))
        prev.wash_rows += 1 if r.wash else 0
    if any(r.box_derived for r in prev.rows):
        n = sum(r.box_derived for r in prev.rows)
        prev.warnings.append(f"{n} row(s) had no Box letter; Box was inferred from Term and Covered (A/B short, D/E long).")
    return prev


def preview_file(path: str) -> TaxPreview:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return preview_csv(f.read())


def _derive_box(r: Row) -> str:
    if r.term not in ("short", "long"):
        return "?"
    covered = r.covered is not False
    return {("short", True): "A", ("short", False): "B", ("long", True): "D", ("long", False): "E"}[(r.term, covered)]


def _check(prev: TaxPreview, r: Row, acquired_raw: str, sold_raw: str) -> None:
    where = f"line {r.line} ({r.symbol or r.description or 'row'})"
    if r.sold is None:
        prev.warnings.append(f"{where}: date sold {sold_raw!r} is missing or not a date.")
    if r.proceeds is None:
        prev.warnings.append(f"{where}: proceeds missing.")
    if acquired_raw and r.acquired is None and "various" not in acquired_raw.lower():
        prev.warnings.append(f"{where}: date acquired {acquired_raw!r} is not a date.")
    if r.basis is None and r.covered is not False:
        prev.warnings.append(f"{where}: no cost basis on a row that is not marked non-covered.")
    if r.acquired and r.sold and r.term:
        expected = "long" if _is_long_term(r.acquired, r.sold) else "short"
        if expected != r.term:
            prev.warnings.append(f"{where}: Term says {r.term}-term but the dates make it {expected}-term.")
    cg = r.computed_gain
    if cg is not None and r.stated_gain is not None and abs(cg - r.stated_gain) > Decimal("0.02"):
        prev.warnings.append(
            f"{where}: gain/loss {r.stated_gain} does not equal proceeds - basis + adjustment ({cg})."
        )
