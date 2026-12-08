# Data

## deal/ (Bosphorus CLO VIII DAC offering circular, March 2023)

Page numbers are the circular's printed pages.

| File | What it holds | Pages |
|---|---|---|
| notes.csv | Classes, principal, margins over three-month EURIBOR, deferrable classes, ratings, issue prices | 1 |
| terms.csv | Dates, Target Par Amount, fees, the Senior Expenses Cap, the IRR threshold, the Caa/CCC limit, the Reinvestment Test and other single numbers, each with its page | column `page` |
| coverage_tests.csv | Par value and interest coverage test levels and their cure clauses | 297 |
| profile_tests.csv | Portfolio Profile Tests (a) to (z) that this portfolio can reach, and the Fitch matrix's ten-obligor limit | 274-276, 287 |
| moodys_test_matrix.csv | Moody's Test Matrix: minimum spread rows, minimum diversity columns, maximum WARF cells | 278 |
| fitch_test_matrix_a.csv, fitch_test_matrix_b.csv | Fitch Test Matrices: minimum spread rows, maximum WARF columns, minimum recovery rate cells | 287-288 |
| interest_waterfall.csv | Interest Priority of Payments, clauses (A) to (HH) | 171-176 |
| principal_waterfall.csv | Principal Priority of Payments, clauses (A) to (X) | 176-179 |
| elections.csv | The test matrix cases the manager had elected | trustee's report, see below |
| note_rates.csv | The Notes' EURIBOR for the Interest Period to April 15, 2025 | trustee's report, see below |
| holidays.csv | T2, London and Dublin holidays for 2024 and 2025 | ECB, GOV.UK, citizensinformation.ie |

The elected cases and the Notes' EURIBOR come from the Payment Date Report for April 15, 2025 (determination date April 3, 2025), prepared by The Bank of New York Mellon SA/NV, Dublin Branch as Collateral Administrator and filed with Euronext Dublin. Nothing else from it is stored in the repository; `clo-admin trustee` reads the rest when it runs (see cache/ below).

## reference/ (tables printed in the circular)

| File | What it holds | Pages |
|---|---|---|
| moodys_rating_factors.csv | Moody's Rating Factor by default probability rating | 280 |
| fitch_rating_factors.csv | Fitch Rating Factor by rating | 289 |
| moodys_recovery_rates.csv | Moody's Recovery Rate by notch difference and asset type | 389 (Annex B) |
| fitch_recovery_rates.csv | Fitch Recovery Rate by recovery rating, and by country group and asset type | 290 |
| fitch_country_groups.csv | Countries in Fitch groups 1 and 2; any other country is group 3 | 290-291 |
| moodys_diversity_table.csv | Moody's Diversity Score Table | 279-280 |

## sample/ (European Central Bank)

`euribor_1m.csv` and `euribor_3m.csv` are the 2024 and 2025 rows of the ECB's monthly averages of one-month and three-month EURIBOR (series FM.M.U2.EUR.RT.MM.EURIBOR1MD_.HSTA and FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA), in the ECB's own CSV columns, for `clo-admin run --sample`. `clo-admin download` fetches the full series into `cache/`.

## book/ (made up)

Everything in `book/` is invented and written by `scripts/make_book.py`: the borrowers and their loans (`positions.csv`), month-end prices (`prices.csv`), scheduled amortization (`amortization.csv`), agent notices (`notices.csv`), trades (`trades.csv`), rating actions (`rating_actions.csv`), invoices (`expenses.csv`), opening balances and unused cap (`opening.csv`), past payments to the Subordinated Notes (`sub_distributions.csv`), the bank statement (`statement.csv`), two proposed trades (`proposed_trades.csv`) and the list of errors planted in the statement (`planted_breaks.csv`). The book is built to match the real portfolio's totals in the trustee's report: par, rating mix, spread, industry and obligor concentration. It uses none of its assets, prices or ratings.

## cache/ (downloads, ignored by git)

`clo-admin download` saves the ECB's EURIBOR series in `cache/ecb/`. `clo-admin trustee` saves BNY's Payment Date Report in `cache/trustee/` and reads the real portfolio from it: Asset Information I and II, the Ratings and Recovery Detail and the Interest Accrual Detail. The asset rows stay in memory; `trustee_check.csv` and `trustee_check.json` hold totals only.
