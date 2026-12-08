# Formulas

Page numbers are the printed pages of the Bosphorus CLO VIII DAC offering circular. Capitalized terms are the circular's defined terms.

## Dates

| | Rule | Source |
|---|---|---|
| Business Day | T2 open for euro, and banks settling payments in London and Dublin; never a Saturday or Sunday | p.119 |
| Payment Date | 15 January, April, July and October, moved to the next Business Day | p.150 |
| Determination Date | the eighth Business Day before the Payment Date | p.131 |
| Due Period | the day after the previous Determination Date up to and including this one: January 4 to April 3, 2025, 90 days | p.132 |
| Interest Period (Notes) | Payment Date to Payment Date: January 15 to April 15, 2025, 90 days | p.143 |
| Loan and trade dates | London and T2 days; loan periods roll modified following | LMA |

Breaks are aged in Business Days after the day they arose, up to the day they cleared or the report date. A payment due Friday, January 31 and received Tuesday, February 4 is one Business Day late, because Monday, February 3 is a Dublin holiday.

Day counts: Actual/360 for loans, floating rate notes, the Notes, fees and the variable part of the Senior Expenses Cap; 30/360 for fixed rate bonds and the cap's fixed part; Actual/365 for the IRR (p.144) and average lives.

## Interest

    loan rate      = max(EURIBOR, floor) + margin
    loan interest  = sum over the days held of funded principal x rate / 360
    note interest  = Principal Amount Outstanding x (max(EURIBOR, 0) + margin) x days / 360, rounded to the cent, half up

EURIBOR for a loan is fixed two T2 days before its interest period starts. The ECB publishes monthly averages of the daily fixings, so a loan takes the average for the month of its fixing date. The margin is the one in force when the period starts; a margin change takes effect from the next period. Under the pro rata interest settlement clause of LMA facility agreements, the facility agent pays each lender for the days it held the loan: the buyer from the settlement date, the seller up to the day before it. Fixed rate bonds pay the whole coupon to the holder on the payment date.

The Notes' EURIBOR of 2.785% for the Interest Period to April 15, 2025 comes from the trustee's report (Note Valuation Report). Applied to the Notes it gives, for example, Class A: 183,000,000 x 4.585% x 90/360 = 2,097,637.50, the amount paid (Condition 6(e), pp.206-207).

## LMA settlement

    Delayed Settlement Date = trade date + 10 business days (par), + 20 (distressed)
    interest to the buyer   = par x the loan's rate x days from the Delayed Settlement Date to settlement / 360
    cost of carry to seller = price x par x average 1M EURIBOR over the delay (floored at zero) x days / 360
    net to the buyer        = interest to the buyer - cost of carry

The two are netted in the settlement amount. A defaulted loan pays no interest, so its distressed sale carries only the cost of carry. Bonds settle in two days; the buyer pays accrued interest, coupon x par x 30/360 days since the last coupon / 360, which the deal calls Purchased Accrued Interest when principal pays it (p.154). When the coupon arrives, that part goes back to the Principal Account.

## The accounts

Interest Account (p.185): interest on the assets except Purchased Accrued Interest and interest on Defaulted Obligations; amendment, consent and commitment fees; accrued interest in sale proceeds. Principal Account (pp.182-184): principal repayments, sale proceeds, Purchased Accrued Interest, and anything received on a Defaulted Obligation. Expenses can be paid from the Interest Account during the Due Period up to the Senior Expenses Cap (p.187). Net delayed settlement compensation is booked to the Interest Account.

## Reconciliation

Each business day, expected items known by that day and statement lines up to that day are summed by payment reference and account. A reference reconciles when the sums agree to half a cent. Otherwise:

| Break | Shape |
|---|---|
| timing | expected, nothing on the statement yet |
| short payment | less cash than expected, from too little in or too much out |
| overpayment | more cash than expected |
| misallocation | the same amount short in one account and over in another |
| duplicate | two identical lines where one was expected |
| unidentified | cash under a reference the books do not know yet, or none |

On every day, for every account: statement balance - expected balance = sum of the open breaks on that account, with a misallocation counted as +x where the money landed and -x where it belongs. A short payment is explained when the shortfall matches the agent's own notice figure (which the notice check has already explained) or the delayed compensation on a trade.

## Balances

    Aggregate Principal Balance  = sum of Principal Balances; a revolver counts drawn plus undrawn (p.152)
    Aggregate Collateral Balance = Aggregate Principal Balance + Principal Proceeds in the Principal Account (p.116)

Defaulted Obligations count at par in the Aggregate Principal Balance, at the lower of their Moody's and Fitch Collateral Values in the profile tests (p.152), at their Moody's or Fitch Collateral Value in the Caa/CCC Excess (p.120), and at par x Market Value in the Event of Default test (p.153). The tests use trade dates: an agreed purchase counts as bought and an agreed sale as sold, with the cash on the same basis (p.297).

