"""The report: one self-contained HTML page laid out like a trustee's
Payment Date Report, and the CSV files behind every table.

Charts are inline SVG, styles and the small hover script are inline, and
nothing loads from the network.
"""

from __future__ import annotations

import html
import math
import pathlib

import pandas as pd

from .dates import long_date, short_date
from .pipeline import Results
from .terms import RATED

W = 760
WARF = "Moody's Maximum Weighted Average Rating Factor"
WAS = "Moody's Minimum Weighted Average Spread"
ACCOUNT_NAMES = {"interest": "Interest", "principal": "Principal", "revolver": "Revolving Reserve"}
CATEGORY_LABEL = {"timing": "Timing", "short payment": "Short payment", "overpayment": "Overpayment",
                  "misallocation": "Misallocation", "duplicate": "Duplicate", "unidentified": "Unidentified"}


def esc(text) -> str:
    return html.escape(str(text))


def eur(x, digits: int = 2) -> str:
    """1,234,567.89 (minus sign for negatives)."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    value = round(float(x), digits) + 0.0
    return f"{value:,.{digits}f}"


def eurm(x, digits: int = 2, sign: bool = False) -> str:
    """Millions of euros: 12_340_000 -> €12.34m."""
    value = round(float(x) / 1e6, digits) + 0.0
    lead = "+" if sign and value > 0 else ""
    return f"{lead}{'-' if value < 0 else ''}€{abs(value):,.{digits}f}m"


def euro(x, digits: int = 2) -> str:
    value = round(float(x), digits) + 0.0
    return f"{'-' if value < 0 else ''}€{abs(value):,.{digits}f}"


def pct(x, digits: int = 2, sign: bool = False) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    value = round(float(x) * 100, digits) + 0.0
    return f"{value:{'+' if sign else ''}.{digits}f}%"


def margin(x) -> str:
    """Loan margins move in eighths: 5.125%, 4.25%, 3.625%."""
    text = f"{float(x) * 100:.3f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    if len(text.split(".")[1]) < 2:
        text += "0"
    return text + "%"


SMALL = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]


def words(n: int) -> str:
    return SMALL[n] if 0 <= n < len(SMALL) else str(n)


def joined(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------------------
# Tables

def table(headers: list[str], rows: list[list], numeric: list[bool] | None = None, cls: str = "") -> str:
    numeric = numeric or [False] + [True] * (len(headers) - 1)
    head = "".join(f'<th{"" if n else " class=t"}>{esc(h)}</th>' for h, n in zip(headers, numeric))
    body = []
    for row in rows:
        cells = []
        for k, (value, n) in enumerate(zip(row, numeric)):
            tag = "th scope=row" if k == 0 else "td"
            cell_cls = "" if n else " class=t"
            if isinstance(value, tuple):
                value, extra = value
                cell_cls = f' class="{"" if n else "t "}{extra}"'
            cells.append(f"<{tag}{cell_cls}>{value if str(value).startswith('<') else esc(value)}</{tag.split()[0]}>")
        body.append(f"<tr>{''.join(cells)}</tr>")
    return f'<div class="table-wrap {cls}"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def result_cell(passed: bool, applies: bool = True):
    if not applies:
        return ("not tested", "muted")
    return ("Passed", "ok") if passed else ("Failed", "bad")


# ---------------------------------------------------------------------------
# Charts

def _ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.ceil(lo / step) * step
    return [round(start + i * step, 10) for i in range(int((hi - start) / step + 1e-9) + 1)]


def breaks_chart(r: Results) -> str:
    """Open breaks at the end of each business day, by category."""
    daily = r.daily.groupby("date")["open_breaks"].sum()
    days = list(daily.index)
    by_day = {d: [] for d in days}
    for b in r.breaks.itertuples():
        for d in days:
            if b.first_seen <= d and (b.cleared is None or d < b.cleared):
                by_day[d].append(b)
    left, right, top, bottom, height = 36, 12, 12, 30, 190
    plot_w, plot_h = W - left - right, height - top - bottom
    hi = max(max(len(v) for v in by_day.values()), 1)
    hi = max(hi, 4)
    bar_w = plot_w / len(days)
    order = ["timing", "short payment", "misallocation", "duplicate", "unidentified", "overpayment"]
    colors = {"timing": "--s1", "short payment": "--s2", "misallocation": "--s4", "duplicate": "--s5",
              "unidentified": "--s3", "overpayment": "--s6"}
    parts = [f'<svg viewBox="0 0 {W} {height}" class="chart" role="img" aria-label="Open breaks by business day">']
    for t in _ticks(0, hi, 4):
        y = top + plot_h * (1 - t / hi)
        parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" class="axis" text-anchor="end">{int(t)}</text>')
    for i, d in enumerate(days):
        x = left + i * bar_w
        stack = sorted(by_day[d], key=lambda b: order.index(b.category))
        y = top + plot_h
        tip = f"{short_date(d)}: " + ("; ".join(f"{b.break_id} {b.category}" for b in stack) if stack else "no open breaks")
        for b in stack:
            h = plot_h / hi
            y -= h
            parts.append(f'<rect x="{x + 1:.1f}" y="{y + 0.5:.1f}" width="{max(bar_w - 2, 1):.1f}" height="{h - 1:.1f}" '
                         f'style="fill:var({colors[b.category]})" data-tip="{esc(tip)}"/>')
        if not stack:
            parts.append(f'<rect x="{x:.1f}" y="{top}" width="{bar_w:.1f}" height="{plot_h}" class="hit-bar" data-tip="{esc(tip)}"/>')
        if d.day <= 7 and (i == 0 or days[i - 1].month != d.month):
            parts.append(f'<text x="{x:.1f}" y="{height - 10}" class="axis">{d:%b} {d.day}</text>')
    parts.append("</svg>")
    keys = "".join(f'<span class="key"><i class="sq" style="--c:var({colors[c]})"></i>{CATEGORY_LABEL[c]}</span>'
                   for c in order if (r.breaks["category"] == c).any())
    return "\n".join(parts) + f'<div class="legend-row">{keys}</div>'


def coverage_chart(cov: pd.DataFrame) -> str:
    """Each coverage ratio against its required level."""
    rows = cov[cov["applies"]].reset_index(drop=True)
    left, right, row_h, top = 200, 70, 26, 8
    height = top + row_h * len(rows) + 26
    lo, hi = 1.0, max(rows["ratio"].max(), rows["required"].max()) * 1.04
    plot_w = W - left - right

    def x(v):
        return left + plot_w * (v - lo) / (hi - lo)

    parts = [f'<svg viewBox="0 0 {W} {height}" class="chart" role="img" aria-label="Coverage tests against their levels">']
    for t in _ticks(lo, hi, 6):
        parts.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top}" y2="{height - 22}" class="grid"/>')
        parts.append(f'<text x="{x(t):.1f}" y="{height - 6}" class="axis" text-anchor="middle">{t * 100:.0f}%</text>')
    for i, row in rows.iterrows():
        y = top + i * row_h
        name = row["test"].replace(" Par Value", " par value").replace(" Interest Coverage", " interest coverage").replace(
            "Reinvestment Test (Class F par value)", "Reinvestment Test")
        color = "--pos" if row["passed"] else "--neg"
        tip = f"{row['test']}: {pct(row['ratio'])} against {pct(row['required'])}, cushion {eurm(row['cushion'])}"
        parts.append(f'<text x="{left - 10}" y="{y + row_h / 2 + 4:.1f}" class="axis" text-anchor="end">{esc(name)}</text>')
        parts.append(f'<rect x="{left}" y="{y + 7}" width="{max(x(row["ratio"]) - left, 1):.1f}" height="{row_h - 14}" rx="2" '
                     f'style="fill:var(--bar)" data-tip="{esc(tip)}"/>')
        parts.append(f'<line x1="{x(row["required"]):.1f}" x2="{x(row["required"]):.1f}" y1="{y + 3}" y2="{y + row_h - 3}" '
                     f'class="req" style="stroke:var({color})"/>')
        parts.append(f'<text x="{x(row["ratio"]) + 6:.1f}" y="{y + row_h / 2 + 4:.1f}" class="value">{pct(row["ratio"])}</text>')
    parts.append("</svg>")
    passed = rows["passed"].astype(bool)
    keys = ['<span class="key"><i class="sq" style="--c:var(--bar)"></i>Ratio</span>']
    if passed.any():
        keys.append('<span class="key"><i style="--c:var(--pos)"></i>Required level, passed</span>')
    if not passed.all():
        keys.append('<span class="key"><i style="--c:var(--neg)"></i>Required level, failed</span>')
    return "\n".join(parts) + f'<div class="legend-row">{"".join(keys)}</div>'


def uses_chart(groups: list[tuple[str, float, float, str]], chart_id: str) -> str:
    """Where Interest Proceeds went, base case beside the stress."""
    left, right, row_h, top = 190, 70, 30, 8
    height = top + row_h * len(groups) + 26
    hi = max(max(b, s) for _, b, s, _ in groups) * 1.08
    plot_w = W - left - right

    def x(v):
        return left + plot_w * v / hi

    parts = [f'<svg viewBox="0 0 {W} {height}" class="chart" role="img" id="{chart_id}">']
    for t in _ticks(0, hi, 5):
        parts.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top}" y2="{height - 22}" class="grid"/>')
        parts.append(f'<text x="{x(t):.1f}" y="{height - 6}" class="axis" text-anchor="middle">{eurm(t, 1)}</text>')
    for i, (name, base, stress, _) in enumerate(groups):
        y = top + i * row_h
        parts.append(f'<text x="{left - 10}" y="{y + row_h / 2 + 4:.1f}" class="axis" text-anchor="end">{esc(name)}</text>')
        parts.append(f'<rect x="{left}" y="{y + 5}" width="{max(x(base) - left, 0.5):.1f}" height="9" rx="2" style="fill:var(--s1)" '
                     f'data-tip="{esc(name)}, as reported: {euro(base)}"/>')
        parts.append(f'<rect x="{left}" y="{y + 15}" width="{max(x(stress) - left, 0.5):.1f}" height="9" rx="2" style="fill:var(--s2)" '
                     f'data-tip="{esc(name)}, stress: {euro(stress)}"/>')
        parts.append(f'<text x="{max(x(base), x(stress)) + 6:.1f}" y="{y + row_h / 2 + 4:.1f}" class="small">{eurm(base)} / {eurm(stress)}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + ('<div class="legend-row"><span class="key"><i class="sq" style="--c:var(--s1)"></i>As reported</span>'
                               '<span class="key"><i class="sq" style="--c:var(--s2)"></i>Stress</span></div>')


# ---------------------------------------------------------------------------
# Findings

def findings(r: Results) -> list[str]:
    dd = r.determination_date
    t = r.tests[dd]
    out = []
    b = r.breaks
    found = int((r.planted["found"] != "").sum())
    extra = len(b) - found
    open_ = b[b["status"] == "open"].sort_values("age", ascending=False)
    oldest = open_.iloc[0]
    kinds: dict[str, set] = {}
    for i in r.items:
        kinds.setdefault(i.ref, set()).add(i.kind)
    open_bits = []
    for row in open_.sort_values("amount").itertuples():
        kind = "trade" if "trade" in kinds.get(row.ref, set()) else next(iter(kinds.get(row.ref, {""})))
        if row.category == "timing":
            open_bits.append(f"a {euro(abs(row.amount))} {'repayment' if kind == 'repayment' else 'payment'} not yet received")
        elif row.category == "short payment" and kind == "trade":
            open_bits.append(f"{euro(abs(row.amount))} of delayed compensation the seller did not net")
        elif row.category == "short payment":
            open_bits.append(f"{euro(abs(row.amount))} of interest the agent paid short")
        elif row.category == "unidentified":
            open_bits.append(f"{euro(row.amount)} that arrived with no reference")
        else:
            open_bits.append(f"{euro(row.amount)} ({row.category})")
    out.append(
        f"The reconciliation found all {found} errors planted in the bank statement and raised {words(extra)} false "
        f"alarm{'s' if extra != 1 else ''}. By {long_date(dd)}, {words(len(b) - len(open_))} were cleared and "
        f"{words(len(open_))} are open: {joined(open_bits)}. The oldest is the unidentified receipt of {long_date(oldest.since)}, "
        f"{oldest.age} business days old.")
    diffs = r.checks[~r.checks["agrees"]]
    causes = []
    if diffs["explanation"].str.contains("margin").any():
        causes.append("one agent left a margin step-up it had announced out of its own rate set")
    if diffs["explanation"].str.contains("Actual/365").any():
        causes.append("another worked out interest on an Actual/365 day count")
    ratchet = b[(b["category"] == "short payment") & (b["status"] == "cleared")]
    paid_late = (f" The first made up the shortfall {words(int(ratchet['age'].iloc[0]))} business days later." if len(ratchet) else "")
    out.append(
        f"Of {len(r.checks):,} figures in {r.checks['notice_id'].nunique()} agent notices, {words(diffs['notice_id'].nunique())} "
        f"notices disagreed with our own figures before any cash arrived: {joined(causes)}. Both mistakes turned into short "
        f"payments.{paid_late}")
    cov = t.coverage[t.coverage["applies"]]
    pv = cov[cov["kind"].isin(["par_value", "reinvestment"])]
    tight = pv.sort_values("cushion").iloc[0]
    e = cov[cov["test"] == "Class E Par Value"].iloc[0]
    out.append(
        f"Every coverage test passes on {long_date(dd)}. The tightest is the {tight['test'].replace(' (Class F Par Value)', '')}: "
        f"the Class F par value ratio is {pct(tight['ratio'])} against {pct(tight['required'])}, so the Adjusted Collateral "
        f"Principal Amount could fall by {eurm(tight['cushion'], 1)} before half of the equity's interest is diverted. The "
        f"Class E test, the last one that pays down Class A, has {eurm(e['cushion'], 1)} to spare.")
    q = {d: x.quality.set_index("test") for d, x in r.tests.items()}
    dates = sorted(q)
    was = [q[d].loc[WAS, "value"] for d in dates]
    limit = q[dd].loc[WAS, "limit"]
    reprices = int(r.book.notices["detail"].str.startswith("Repricing").sum())
    warf = q[dd].loc[WARF]
    out.append(
        f"The spread tests fail: the weighted average spread is {pct(was[-1])} against a minimum of {pct(limit)}, down from "
        f"{pct(was[0])} on {long_date(dates[0])} after {words(reprices)} repricings, the prepayment of a loan paying "
        f"{pct(0.0525)} and purchases at tighter margins. Moody's WARF is {warf['value']:,.0f} against a limit of "
        f"{warf['limit']:,.0f}. While the spread fails, every trade has to keep it level or raise it.")
    ev = r.events
    base, nd, ndf = ev.loc["As reported"], ev.loc["Without the downgrade"], ev.loc["Without the default"]
    out.append(
        f"The downgrade of {ev.attrs['downgrade_obligor']} to Caa2 added {base[WARF] - nd[WARF]:.0f} "
        f"points of WARF and took the Moody's Caa bucket from {pct(nd['moodys_caa'], 1)} to {pct(base['moodys_caa'], 1)}. It did not "
        f"touch the par value tests, because the bucket stays under the {pct(0.075, 1)} at which the haircut starts.")
    out.append(
        f"The default of {ev.attrs['default_obligor']} cost {eurm(ndf['ACPA'] - base['ACPA'])} of Adjusted Collateral Principal "
        f"Amount, since the {eurm(2e6, 1)} loan now counts at the {100 * ev.attrs['sale_price']:.0f} it was sold for, and "
        f"{euro(ev.attrs['missed_interest'])} of interest. Without it the Class E ratio would be "
        f"{(ndf['Class E Par Value'] - base['Class E Par Value']) * 100:.2f} points higher.")
    props = r.proposals
    p1, p2 = props["1"], props["2"]

    def was_change(p):
        c = p["checks"].set_index("test").loc["Moody's Minimum Weighted Average Spread"]
        return c["before"], c["after"]

    b1, a1 = was_change(p1)
    b2, a2 = was_change(p2)
    out.append(
        f"Of two trades checked against the reinvestment criteria, the first (selling a loan at a margin of "
        f"{margin(_sold_margin(r, p1))} to buy one at {margin(0.0425)}) would lower the spread from {pct(b1)} to {pct(a1)} and is "
        f"blocked. The second sells a {margin(_sold_margin(r, p2))} loan instead, raises the spread to {pct(a2)} and is allowed, "
        f"though the test still fails.")
    w = r.waterfall
    steps = w["steps"]
    notes_total = sum(r.waterfall_inputs.note_interest.values())
    fees = float(steps.loc[(steps["priority"] == "interest") & steps["clause"].isin(["A", "B", "C", "F", "Z", "AA", "BB"]), "paid"].sum())
    out.append(
        f"On {long_date(r.payment_date)}, {eurm(r.interest['available'])} of Interest Proceeds pays the Notes' "
        f"{eurm(notes_total)} of interest in full, {eurm(fees)} of fees and expenses, and {eurm(w['sub_paid'])} to the "
        f"Subordinated Notes, which still need {eurm(r.irr['needed_before'] - w['sub_paid'], 1)} more to reach the 12% IRR at "
        f"which the incentive fee starts.")
    st = r.stress
    sw = st["waterfall"]["steps"]
    t_cure = float(sw.loc[(sw["priority"] == "interest") & (sw["clause"] == "T"), "paid"].sum())
    k_cure = float(sw.loc[(sw["priority"] == "principal") & (sw["clause"] == "K"), "paid"].sum())
    failed = list(st["tests"].coverage.loc[~st["tests"].coverage["passed"] & st["tests"].coverage["applies"], "test"])
    names = ["the " + f.replace(" (Class F Par Value)", "").replace("Par Value", "par value test") for f in failed]
    out.append(
        f"If the weakest {pct(0.075, 1)} of the portfolio ({eurm(st['par'], 1)}) defaulted on {long_date(dd)} and was marked at "
        f"40, {joined(names)} would fail. The waterfall would then pay down Class A with the {eurm(t_cure)} of interest "
        f"left after Class E's coupon and {eurm(k_cure)} of Principal Proceeds. Class F's interest would be deferred and the "
        f"Subordinated Notes would get nothing.")
    return out


def _sold_margin(r: Results, proposal: dict) -> float:
    pid = proposal["rows"].loc[proposal["rows"]["side"] == "sell", "position_id"].iloc[0]
    snap = r.snapshots[r.determination_date].positions
    return float(snap.loc[snap["position_id"] == pid, "margin"].iloc[0])


# ---------------------------------------------------------------------------
# Sections

def recon_section(r: Results) -> str:
    b = r.breaks
    rows = []
    for x in b.itertuples():
        status = (f"cleared {short_date(x.cleared)}", "ok") if x.status == "cleared" else ("open", "bad")
        rows.append([x.break_id, short_date(x.since), ACCOUNT_NAMES[x.account], CATEGORY_LABEL[x.category], eur(x.amount),
                     str(x.age), status, x.root_cause])
    breaks_table = table(["Break", "Since", "Account", "Kind", "EUR", "Business days", "Status", "Cause"], rows,
                         [False, False, False, False, True, True, False, False], cls="wide")
    planted = table(["Planted", "What was planted", "Found as", "Status on the Determination Date"],
                    [[p.break_id, p.what, p.found or "missed", p.found_status or ""] for p in r.planted.itertuples()],
                    [False, False, False, False])
    diffs = r.checks[~r.checks["agrees"]]
    fmt = {"interest": eur, "fee": eur}
    notice_rows = [[d.notice_id, short_date(d.notice_date), d.position, d.field,
                    fmt.get(d.field, lambda v: pct(v, 4))(d.agent), fmt.get(d.field, lambda v: pct(v, 4))(d.ours), d.explanation]
                   for d in diffs.itertuples()]
    notice_table = table(["Notice", "Date", "Loan", "Figure", "Agent", "Ours", "Why"], notice_rows,
                         [False, False, False, False, True, True, False], cls="wide")
    dd = r.determination_date
    last = r.daily[r.daily["date"] == r.daily["date"].max()].set_index("account")
    bal_rows = []
    for acct in ("interest", "principal", "revolver"):
        x = last.loc[acct]
        bal_rows.append([ACCOUNT_NAMES[acct], eur(x["statement"]), eur(x["expected"]), eur(x["difference"]), str(int(x["open_breaks"]))])
    balances = table(["Account", "Bank statement", "Our books", "Difference", "Open breaks"], bal_rows)
    return f"""
