#!/usr/bin/env python3
"""
Run the full daily morning-ops report: bed-type planning, longstay
complimentary cleaning, early check-in room suggestions, and group arrivals
-- then print a PDF pack for the morning meeting.

Usage:
    python run_daily_report.py \\
        --arrivals sample_data/sample_arrivals.txt \\
        --departures sample_data/sample_departures.txt \\
        --inhouse sample_data/sample_inhouse.txt \\
        --date 26/07/26 \\
        --out output/morning_meeting_pack.pdf \\
        --ooo out_of_order.txt
"""

import argparse

from data_integrity import load_report
from analysis import (
    run_bed_planning, run_longstay_cleaning, run_early_checkin, run_group_arrivals,
    load_ooo_rooms,
)
from report_pdf import build_pdf


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arrivals", required=True, help="Path to the Arrivals export (ARR04 / res_detail)")
    p.add_argument("--departures", required=True, help="Path to the Departures export (DEP01 / departure_all)")
    p.add_argument("--inhouse", required=True, help="Path to the In-House export (gibyroom)")
    p.add_argument("--date", required=True, help="Today's date, format DD/MM/YY, e.g. 26/07/26")
    p.add_argument("--out", default="output/morning_meeting_pack.pdf", help="Where to write the PDF")
    p.add_argument("--ooo", default=None, help="Optional: path to an out-of-order rooms report "
                                                 "(tab-delimited, needs ROOM, BEGIN_DATE, END_DATE)")
    args = p.parse_args()

    print("Loading and repairing exports...")
    arrivals = load_report(args.arrivals)
    departures = load_report(args.departures)
    inhouse = load_report(args.inhouse)

    ooo_rooms = set()
    if args.ooo:
        ooo_rooms = load_ooo_rooms(args.ooo, args.date)
        print(f"  {len(ooo_rooms)} room(s) out of order today: {sorted(ooo_rooms, key=lambda r: (len(r), r))}")

    print("Running bed-planning allocation...")
    bed_planning = run_bed_planning(arrivals, departures, inhouse, args.date, ooo_rooms)
    for rtype, r in bed_planning["by_type"].items():
        flag = f" -- SHORT BY {r['shortage']}" if r["shortage"] else ""
        print(f"  {rtype}: {r['total_arrivals']} arrivals, {r['pool_size']} rooms available{flag}")

    print("Running longstay cleaning schedule...")
    longstay = run_longstay_cleaning(inhouse, args.date)
    print(f"  {len(longstay)} complimentary cleaning(s) due today")

    print("Running early check-in room matching...")
    eci = run_early_checkin(arrivals, departures, inhouse, args.date, ooo_rooms)
    print(f"  {len(eci)} early check-in(s) today")

    print("Running group arrivals summary...")
    groups = run_group_arrivals(arrivals)
    print(f"  {groups['BLOCK_CODE'].nunique() if len(groups) else 0} group(s) today")

    print(f"Building PDF -> {args.out}")
    build_pdf(args.out, args.date, bed_planning, longstay, eci, groups, ooo_count=len(ooo_rooms))
    print("Done.")


if __name__ == "__main__":
    main()