## Adjusted Collateral Principal Amount (pp.113-114)

      par of Portfolio Assets other than Defaulted and Discount Obligations
    + Principal Proceeds in the Principal Account
    + each Defaulted Obligation at the lower of its Moody's and Fitch Collateral Values
    + each Discount Obligation at purchase price x par
    - the Excess Caa/CCC Adjustment Amount
    + unpaid accrued interest bought with Principal Proceeds

    Moody's Collateral Value = min(Market Value, Moody's Recovery Rate) x par     (p.147)
    Fitch Collateral Value   = min(Market Value, Fitch Recovery Rate) x par       (p.138)

    Caa/CCC Excess = max(Moody's Caa1-and-below par - 7.5% x ACB, Fitch CCC+-and-below par - 7.5% x ACB)
    Excess Caa/CCC Adjustment Amount = sum over the excess of par x (1 - Market Value)   (pp.119-120, p.137)

Defaulted Obligations are left out of both buckets. The excess is made of the lowest-priced assets in the bucket that gives the larger excess. An asset in more than one category counts once, in the one that gives the lower amount: a Discount Obligation in the excess counts at the lower of its purchase price and its Market Value.

## Coverage tests

    Par Value Ratio         = ACPA / Principal Amount Outstanding of the class and every class above it      (p.120)
    Interest Coverage Ratio = Interest Coverage Amount / scheduled interest on the same Notes               (p.120)
    Interest Coverage Amount = Interest Account + scheduled interest due in the Due Period but not received
                               (excluding Defaulted Obligations) - amounts payable at clauses (A) to (H)   (pp.141-142)
    cushion                 = numerator - required ratio x denominator

| Test | Required | Source |
|---|---|---|
| Class A/B, C, D, E par value | 130.85%, 121.74%, 114.30%, 107.86% | p.297 |
| Class F par value | 105.89%, after the Reinvestment Period | p.297 |
| Reinvestment Test (Class F par value) | 105.89%, during the Reinvestment Period | p.297 |
| Class A/B, C, D interest coverage | 120%, 110%, 105% | p.297 |
| Event of Default | Aggregate Collateral Balance / Class A at least 102.5% | p.221 |

## Collateral quality tests

    Moody's WARF  = sum(par x Moody's Rating Factor of the default probability rating) / sum(par), Defaulted Obligations
                    left out, rounded up to a whole number                                               (p.280)
    Fitch WARF    = sum(par x Fitch Rating Factor) / sum(par) over every Portfolio Asset, rounded down to 0.01   (p.289)
    Moody's WARR  = sum(par x Moody's Recovery Rate) / sum(par), Defaulted Obligations left out, to the nearest 0.1%   (p.282)
    Fitch WARR    = sum(par x Fitch Recovery Rate) / sum(par), rounded up to 0.1%                          (p.290)
    WAL           = sum(par x Average Life) / sum(par), Defaulted Obligations left out                     (p.291)
    Average Life  = sum(years to each scheduled principal payment, rounded to 0.01, x the payment) / sum(payments)
    WAL limit     = 8.5 years (Issue Date to September 29, 2031) - full quarters since the Issue Date / 4

The Moody's Recovery Rate depends on how many notches the asset's own rating sits above or below the obligor's default probability rating: for a senior secured loan 45% at the same rating, 50% one notch above, 60% two or more, 40%, 30% and 20% one, two and three or more below (Annex B, p.389). The Fitch Recovery Rate comes from a Fitch recovery rating (RR1 95% to RR6 5%) or, without one, from the asset type and country group: 65% for a senior secured loan and 60% for a senior secured bond in a group 2 country (p.290).

Diversity Score (p.279): Defaulted Obligations left out, each obligor counts min(1, its par / the average obligor par); the counts are summed by Moody's industry and each sum is mapped to the Diversity Score Table, taking the lower score between two rows (pp.279-280); the industry scores are summed.

Weighted Average Floating Spread (pp.282-284):

    (Aggregate Funded Spread + Aggregate Unfunded Spread + Aggregate Excess Funded Spread) / par of floating rate assets,
    rounded up to 0.01%

    Aggregate Funded Spread        = sum of funded par x (margin + max(0, floor - max(EURIBOR, 0)))
    Aggregate Unfunded Spread      = sum of undrawn commitments x commitment fee
    Aggregate Excess Funded Spread = the Notes' EURIBOR x max(0, Aggregate Principal Balance - EUR 300m Target Par Amount)
    Weighted Average Coupon Adjustment = (weighted fixed coupon - 4.5%) x fixed rate par / floating rate par      (pp.284-285)

The spread tests compare the floating spread plus the coupon adjustment with the elected minimum. With the trustee's figures for April 3, 2025: (12,571,800.53 + 268,561.07) / 305,643,126.27 = 4.2011%, rounded up to 4.21%, plus 0.02% = 4.23%.