<h2>Cash reconciliation</h2>
<p>Every business day from {long_date(r.start)} to {long_date(dd)}, each line on the bank statement is matched to what our
books expected by its payment reference and account. Interest is our own calculation from each loan's rate, margin and days
held; the agents' figures are checked against it separately. A break is any reference where the two differ, and its age counts
deal Business Days, which skip London, Dublin and T2 holidays.</p>
{breaks_chart(r)}
<h3>Breaks</h3>
{breaks_table}
<h3>Balances at the close of {long_date(dd)}</h3>
{balances}
<p class="note">On every day the breaks on an account add up to the difference between the statement and our books.</p>
<h3>The planted errors</h3>
<p>The statement was made with {words(len(r.planted))} errors in it. The matcher never sees this list.</p>
{planted}
<h3>Agent notices that disagreed with our figures</h3>
<p>{len(r.checks):,} figures in {r.checks['notice_id'].nunique()} rate set, payment and fee notices were recomputed.</p>
{notice_table}
"""


def acpa_section(r: Results) -> str:
    dd = r.determination_date
    t = r.tests[dd]
    a = t.acpa
    snap = r.snapshots[dd]
    excess = a["excess"]
    rows = [
        ["Portfolio Assets other than Defaulted and Discount Obligations", eur(a["performing_par"])],
        ["Principal Account, trade date basis", eur(a["principal_cash"])],
        ["Defaulted Obligations at the lower of their Moody's and Fitch Collateral Values", eur(a["defaulted_value"])],
        ["Discount Obligations at purchase price", eur(a["discount_value"])],
        ["Less the Excess Caa/CCC Adjustment Amount", eur(-a["caa_ccc_adjustment"])],
        ["Purchased Accrued Interest not yet received", eur(a["purchased_accrued_interest"])],
        [("Adjusted Collateral Principal Amount", "strong"), (eur(a["total"]), "strong")],
    ]
    pending = [tr for tr in r.book.trades.itertuples() if tr.trade_date <= dd and (tr.settle_date is None or tr.settle_date > dd)]
    pend_text = joined([f"a {'purchase' if tr.side == 'buy' else 'sale'} of {eurm(float(tr.par), 1)} agreed on {long_date(tr.trade_date)}"
                        for tr in pending])
    return f"""
