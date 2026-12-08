"""Command line interface.

    clo-admin download          fetch EURIBOR from the ECB into data/cache
    clo-admin run               run the quarter and write output/report.html
    clo-admin run --sample      the same, on the EURIBOR rows kept in data/sample
    clo-admin trustee           read BNY's Payment Date Report and check its figures
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from . import __version__

EXIT_OK, EXIT_ERROR = 0, 1


def cmd_download(args) -> int:
    from .rates import download

    download(args.cache, refresh=args.refresh)
    return EXIT_OK


def cmd_run(args) -> int:
    from . import pipeline
    from .rates import Euribor
    from .report import eurm, write_outputs

    euribor = Euribor.sample() if args.sample else Euribor.cached(args.cache, refresh=args.refresh)
    r = pipeline.run(euribor)
    path = write_outputs(r, args.out)
    t = r.tests[r.determination_date]
    found = int((r.planted["found"] != "").sum())
    open_ = r.breaks[r.breaks["status"] == "open"]
    cov = t.coverage[t.coverage["applies"]]
    failing = list(t.quality.loc[~t.quality["passed"], "test"]) + list(t.profile.loc[~t.profile["passed"], "test"])
    print(f"Reconciled {len(r.daily['date'].unique())} business days: {found} of {len(r.planted)} planted breaks found, "
          f"{len(r.breaks) - found} others, {len(open_)} open (oldest {int(open_['age'].max())} business days).")
    print(f"Coverage tests on {r.determination_date}: {int(cov['passed'].sum())} of {len(cov)} pass. "
          f"Failing quality or profile tests: {', '.join(failing) or 'none'}.")
    print(f"Payment Date {r.payment_date}: Interest Proceeds {eurm(r.interest['available'])}, "
          f"{eurm(r.waterfall['sub_paid'])} to the Subordinated Notes.")
    print(f"Report: {path}")
    return EXIT_OK


def cmd_trustee(args) -> int:
    from . import trustee
    from .ratings import load_tables
    from .terms import load_deal

    if args.pdf:
        path, source = args.pdf, args.pdf.name
    else:
        source = args.url or trustee.REPORT_URL
        path = trustee.download(source, args.cache, refresh=args.refresh)
    report = trustee.read_report(path)
    frame = trustee.check(report, load_deal(), load_tables())
    summary = trustee.summary(report, frame, source)
    paths = trustee.write_outputs(frame, summary, args.out)
    print(trustee.describe(summary))
    print(f"\nWrote {paths['csv']} and {paths['json']}")
    return EXIT_OK


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="clo-admin", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    cache_help = "where downloads are kept (default data/cache)"

    dl = sub.add_parser("download", help="download EURIBOR from the ECB into the cache")
    dl.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("data/cache"), help=cache_help)
    dl.add_argument("--refresh", action="store_true", help="download again even if the files are cached")
    dl.set_defaults(func=cmd_download)

    rn = sub.add_parser("run", help="run the quarter and write the report")
    rn.add_argument("--sample", action="store_true", help="use the EURIBOR rows in data/sample instead of downloading")
    rn.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("data/cache"), help=cache_help)
    rn.add_argument("--out", type=pathlib.Path, default=pathlib.Path("output"), help="where the report and CSV files go (default output)")
    rn.add_argument("--refresh", action="store_true", help="download EURIBOR again first")
    rn.set_defaults(func=cmd_run)

    tr = sub.add_parser("trustee", help="read BNY's Payment Date Report and check its figures (needs .[report])")
    tr.add_argument("--pdf", type=pathlib.Path, help="a report already on disk, instead of downloading one")
    tr.add_argument("--url", help="where to download the report from (default: the April 2025 Payment Date Report)")
    tr.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("data/cache"), help=cache_help)
    tr.add_argument("--out", type=pathlib.Path, default=pathlib.Path("output"), help="where the CSV and JSON go (default output)")
    tr.add_argument("--refresh", action="store_true", help="download the report again")
    tr.set_defaults(func=cmd_trustee)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError, OSError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
