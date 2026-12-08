# CLO collateral administration

[![tests](https://github.com/sswnair/clo-collateral-admin/actions/workflows/tests.yml/badge.svg)](https://github.com/sswnair/clo-collateral-admin/actions/workflows/tests.yml)

Does for one quarter what a CLO's collateral administrator does: reconciles the cash, runs the deal's tests and works out the Payment Date waterfall. The rules are those of Bosphorus CLO VIII DAC, a €300m European CLO, transcribed from its offering circular with page references. EURIBOR is real, from the European Central Bank. The portfolio, agent notices, trades and bank statement are made up. A second command reads the real portfolio from BNY's trustee report when it runs and checks BNY's published figures against it.

## What it does

1. Works out the cash each account should see from the loans' own terms: interest for the days held at EURIBOR plus the margin, repayments, fees, trade settlements, and the transfers the deal requires between its Interest and Principal Accounts.
2. Checks every agent rate set, payment and fee notice against those figures, and says why a figure is off when a usual cause fits, such as a margin the agent has not updated or an Actual/365 day count.
3. Settles six trades on LMA terms. A par trade settling after ten business days, or a distressed one after twenty, carries delayed compensation: interest to the buyer, and a cost of carry to the seller at average one-month EURIBOR.
4. Reconciles the bank statement every business day of the Due Period. Each break is sorted into timing, short payment, overpayment, misallocation, duplicate or unidentified, aged in deal Business Days and given a cause. Ten errors are planted in the statement to test it.
5. Runs the coverage, collateral quality and portfolio profile tests at each month end and on the Determination Date, on a trade date basis: par value and interest coverage by class, the Caa/CCC haircut, Moody's and Fitch WARF, recovery rates and spread against the elected test matrix cases, the Diversity Score and the weighted average life.
6. Shows what the quarter's downgrade and default did to the tests, and checks two proposed trades against the reinvestment criteria, which require a failing test to be kept level or improved.
7. Runs the Interest and Principal Priorities of Payments for the April 15, 2025 Payment Date, then again under a stress that fails the Class E par value test, so interest goes to paying down Class A.
8. Writes a self-contained HTML report laid out like a trustee's Payment Date Report, with CSV files of every table.
9. Reads BNY's real Payment Date Report for the deal, works its portfolio figures out again from the report's own asset tables with the same code, and sets each one next to BNY's. Only totals come out.

## Quick start

```bash
git clone https://github.com/sswnair/clo-collateral-admin.git
cd clo-collateral-admin
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

clo-admin download
clo-admin run

pip install -e ".[report]"
clo-admin trustee
```

`download` saves the ECB's monthly EURIBOR series to `data/cache/`. `run` writes `output/report.html` and its CSV files. `clo-admin run --sample` uses the 2024 and 2025 rows kept in `data/sample/` and needs no network. Other options for `run`: `--cache`, `--out` and `--refresh`.

`trustee` downloads BNY's Payment Date Report for April 15, 2025 from Euronext Dublin into `data/cache/trustee/`, prints the comparison and writes `output/trustee_check.csv` and `output/trustee_check.json`. It needs pdfplumber, which the `report` extra installs. `--pdf` reads a report already on disk and `--url` downloads another one in BNY's layout.

## What the run shows

The Due Period from January 4 to April 3, 2025, paid on April 15, 2025:

- The reconciliation finds all ten planted errors and nothing else. Four are still open on April 3: a €100,000 repayment not yet received, €3,542.01 of delayed compensation the seller did not net, €383.93 of interest an agent short-paid on an Actual/365 day count, and €1,875.00 that arrived with no reference on February 12, now 35 business days old.
- Three of 484 rate set, payment and fee notices disagree with our figures, before any cash arrives. One agent left out a margin ratchet it had itself announced; another used Actual/365.
- Every coverage test passes. The Reinvestment Test is the tightest: the Class F par value ratio is 109.81% against 105.89%, a cushion of €10.7m.
- The spread tests fail at 4.25% against 4.30%, down from 4.34% at the end of January after twelve repricings, the prepayment of a 5.25% loan and purchases at tighter margins. Moody's WARF is 2,863 against a limit of 2,921.
- The downgrade added 31 points of WARF and took the Moody's Caa bucket from 4.5% to 5.5%, but left the par value tests alone, because the bucket stays under the 7.5% at which haircuts start. The default cost €1.18m of Adjusted Collateral Principal Amount and €25,219 of interest.
- A trade that sells a 5.125% loan to buy a 4.25% one is blocked, because it lowers the failing spread. The same purchase funded by selling a 3.625% loan is allowed.
- €5.33m of Interest Proceeds pays €3.95m of interest on the Notes, €0.50m of fees and expenses and €0.89m to the Subordinated Notes.
- If the weakest 7.5% of the portfolio defaulted and was marked at 40, the Class E par value test and the Reinvestment Test would fail. Interest and principal would pay down €5.16m of Class A, Class F's interest would be deferred and the Subordinated Notes would get nothing.

## Checked against the real deal

`clo-admin trustee` takes the real portfolio from the asset tables in BNY's Payment Date Report for April 15, 2025 (135 asset lines, 125 obligors, €309.6m) and works BNY's figures out again with the code that tests the made-up book:

- 20 of the 23 figures BNY prints come out the same to the printed decimal. They include the Aggregate Principal Balance of €309,643,126.27, the obligor, industry, Caa and CCC concentrations to the cent, the funded spread of €12,571,800.53, the spread of 4.23% after the fixed coupon adjustment, Moody's recovery rate, the Diversity Score of 50 and the weighted average life of 4.59 years.
- The other three need ratings that the public report masks as "***": the Moody's ratings of 4 assets (€7.5m) and the Fitch ratings of 5 (€14.0m). Without those assets, Moody's WARF is 2,890 against BNY's 2,885, Fitch WARF 24.77 against 24.78 and Fitch's recovery rate 64.2% against 64.0%.
- All seven recomputed quality tests reach BNY's result, including the spread test's fail at 4.23% against 4.30%.

The tests also apply the code to the deal's own figures in the same report and get its published numbers back:

- Interest on all six classes of Notes to the cent, for example Class A: €183,000,000 × (2.785% + 1.80%) × 90/360 = €2,097,637.50.
- Par value ratios of 140.39%, 128.82%, 119.91%, 112.00% and 109.54% from the published Adjusted Collateral Principal Amount of €299,032,503.90.
- Interest coverage ratios of 216.07%, 190.36% and 166.95%, once the €279,079.44 paid ahead of the Notes is taken off the Interest Account.
- The Moody's WARF limit of 2,921 and minimum recovery rate of 44.58% from the elected matrix case, and Fitch's minimum recovery rate of 61.95%.
- A weighted average spread of 4.21%, plus 0.02% for fixed rate bonds, from the published funded spread, excess funded spread and par.

## How it is organized

```
dates.py        business days for T2, London and Dublin, the deal's dates, day counts
rates.py        EURIBOR from the ECB (the only network access), loan and note interest
terms.py        the deal's terms, read from data/deal
ratings.py      rating factors, recovery rates, Caa and CCC
portfolio.py    positions, what notices and trades do to them, interest periods, average life
trades.py       LMA settlement, delayed compensation, accrued interest on bonds
ledger.py       the cash each account should see
notices.py      agent notices checked against our figures
recon.py        the daily reconciliation, its breaks, their ages and causes
compliance.py   coverage, collateral quality and portfolio profile tests
trustee.py      BNY's Payment Date Report read at run time, its figures worked out again
waterfall.py    both Priorities of Payments, cures, diversion, the IRR threshold
pipeline.py     the quarter end to end, the event effects, the trade check and the stress
report.py       the HTML report and CSV files
cli.py          the clo-admin command
```

`data/deal/` holds the rulebook with printed page numbers, `data/reference/` the rating and recovery tables, and `data/book/` the made-up portfolio and its quarter, which `scripts/make_book.py` writes. `data/README.md` lists every file and its source. `docs/formulas.md` lists every formula with its conventions and page.

## Sources

- Bosphorus CLO VIII DAC, Offering Circular, March 2023, filed with Euronext Dublin: https://ise-prodnr-eu-west-1-data-integration.s3-eu-west-1.amazonaws.com/202303/a2e8dd7e-5be0-4b56-9d11-45b88830ba41.pdf
- Bosphorus CLO VIII DAC, Payment Date Report for April 15, 2025 (determination date April 3, 2025), The Bank of New York Mellon SA/NV, Dublin Branch as Collateral Administrator, filed with Euronext Dublin: https://ise-prodnr-eu-west-1-data-integration.s3-eu-west-1.amazonaws.com/202506/d9ecad75-5dbd-4855-a272-9f461c4d2438.pdf
- European Central Bank, Euribor 1-month and 3-month, historical close, average of observations through period (FM.M.U2.EUR.RT.MM.EURIBOR1MD_.HSTA and FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA): https://data.ecb.europa.eu/data/datasets/FM/FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA
- Loan Market Association, standard terms for par and distressed secondary trades (delayed settlement compensation).
- Holidays: ECB T2 closing days, GOV.UK bank holidays for England and Wales, and Irish public holidays (citizensinformation.ie).

## What it leaves out

- Daily EURIBOR fixings. They are licensed by EMMI, so each loan's rate for a period uses the ECB's average for the month in which it was fixed. The Notes use the 2.785% fixing printed in the trustee's report.
- Hedges, non-euro assets, participations, workout obligations, a frequency switch and the effective date rating tests. The rules are in the circular but nothing in this portfolio triggers them.
- Interest on cash in the accounts and on Eligible Investments.
- The annual limit on carrying unused Senior Expenses Cap forward.
- The trustee report's other sections, such as risk retention and the full asset listing.
- The real portfolio, in the repository and in any output. Its assets, prices and ratings come from licensed sources. `clo-admin trustee` reads them from BNY's report at run time, keeps the PDF in `data/cache/`, which git ignores, and writes totals only. The made-up book only matches the real totals, and the Subordinated Notes' past distributions are made up as well.
- The ratings the public report masks. Measures that need them leave those assets out, and the comparison says how much par that is.

## Tests

```bash
pytest
```

128 tests, offline, in a few seconds. They check each formula by hand or against the trustee's published figures, the report reader on made-up rows in BNY's layout, each kind of reconciliation break on a tiny made-up statement, the LMA compensation, the cure amounts against their closed forms, and a full run: every planted break found and nothing else, the breaks adding up to the difference between statement and books on every day, and the waterfall spending exactly the Interest Proceeds available. One test reads BNY's real report and runs only once `clo-admin trustee` has saved it in `data/cache/`.

---

Sanjay Nair, CFA · [sswnair.github.io](https://sswnair.github.io)