<h2>Collateral on {long_date(dd)}</h2>
<p>{len(snap.positions)} positions in {snap.positions['obligor_id'].nunique()} borrowers, with a par of {eurm(t.principal_balance)}.
The tests use trade dates (p.297): {pend_text} count as done, so the Principal Account on that basis is {eurm(snap.principal_cash)},
though the account itself holds {eurm(float(r.daily[(r.daily['account'] == 'principal')].iloc[-1]['expected']))}.</p>
{table(["Adjusted Collateral Principal Amount (p.113)", "EUR"], rows)}
<p class="note">The Caa/CCC Excess is the larger of Moody's Caa ({pct(excess['moodys_bucket'] / t.collateral_balance, 1)} of the
Aggregate Collateral Balance) and Fitch CCC ({pct(excess['fitch_bucket'] / t.collateral_balance, 1)}) over 7.5%. Both are under
it, so no loan is marked down to its price.</p>
"""


def coverage_section(r: Results) -> str:
    dd = r.determination_date
    t = r.tests[dd]
    cov = t.coverage
    rows = []
    for x in cov.itertuples():
        rows.append([x.test, eur(x.numerator), eur(x.denominator), pct(x.ratio), pct(x.required),
                     eur(x.cushion) if x.applies else "", result_cell(x.passed, x.applies), f"p.{x.page}"])
    main = table(["Test", "Numerator", "Denominator", "Ratio", "Required", "Cushion", "Result", "Source"], rows,
                 [False, True, True, True, True, True, False, True], cls="wide")
    dates = sorted(r.tests)
    trend_rows = []
    for name in cov.loc[cov["applies"], "test"]:
        vals = []
        for d in dates:
            c = r.tests[d].coverage.set_index("test")
            vals.append(pct(c.loc[name, "ratio"]) if name in c.index else "")
        trend_rows.append([name] + vals)
    trend = table(["Test"] + [short_date(d) for d in dates], trend_rows)
    eod = t.event_of_default
    ica = r.interest["coverage_amount"]
    return f"""