Limits for the elected cases (pp.278-288):

    Moody's matrix WARF = Moody's Test Matrix at the elected spread row (4.30%) and diversity column (40),
                          interpolated between rows: (2,881 + 2,948) / 2 = 2,914.5
    recovery adjustment = max(0, (min(WARR, 60%) x 100 - 45) x 66 when the floating spread is above 4.0% up to 5.4%)
    maximum WARF        = min(3,350, matrix WARF + recovery adjustment)
    minimum Moody's WARR = max(35%, 45% - max(0, matrix WARF - WARF) / 70 / 100), 70 when the spread is above 3.8% up to 4.4%
    minimum spread      = the elected row, 4.30%
    Fitch               = Fitch Test Matrix A at a spread of 4.30% and a WARF of 26: minimum recovery
                          (62.70% + 61.20%) / 2 = 61.95%; maximum WARF 26.00; minimum spread 4.30%

All of the recovery adjustment goes to the WARF test, as the Collateral Administrator applies it when the manager designates nothing. With the trustee's WARR of 45.1% and WARF of 2,885 these give the published 2,921 and 44.58%.

## Portfolio profile tests (pp.274-276)

Each measure is a share of the Aggregate Collateral Balance, with Defaulted Obligations left out of the numerators. Tests (c) to (z) are rounded down to 0.1% and (a) and (b) up before they are compared. The ten largest obligors' 20% limit comes from the Fitch Test Matrix (p.287).

## Payment Date waterfall

    Issuer Fee                 = EUR 250                                                              (p.145)
    Senior Expenses Cap        = 300,000 x 30/360 days of the Due Period / 360
                                 + 0.025% x ACB at the Determination Date x actual days / 360
                                 + what the last three Payment Dates left unused                      (p.161)
    Senior / Sub management fee = 0.15% / 0.35% x ACB at the start of the Due Period x actual days / 360   (pp.161-162)
    Expense Reserve deposit    = min(125,000 + 0.0125% x ACB - reserve balance, cap - expenses paid)  (p.149)

Clauses (B) and (C) pay Trustee Fees and Expenses, then Administrative Expenses by their priority groups, up to the cap less what was paid during the Due Period; the rest waits for clauses (Z) and (AA) after the Notes (pp.171-174).

Cures redeem Notes in the Note Payment Sequence, Class A first, by the smallest amount that makes the class's tests pass again (pp.147, 173):

    par value cure from interest   = senior Notes - ACPA / required ratio
    par value cure from principal  = (required ratio x senior Notes - ACPA) / (required ratio - 1)
    interest coverage cure         = solved with the Notes' interest recomputed on the reduced balances

During the Reinvestment Period, if the Reinvestment Test fails, clause (Y) pays into the Principal Account the lesser of half the Interest Proceeds left and the amount that would cure the test, 105.89% x Rated Notes - ACPA (p.174). Unpaid interest on Classes C to F is deferred and added to their Principal Amount Outstanding (Condition 6(c)). Principal Proceeds pay only what interest could not (clauses (A) to (P), pp.176-177); the rest stays in the Principal Account for reinvestment during the Reinvestment Period (clause (Q)).

Incentive fee threshold (pp.141, 144): the Subordinated Notes reach it when their IRR, with Actual/365 year fractions from the Issue Date and their issue price (87.97% of EUR 26.28m) as the first flow, is at least 12%. The amount still needed on a Payment Date is the past flows' value at that date compounded at 12%, with the sign reversed.

## Reinvestment criteria (pp.303-305)

A purchase during the Reinvestment Period is allowed if, after it:

- each Coverage Test other than the Class F par value test passes, or if it was failing is no lower;
- each Portfolio Profile Test and Collateral Quality Test passes, or if it was failing is maintained or improved;
- the Aggregate Principal Balance is kept, or the balance plus the Principal Account exceeds the Reinvestment Target Par Balance;
- the Principal Account, counting every agreed purchase and sale, is no more than 5% of the Target Par Amount below zero.

## Stress

The weakest 7.5% of the portfolio by par (every Caa loan, then the lowest-priced B3 loans) is marked as defaulted at a price of 40 on the Determination Date, with Moody's Ca and Fitch C ratings. Interest already received is unchanged. The tests and the waterfall are then run again.

## Checking BNY's Payment Date Report (trustee.py)

`clo-admin trustee` takes the real portfolio from the report's asset tables and works BNY's figures out again with the functions above.

    obligor         the asset description up to " - ", lowercased (135 asset lines, 125 obligors on April 3, 2025)
    loans           assets with a loan type in Asset Information I; bonds have none
    fixed rate      Interest Accrual Detail rows with no base index and a rate, which is the coupon
    undrawn         rows with no base index and a zero rate; they stay in the floating par with no spread,
                    as BNY shows an Aggregate Unfunded Spread of zero
    excess spread   the Notes' EURIBOR the report prints (2.785%) x (Aggregate Principal Balance - EUR 300m)
    average life    days from the Determination Date to maturity / 365, to 0.01, with loans taken as bullets
    masked values   the public report prints "***" for confidential credit estimates and private ratings; a measure
                    that needs one is worked out over the assets that show it, and the par left out is reported
    agreement       the recomputed figure, rounded half up to the decimals BNY prints, equals BNY's figure

The tables are joined on security ID and principal balance, because they do not always list the assets in the same order. The Interest Accrual Detail must add up to the Aggregate Principal Balance, and every rating must be on the Moody's or Fitch scale, or the reader stops.
