# 1099-B Tax Center

**https://www.stashgamma.com/tax-1099b** combines the 1099-B files you get from several brokers and accounts into one Form 8949 and Schedule D view, and exports it. No account is needed.

**Your file stays in your browser.** The page reads it inside the tab; it is not uploaded and no copy is kept on StashGamma's servers. You can check this yourself: open the browser's developer tools, select the Network tab, then choose the file. No request carries its contents.

> Everything here is an **estimate to help you prepare**, not tax advice and not a filed form. Your broker's 1099-B is the official record. Compare totals with each broker's summary page.

## Upload a 1099-B, step by step

Use the fictional sample first: [`sample/tax-1099b-sample.csv`](sample/tax-1099b-sample.csv) (35 rows: stock and ETF sales, QQQ call-option sales, short- and long-term, one wash sale). It is also on the site under **Try it with a sample file**.

**1. Open the page and add a file.** Drop it on the box or choose it. Accepted: OFX/QFX (what brokers offer for tax-software import), CSV, TXF, or a `.sgtax` file you saved earlier. Several at once is fine.

![The upload box](../docs/screenshots/tax-1-upload-box.png)

**2. Check what it found.** The page says how many rows it read and blanks recipient columns (name, TIN) so they are never used. Enter the payer's account number and form id **exactly as printed on the broker's 1099**: that is how duplicates and corrections are matched. Pick *1099-B*, *1099-DA* or *Corrected form*, glance at the column mapping, and choose **Add this file**.

![Check column mapping](../docs/screenshots/tax-2-check-column-mapping.png)

**3. Add the rest.** Repeat for each broker and account. Adding the same form twice changes nothing; a corrected form replaces its original; a void form is not counted.

![Imported forms and totals by broker](../docs/screenshots/tax-3-imported-forms.png)

**4. Read the totals and export.** *Totals by broker and account* should tie to each broker's summary page. *Schedule D summary* lists lines 1a to 11; *Form 8949 by box* shows each box. Export **Form 8949 CSV** or **TXF for TurboTax Desktop (boxes A–F)**. TurboTax Online does not import TXF; the page says what to enter instead. **Save to my computer** writes a `.sgtax` file so you can pick up later without the site keeping anything.

![Schedule D summary and export buttons](../docs/screenshots/tax-4-schedule-d-and-export.png)

Wash sales keep the broker's code `W` and the disallowed loss. The Tax Center does not recompute them. After importing a TXF into tax software, check the `W` rows.

## What the sample produces

Real exports of the sample, saved by the walkthrough below: [`sample/output/form-8949-consolidated.csv`](sample/output/form-8949-consolidated.csv) and [`.txf`](sample/output/form-8949-consolidated.txf). Totals:

| | Rows | Proceeds | Basis | Adjustments | Gain/(loss) |
|---|---|---|---|---|---|
| Box A (short-term, basis reported) | 33 | 447,724.90 | 446,587.82 | 284.80 | 1,421.88 |
| Box D (long-term, basis reported) | 2 | 9,108.30 | 9,045.70 | 0.00 | 62.60 |
| **All** | **35** | **456,833.20** | **455,633.52** | **284.80** | **1,484.48** |

The futures (section 1256) totals for the same fictional trades are only in [`sample/tax-1099b-sample.ofx`](sample/tax-1099b-sample.ofx).

## Two ways to try it from this repo

### A. Offline preflight (Python)

```bash
python -m stashgamma tax preview path/to/your-1099b.csv
```

Reads the CSV on your machine, finds the header row (title lines above it are ignored), and prints totals per Form 8949 box, the number of rows your broker flagged as wash sales, and warnings: dates that are not dates, a Term that contradicts the dates (long-term needs *more than* one year), a Gain/Loss that is not `proceeds − basis + adjustment`, rows with no basis that are not marked non-covered. It makes no network call and writes nothing.

On the sample it agrees with the Tax Center to the cent (35 rows; 456,833.20 / 455,633.52 / 1,484.48). It is arithmetic on your rows, **not** the combiner: it does not match duplicates, apply corrections or write forms. Header names are matched against a list of common spellings ([`tax.py`](../src/stashgamma/tax.py)); if your broker's layout is not recognised it says so rather than guessing.

### B. Scripted walkthrough of the live page (Node 22+, Chrome)

```bash
node tax/walkthrough.mjs                              # the fictional sample
node tax/walkthrough.mjs --file my-1099b.csv --out my-output   # your own file, in a throwaway browser profile
```

Launches a headless Chrome with a temporary profile, puts the file into the page's file input, clicks **Add this file**, saves screenshots, then clicks the two export buttons and collects the downloads in `--out`. No npm packages; it speaks the Chrome DevTools Protocol directly. The script never calls StashGamma's API and sends nothing itself; the page is what reads the file. If the page's layout changes, the button text it looks for may need updating.

## Sample files

| File | What |
|---|---|
| [`sample/tax-1099b-sample.csv`](sample/tax-1099b-sample.csv) | fictional 1099-B, header says SAMPLE |
| [`sample/tax-1099b-sample.ofx`](sample/tax-1099b-sample.ofx) | same trades as OFX, plus futures totals |
| [`sample/trade-reports-sample.csv`](sample/trade-reports-sample.csv) | the same trades as a broker trade export, for the Tax Center's "check against your trades" step and Trade Reports |
| [`sample/portfolio-sample.csv`](sample/portfolio-sample.csv) | tiny positions file for the portfolio import |

All four are fictional and are also served by the site. Do not put real tax documents in a public repository.