<h2>Coverage tests</h2>
<p>Par value tests divide the Adjusted Collateral Principal Amount by the Notes of the class tested and every class above it.
Interest coverage tests divide the Interest Coverage Amount, {eurm(ica)}, by the interest due on the same Notes: the Interest
Account, plus scheduled interest not yet received, less what the Payment Date pays ahead of the Notes (p.141). The cushion is
how far the numerator could fall before the test fails. During the Reinvestment Period the Class F test is the Reinvestment
Test.</p>
{coverage_chart(cov)}
{main}
<p class="note">Event of Default test (p.221): the Aggregate Collateral Balance, Defaulted Obligations at market value, over the
Class A Notes is {pct(eod['ratio'])} against {pct(eod['required'])}.</p>
<h3>At each measurement date</h3>
{trend}
"""


def quality_section(r: Results) -> str:
    dd = r.determination_date
    t = r.tests[dd]
    m = t.metrics
    rows = []
    for x in t.quality.itertuples():
        fmt = (lambda v: f"{v:,.0f}") if "Rating Factor" in x.test and "Moody" in x.test else \
            (lambda v: f"{v:.2f}") if ("Rating Factor" in x.test or "Life" in x.test or "Diversity" in x.test) else pct
        op = "at least" if x.kind == "min" else "at most"
        rows.append([x.test, fmt(x.value), f"{op} {fmt(x.limit)}", result_cell(x.passed), f"p.{x.page}"])
    main = table(["Test", "Value", "Limit", "Result", "Source"], rows, [False, True, True, False, True])
    dates = sorted(r.tests)
    trend_rows = []
    for name in ["Moody's Minimum Weighted Average Spread", "Moody's Maximum Weighted Average Rating Factor",
                 "Moody's Minimum Diversity", "Fitch Maximum Weighted Average Rating Factor", "Weighted Average Life"]:
        vals = []
        for d in dates:
            v = r.tests[d].quality.set_index("test").loc[name, "value"]
            vals.append(pct(v) if "Spread" in name else f"{v:,.0f}" if "Moody's Maximum" in name else f"{v:.2f}")
        trend_rows.append([name] + vals)
    trend = table(["Test"] + [short_date(d) for d in dates], trend_rows)
    sp, mo, fi = m["spread"], m["moodys"], m["fitch"]
    spread_rows = [
        ["Aggregate Funded Spread", eur(sp["funded_spread"])],
        ["Aggregate Unfunded Spread", eur(sp["unfunded_spread"])],
        ["Aggregate Excess Funded Spread", eur(sp["excess_funded_spread"])],
        ["Par of floating rate assets", eur(sp["floating_par"])],
        ["Weighted Average Floating Spread, rounded up", pct(sp["wafs"])],
        ["Weighted Average Coupon Adjustment", pct(sp["coupon_adjustment"])],
        [("Spread for the tests", "strong"), (pct(sp["total"]), "strong")],
    ]
    return f"""
