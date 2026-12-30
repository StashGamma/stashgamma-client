"""07 - Check a 1099-B CSV on your own machine before you upload it to the Tax Center.

    python examples/07_tax_preflight.py                          # the fictional sample
    python examples/07_tax_preflight.py path/to/your-1099b.csv   # your file never leaves this computer

This reads the file and prints totals. It makes no network call and writes nothing. The real combining and
the Form 8949 / Schedule D / TXF export happen in your browser at https://www.stashgamma.com/tax-1099b
"""
import sys
from pathlib import Path

from stashgamma.tax import preview_file

default = Path(__file__).resolve().parent.parent / "tax" / "sample" / "tax-1099b-sample.csv"
path = sys.argv[1] if len(sys.argv) > 1 else str(default)
print(f"file: {path}\n")
print(preview_file(path).format())