<h2>Collateral quality tests</h2>
{main}
<h3>How the limits are set</h3>
<p>The manager elected the Moody's Test Matrix case with a minimum spread of {pct(mo['min_was'])} and a minimum Diversity Score
of {mo['min_diversity']:.0f}. Between the matrix rows for 4.20% and 4.40% the maximum WARF is {mo['matrix_warf']:,.1f}. The
recovery rate of {pct(m['moodys_warr'], 1)} adds {mo['recovery_adjustment']:.1f} points, for a limit of {mo['max_warf']:,.1f}
(pp.278-282). The Moody's minimum recovery rate is 45% less (matrix WARF less actual WARF) / 70 / 100: {pct(mo['min_warr'])}.
On Fitch Test Matrix A, at a spread of {pct(fi['min_was'])} and a WARF of {fi['max_warf']:.0f}, the minimum recovery rate is
{pct(fi['min_warr'])} (p.287).</p>
<h3>The spread</h3>
{table(["Weighted Average Spread (pp.282-285)", "EUR or percent"], spread_rows)}
<p class="note">The excess funded spread is the Notes' EURIBOR of {pct(r.snapshots[dd].note_euribor, 3)} on the par held over the
EUR 300m Target Par Amount. The coupon adjustment credits fixed rate bonds for the part of their coupon above 4.5%.</p>
<h3>At each measurement date</h3>
{trend}
"""


def profile_section(r: Results) -> str:
    t = r.tests[r.determination_date]
    rows = []
    for x in t.profile.itertuples():
        op = "at least" if x.kind == "min" else "at most"
        rows.append([f"({x.code}) {x.test}" if len(x.code) == 1 else x.test, pct(x.value, 1), f"{op} {pct(x.limit, 1)}",
                     result_cell(x.passed), f"p.{x.page}"])
    return f"""
<h2>Portfolio profile tests</h2>
<p>Each limit is a share of the Aggregate Collateral Balance, with Defaulted Obligations left out of the numerators and counted
in the balance at the lower of their two Collateral Values. Shares are rounded down to 0.1%, or up for (a) and (b) (p.276).
Tests that cannot bite here (participations, non-euro assets and the rest) are at zero.</p>
{table(["Test", "Value", "Limit", "Result", "Source"], rows, [False, True, True, False, True])}
"""


def events_section(r: Results) -> str:
    ev = r.events
    labels = [
        ("Class A/B Par Value", pct), ("Class D Par Value", pct), ("Class E Par Value", pct),
        ("Reinvestment Test (Class F Par Value)", pct), ("Class A/B Interest Coverage", pct),
        ("Moody's Maximum Weighted Average Rating Factor", lambda v: f"{v:,.0f}"),
        ("Moody's Minimum Weighted Average Spread", pct), ("moodys_caa", lambda v: pct(v, 1)),
        ("fitch_ccc", lambda v: pct(v, 1)), ("ACPA", eur),
    ]
    names = {"moodys_caa": "Moody's Caa share", "fitch_ccc": "Fitch CCC share", "ACPA": "ACPA (EUR)",
             "Reinvestment Test (Class F Par Value)": "Reinvestment Test"}
    rows = [[names.get(k, k)] + [f(ev.loc[c, k]) for c in ev.index] for k, f in labels]
    down = r.book.rating_actions.sort_values("date").iloc[0]
    w = next(iter(r.book.defaults))
    return f"""
<h2>What the downgrade and the default did</h2>
<p>On {long_date(down['date'])} Moody's cut {esc(ev.attrs['downgrade_obligor'])} from B3 to Caa2 and Fitch from B- to CCC. On
{long_date(r.book.defaults[w])} {esc(ev.attrs['default_obligor'])} missed an interest payment, which makes its loan a Defaulted
Obligation at once (p.128), and the manager agreed to sell it at {100 * ev.attrs['sale_price']:.0f}. Each column runs the
{long_date(r.determination_date)} tests with one event undone.</p>
{table(["", *ev.index], rows)}
<p class="note">Undoing the default puts the loan back at par with its earlier ratings, takes out the pending sale and adds back
the {euro(ev.attrs['missed_interest'])} of interest it did not pay.</p>
"""


def trades_section(r: Results) -> str:
    rows = []
    book = r.book
    for t in book.trades.itertuples():
        s = r.settlements[t.trade_id]
        pos = book.positions.loc[t.position_id]
        rows.append([t.trade_id, short_date(t.trade_date), "Buy" if t.side == "buy" else "Sell", f"{pos['obligor']}",
                     eur(float(t.par), 0), f"{100 * float(t.price):.3f}", t.kind,
                     short_date(s.delayed_settlement_date) if t.kind != "bond" else "",
                     short_date(s.settle_date) if s.settle_date else "pending", str(s.delay_days or ""),
                     eur(s.interest_to_buyer) if s.delay_days else "", eur(s.carry_to_seller) if s.delay_days else "",
                     eur(s.accrued) if s.accrued else ""])
    return f"""
<h2>Trades and LMA settlement</h2>
<p>Par trades should settle ten business days after the trade date and distressed trades twenty (London and T2 days). When a
trade settles late, the seller pays the buyer the interest from that date to settlement, and the buyer pays the seller a cost
of carry on the price at the average of one-month EURIBOR over the delay. Bonds settle in two days with accrued interest, which
the deal treats as Purchased Accrued Interest when principal pays for it.</p>
{table(["Trade", "Traded", "Side", "Borrower", "Par", "Price", "Kind", "Due to settle", "Settled", "Delay (days)",
        "Interest to buyer", "Carry to seller", "Accrued"], rows,
       [False, False, False, False, True, True, False, False, False, True, True, True, True], cls="wide")}
"""


def proposals_section(r: Results) -> str:
    out = []
    for key, p in r.proposals.items():
        rows = p["rows"]
        sell = rows[rows["side"] == "sell"].iloc[0]
        buy = rows[rows["side"] == "buy"].iloc[0]
        snap = r.snapshots[r.determination_date].positions
        sold = snap[snap["position_id"] == sell["position_id"]].iloc[0]
        checks = p["checks"]
        show = checks[checks["verdict"] != "passes"]
        moved = checks[checks["test"].isin(["Moody's Maximum Weighted Average Rating Factor", "Moody's Minimum Weighted Average Spread",
                                            "Moody's Minimum Diversity", "Class E Par Value"])]
        rows_out = []
        for c in pd.concat([moved, show]).drop_duplicates("test").itertuples():
            fmt = (lambda v: f"{v:,.0f}") if "Rating Factor" in c.test else (lambda v: f"{v:.2f}") if "Diversity" in c.test else pct
            rows_out.append([c.test, fmt(c.before), fmt(c.after), (c.verdict, "ok" if c.ok else "bad")])
        verdict = "Allowed" if p["allowed"] else "Blocked"
        out.append(f"""
<h3>Proposal {key}: {verdict.lower()}</h3>
<p>Sell {eurm(float(sell['par']))} of {esc(sold['obligor'])} ({sold['moodys_rating']}, margin {margin(sold['margin'])}) at
{100 * float(sell['price']):.2f}, and buy the same par of a new {buy['moodys_dpr']} loan at a margin of {margin(buy['margin'])}.</p>
{table(["Test", "Before", "After", "Verdict"], rows_out, [False, True, True, False])}
""")
    return f"""
<h2>What-if trade check</h2>
<p>During the Reinvestment Period a purchase must leave each test passing or, if it was already failing, no worse (pp.303-305).
It must also keep the portfolio's par and leave the Principal Account no more than 5% of Target Par below zero. Two proposals,
checked on the {long_date(r.determination_date)} portfolio:</p>
{''.join(out)}
"""


def waterfall_section(r: Results) -> str:
    w = r.waterfall
    steps = w["steps"]
    interest = steps[steps["priority"] == "interest"]
    shown = interest[(interest["due"] > 0.005) | (interest["paid"] > 0.005)]
    rows = [[f"({x.clause})", x.item, eur(x.due), eur(x.paid), eur(x.unpaid) if x.unpaid > 0.005 else ""] for x in shown.itertuples()]
    inp = r.waterfall_inputs
    note_rows = []
    for c in RATED:
        n = w["notes"].set_index("class").loc[c]
        note_rows.append([f"Class {c}", eur(n["balance_before"]), pct(inp.note_rates[c], 3), eur(n["interest_due"]),
                          eur(n["interest_paid"]), eur(n["principal_paid"]), eur(n["balance_after"])])
    p = steps[steps["priority"] == "principal"]
    kept = float(p.loc[p["clause"] == "Q", "paid"].sum())
    by_kind = r.interest["by_kind"]
    sources = [
        ["Interest and coupons received", eur(by_kind.get("interest", 0.0))],
        ["Commitment and consent fees", eur(by_kind.get("fee", 0.0))],
        ["Delayed settlement compensation, net", eur(by_kind.get("delayed_compensation", 0.0))],
        ["Less Purchased Accrued Interest moved to principal", eur(by_kind.get("pai", 0.0))],
        ["Less expenses paid during the Due Period", eur(by_kind.get("expense", 0.0))],
        ["Less interest still owed by agents", eur(-r.interest["owed"])],
        [("Interest Proceeds available", "strong"), (eur(r.interest["available"]), "strong")],
    ]
    cap = inp.senior_expenses_cap
    return f"""
<h2>Payment Date waterfall: {long_date(r.payment_date)}</h2>
<p>The Notes' Interest Period runs from {long_date(r.payment_date.replace(month=1))} for 90 days at EURIBOR of
{pct(r.snapshots[r.determination_date].note_euribor, 3)}, floored at zero. Fees use the Aggregate Collateral Balance at the start
of the Due Period, {eurm(r.interest['acb_start'])}, for its 90 days. The Senior Expenses Cap of {euro(cap)} includes
{euro(sum(float(v) for k, v in r.book.opening.items() if k.startswith('unused_cap_')))} left unused on the last three Payment
Dates (p.161); {euro(inp.expenses_paid_in_period)} of it went on expenses paid during the Due Period.</p>
{table(["Interest Proceeds", "EUR"], sources)}
<h3>Interest Priority of Payments (pp.171-176)</h3>
{table(["Clause", "Item", "Due", "Paid", "Unpaid"], rows, [False, False, True, True, True], cls="wide")}
<p class="note">The other clauses have nothing due. The Subordinated Notes need
{eurm(r.irr['needed_before'])} before this payment to reach a 12% IRR on their issue price (p.141), so clause (HH) pays nothing.</p>
<h3>The Notes</h3>
{table(["Class", "Balance", "Rate", "Interest due", "Interest paid", "Principal paid", "Balance after"], note_rows, cls="wide")}
<h3>Principal Priority of Payments (pp.176-179)</h3>
<p>Nothing is owed under clauses (A) to (P), so the {eurm(kept)} of Principal Proceeds stays in the Principal Account for
reinvestment under clause (Q).</p>
"""


def stress_section(r: Results) -> str:
    st = r.stress
    base_cov = r.tests[r.determination_date].coverage.set_index("test")
    s_cov = st["tests"].coverage.set_index("test")
    rows = []
    for name in base_cov.index:
        if not base_cov.loc[name, "applies"]:
            continue
        rows.append([name, pct(base_cov.loc[name, "ratio"]), pct(s_cov.loc[name, "ratio"]), pct(s_cov.loc[name, "required"]),
                     result_cell(bool(s_cov.loc[name, "passed"]))])
    bw, sw = r.waterfall["steps"], st["waterfall"]["steps"]

    def paid(steps, priority, clauses):
        return float(steps.loc[(steps["priority"] == priority) & steps["clause"].isin(clauses), "paid"].sum())

    groups = [
        ("Fees and expenses", paid(bw, "interest", list("ABCDF") + ["Z", "AA", "BB"]), paid(sw, "interest", list("ABCDF") + ["Z", "AA", "BB"]), ""),
        ("Class A to E interest", paid(bw, "interest", list("IJLOR")), paid(sw, "interest", list("IJLOR")), ""),
        ("Class F interest", paid(bw, "interest", ["U"]), paid(sw, "interest", ["U"]), ""),
        ("Class A paid down", float(r.waterfall["notes"]["principal_paid"].sum()), float(st["waterfall"]["notes"]["principal_paid"].sum()), ""),
        ("Subordinated Notes", r.waterfall["sub_paid"], st["waterfall"]["sub_paid"], ""),
    ]
    chosen = st["snapshot"].positions
    chosen = chosen[chosen["position_id"].isin(st["chosen"])]
    deferred = float(st["waterfall"]["notes"].set_index("class").loc["F", "deferred_interest"])
    notes = st["waterfall"]["notes"].set_index("class")
    k_row = sw[(sw["priority"] == "principal") & (sw["clause"] == "K")].iloc[0]
    full_k, k_paid = float(k_row["due"]), float(k_row["paid"])
    req_e = float(s_cov.loc["Class E Par Value", "required"])
    senior_e = float(notes.loc[["A", "B", "C", "D", "E"], "balance_after"].sum()) - deferred * 0
    e_after = (st["tests"].acpa["total"] - k_paid) / senior_e
    return f"""
<h2>Stress: when a test fails</h2>
<p>The weakest {pct(0.075, 1)} of the portfolio by par, {len(chosen)} loans of {eurm(st['par'])} (every Caa loan, then the lowest
priced B3 loans), defaults on {long_date(r.determination_date)} and is marked at 40. Defaulted Obligations then count at the lower
of market value and recovery rate, which takes {eurm(r.tests[r.determination_date].acpa['total'] - st['tests'].acpa['total'])} off
the Adjusted Collateral Principal Amount. Interest already received is unchanged.</p>
{table(["Test", "As reported", "Stress", "Required", "Stress result"], rows, [False, True, True, True, False])}
{uses_chart(groups, "uses")}
<p>Clause (T) pays down Class A until the Class E test would pass again (p.173). Paid from interest, that takes the senior
Notes less the ACPA divided by {pct(req_e)}, since the ACPA does not change. Interest runs out first, so principal clause (K)
adds what Principal Proceeds there are. A cure paid from principal also takes cash out of the ACPA, which makes it far more
expensive: the full cure would need {eurm(full_k)} of principal against the {eurm(k_paid)} available, and the Class E ratio ends
at {pct(e_after)}. Class F's {euro(deferred)} of interest is deferred and added to its balance (Condition 6(c)). The
Reinvestment Test still fails, but no interest is left for clause (Y) to divert.</p>
"""


def method_section(r: Results) -> str:
    return f"""
<h2>What is real and what is made up</h2>
<ul>
<li>Real: the deal's terms. The Notes, their margins and ratings, the coverage test levels, the Moody's and Fitch test matrices,
the rating factor and recovery tables, the portfolio profile limits, the fees, the Senior Expenses Cap and both Priorities of
Payments come from the Bosphorus CLO VIII DAC offering circular. Page numbers are its printed pages.</li>
<li>Real: EURIBOR, as the ECB's monthly averages of the daily fixings. A loan's rate for an interest period uses the average for
the month in which it was fixed, because the daily fixings are licensed by EMMI.</li>
<li>Real: the Notes' EURIBOR of 2.785% for the Interest Period to {long_date(r.payment_date)} and the test matrix cases the manager
had elected, both from the trustee's report for that Payment Date. Applied to the real deal's own figures in that report, the
code gives back BNY's published interest on every class, its WARF limit of 2,921 and its minimum recovery rates of 44.58% and
61.95%. Those checks are in the tests.</li>
<li>Made up: every borrower, loan, rating, price, agent notice, trade, invoice and bank statement line, and the history of
payments to the Subordinated Notes. The portfolio is built to look like the deal's reported one in total (par, ratings,
spread, industries and the largest borrowers) without using any of its assets. This is not the deal's trustee report.</li>
</ul>
<h2>Method and limits</h2>
<ul>
<li>Business Days are T2, London and Dublin days (p.119); trade settlement and loan dates use London and T2 days.</li>
<li>Loans pay Actual/360 on the days each lender held them. Fixed rate bonds accrue 30/360 and pay their whole coupon to the
holder.</li>
<li>Defaulted Obligations count in the Fitch WARF and recovery rate, as those definitions read, and are left out of the
Moody's ones.</li>
<li>Hedges, non-euro assets, participations, workout obligations and frequency switches are in the rules but not in this
portfolio, so the code does not model them.</li>
<li>Unidentified cash and duplicate credits sit in the Interest Account but are not paid out on the Payment Date until they are
explained.</li>
</ul>
<h2>Sources</h2>
<ul>
<li>Bosphorus CLO VIII DAC, Offering Circular (March 2023), filed with Euronext Dublin.</li>
<li>Bosphorus CLO VIII DAC, Payment Date Report for 15 April 2025 (determination date 3 April 2025), The Bank of New York Mellon
SA/NV, Dublin Branch as Collateral Administrator, filed with Euronext Dublin.</li>
<li>European Central Bank, Euribor 1-month and 3-month, historical close, average of observations through period
(FM.M.U2.EUR.RT.MM.EURIBOR1MD_.HSTA and EURIBOR3MD_.HSTA), ECB Data Portal.</li>
<li>Loan Market Association, secondary trading terms for par and distressed trades (delayed settlement compensation).</li>
</ul>
"""


def render(r: Results) -> str:
    dd = r.determination_date
    t = r.tests[dd]
    cov = t.coverage.set_index("test")
    qual = t.quality.set_index("test")
    open_ = r.breaks[r.breaks["status"] == "open"]
    found = int((r.planted["found"] != "").sum())
    tiles = [
        ("Planted breaks found", f"{found} of {len(r.planted)}"),
        ("Open breaks", f"{len(open_)}, oldest {int(open_['age'].max())} days"),
        ("Class E par value cushion", eurm(cov.loc["Class E Par Value", "cushion"], 1)),
        ("Moody's WARF and limit", f"{qual.loc[WARF, 'value']:,.0f} / {qual.loc[WARF, 'limit']:,.0f}"),
        ("Spread and minimum", f"{pct(qual.loc[WAS, 'value'])} / {pct(qual.loc[WAS, 'limit'])}"),
        ("To the Subordinated Notes", eurm(r.waterfall["sub_paid"])),
    ]
    tile_html = "".join(f'<div class="tile"><div class="k">{esc(k)}</div><div class="v">{esc(v)}</div></div>' for k, v in tiles)
    finding_html = "".join(f"<li>{esc(x)}</li>" for x in findings(r))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CLO collateral administration</title>
<style>{CSS}</style>
</head>
<body>
<main>
<h1>CLO collateral administration</h1>
<p class="sub">Bosphorus CLO VIII DAC's published terms, run on a made-up portfolio of {len(r.snapshots[dd].positions)} positions.
Due Period {long_date(r.start)} to {long_date(dd)}; Payment Date {long_date(r.payment_date)}. Is the cash reconciled, is the
portfolio inside its tests, and is the waterfall right?</p>
<div class="callout">The deal's terms, EURIBOR and two figures from the trustee's report are real. The borrowers, loans, notices,
trades and bank statement are made up, so this is not the deal's own report.</div>
<div class="tiles">{tile_html}</div>
<h2>Findings</h2>
<ol class="findings">{finding_html}</ol>
{recon_section(r)}
{acpa_section(r)}
{coverage_section(r)}
{quality_section(r)}
{profile_section(r)}
{events_section(r)}
{trades_section(r)}
{proposals_section(r)}
{waterfall_section(r)}
{stress_section(r)}
{method_section(r)}
<p class="note">Generated by clo-collateral-admin. CSV files of every table sit next to this report.</p>
</main>
<div id="tip"></div>
<script>{SCRIPT}</script>
</body>
</html>
"""


CSS = """
:root {
  color-scheme: light;
  --bg: #fcfcfb; --panel: #ffffff; --ink: #0b0b0b; --ink-2: #52514e; --ink-3: #7a7974;
  --rule: #e4e3df; --grid: #ecebe7; --bar: #b9cbe3;
  --s1: #2a78d6; --s2: #eb6834; --s3: #1baf7a; --s4: #eda100; --s5: #8a63d2; --s6: #d2499b;
  --pos: #1baf7a; --neg: #e34948; --callout: #f3f1ea;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --bg: #1a1a19; --panel: #222220; --ink: #f0efec; --ink-2: #c3c2b7; --ink-3: #9a998f;
    --rule: #3a3a37; --grid: #2e2e2b; --bar: #3d5778;
    --s1: #3987e5; --s2: #d95926; --s3: #199e70; --s4: #c98500; --s5: #9b7be0; --s6: #d0618f;
    --pos: #199e70; --neg: #e66767; --callout: #2a2926;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #1a1a19; --panel: #222220; --ink: #f0efec; --ink-2: #c3c2b7; --ink-3: #9a998f;
  --rule: #3a3a37; --grid: #2e2e2b; --bar: #3d5778;
  --s1: #3987e5; --s2: #d95926; --s3: #199e70; --s4: #c98500; --s5: #9b7be0; --s6: #d0618f;
  --pos: #199e70; --neg: #e66767; --callout: #2a2926;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }
main { max-width: 860px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 40px 0 8px; padding-top: 16px; border-top: 1px solid var(--rule); }
h3 { font-size: 15px; margin: 22px 0 6px; }
.sub { color: var(--ink-2); margin: 0 0 12px; }
.note { color: var(--ink-2); font-size: 13px; }
.callout { background: var(--callout); border-radius: 8px; padding: 10px 14px; font-size: 14px; margin: 12px 0; }
ol.findings li { margin-bottom: 8px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 20px 0; }
.tile { background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 12px 14px; }
.tile .k { color: var(--ink-2); font-size: 13px; }
.tile .v { font-size: 21px; font-weight: 600; font-variant-numeric: tabular-nums; }
.table-wrap { overflow-x: auto; margin: 8px 0 4px; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; font-size: 13.5px; }
th, td { padding: 6px 8px; border-bottom: 1px solid var(--rule); text-align: right; white-space: nowrap; vertical-align: top; }
thead th { white-space: normal; vertical-align: bottom; color: var(--ink-2); font-weight: 600; }
.wide td.t:last-child { white-space: normal; min-width: 260px; }
@media (min-width: 1120px) { .table-wrap.wide { margin-left: -120px; margin-right: -120px; } }
th:first-child, td:first-child { text-align: left; }
tbody th { font-weight: 500; }
td.t, th.t { text-align: left; }
td.ok { color: var(--pos); font-weight: 600; }
td.bad { color: var(--neg); font-weight: 600; }
td.muted { color: var(--ink-3); }
.strong { font-weight: 700; }
.chart { width: 100%; height: auto; display: block; margin: 4px 0; overflow: visible; }
.chart text { font-size: 12px; }
.chart .small { font-size: 11px; fill: var(--ink-2); }
.chart .axis { fill: var(--ink-2); }
.chart .value { fill: var(--ink); }
.chart .grid { stroke: var(--grid); stroke-width: 1; }
.chart .req { stroke-width: 3; }
.chart .hit-bar { fill: transparent; }
.legend-row { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 8px 0 0; font-size: 13px; color: var(--ink-2); }
.key { display: inline-flex; align-items: center; gap: 6px; }
.key i { display: inline-block; width: 20px; height: 0; border-top: 3px solid var(--c); }
.key i.sq { width: 12px; height: 12px; border: 0; border-radius: 2px; background: var(--c); }
#tip { position: fixed; pointer-events: none; background: var(--panel); color: var(--ink); border: 1px solid var(--rule);
  border-radius: 6px; padding: 6px 9px; font-size: 12.5px; box-shadow: 0 2px 8px rgba(0,0,0,.12); display: none; z-index: 10;
  font-variant-numeric: tabular-nums; max-width: 340px; }
"""

SCRIPT = """
(function () {
  var tip = document.getElementById('tip');
  function move(e) {
    var x = e.clientX + 14, y = e.clientY + 14, r = tip.getBoundingClientRect();
    if (x + r.width > window.innerWidth - 8) x = e.clientX - r.width - 14;
    if (y + r.height > window.innerHeight - 8) y = e.clientY - r.height - 14;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  document.querySelectorAll('[data-tip]').forEach(function (el) {
    el.addEventListener('mouseenter', function (e) { tip.textContent = el.getAttribute('data-tip'); tip.style.display = 'block'; move(e); });
    el.addEventListener('mousemove', move);
    el.addEventListener('mouseleave', function () { tip.style.display = 'none'; });
  });
})();
"""


# ---------------------------------------------------------------------------
# Files

def write_outputs(r: Results, out: pathlib.Path) -> pathlib.Path:
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.html").write_text(render(r), encoding="utf-8")
    r.breaks.to_csv(out / "breaks.csv", index=False)
    r.planted.to_csv(out / "planted_breaks_found.csv", index=False)
    r.daily.to_csv(out / "reconciliation_daily.csv", index=False)
    r.checks.to_csv(out / "notice_checks.csv", index=False)
    from .ledger import items_frame

    items_frame(r.items).to_csv(out / "expected_cash.csv", index=False)
    frames = {"coverage": [], "quality": [], "profile": []}
    for d, t in r.tests.items():
        for name in frames:
            f = getattr(t, name).copy()
            f.insert(0, "date", d)
            frames[name].append(f)
    for name, parts in frames.items():
        pd.concat(parts).to_csv(out / f"{name}_tests.csv", index=False)
    r.snapshots[r.determination_date].positions.to_csv(out / f"positions_{r.determination_date}.csv", index=False)
    r.waterfall["steps"].to_csv(out / "waterfall.csv", index=False)
    r.waterfall["notes"].to_csv(out / "notes.csv", index=False)
    r.stress["waterfall"]["steps"].to_csv(out / "stress_waterfall.csv", index=False)
    r.events.to_csv(out / "event_effects.csv")
    pd.concat([p["checks"].assign(proposal=k) for k, p in r.proposals.items()]).to_csv(out / "proposals.csv", index=False)
    pd.DataFrame([{"trade_id": k, **{f: getattr(s, f) for f in ("side", "kind", "delayed_settlement_date", "settle_date",
                                                                  "delay_days", "price_amount", "accrued", "interest_to_buyer",
                                                                  "carry_to_seller")}, "net_to_buyer": s.net_to_buyer}
                  for k, s in r.settlements.items()]).to_csv(out / "trades.csv", index=False)
    return out / "report.html"
