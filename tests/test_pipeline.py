"""
Regression tests for the daily report pipeline, run against the fictional
sample data in sample_data/. These numbers were verified by hand against
the sample scenario (see README) -- if any of them change unexpectedly,
something in the allocation, pooling, or conversion logic broke.

This exists because several real bugs shipped silently in this project
before being caught by chance in production (a King/Twin conversion
accounting bug, an early check-in scope bug, a floor-parsing bug). None of
those crashed -- they just produced a plausible-looking wrong number. A
test that only checks "did it run without an exception" would have missed
all three. These tests check the actual numbers instead.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_integrity import load_report
from analysis import run_bed_planning, run_longstay_cleaning, run_early_checkin, run_group_arrivals

SAMPLE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data")
TODAY = "26/07/26"


def _load_sample_data():
    arrivals = load_report(os.path.join(SAMPLE_DIR, "sample_arrivals.txt"))
    departures = load_report(os.path.join(SAMPLE_DIR, "sample_departures.txt"))
    inhouse = load_report(os.path.join(SAMPLE_DIR, "sample_inhouse.txt"))
    return arrivals, departures, inhouse


def test_bed_planning_matches_known_scenario():
    arrivals, departures, inhouse = _load_sample_data()
    result = run_bed_planning(arrivals, departures, inhouse, TODAY)
    s3, b4t = result["by_type"]["S3"], result["by_type"]["1B4T"]

    assert s3["total_arrivals"] == 8, f"Expected 8 S3 arrivals, got {s3['total_arrivals']}"
    assert s3["pool_size"] == 28, f"Expected S3 pool of 28, got {s3['pool_size']}"
    assert s3["shortage"] == 0, f"Expected no S3 shortage, got {s3['shortage']}"

    assert b4t["total_arrivals"] == 6, f"Expected 6 1B4T arrivals, got {b4t['total_arrivals']}"
    assert b4t["pool_size"] == 3, f"Expected 1B4T pool of 3, got {b4t['pool_size']}"
    assert b4t["shortage"] == 3, f"Expected 1B4T short by 3, got {b4t['shortage']}"


def test_king_twin_arithmetic_reconciles():
    """
    The exact bug class that shipped once already: King-available and
    Twin-available must always sum to Rooms-available. run_bed_planning()
    already asserts this internally -- this test just makes sure that
    assertion runs at all, by calling the function for both room types.
    """
    arrivals, departures, inhouse = _load_sample_data()
    result = run_bed_planning(arrivals, departures, inhouse, TODAY)
    for rtype, r in result["by_type"].items():
        total = r["twin_available_after"] + r["king_available_after"]
        assert total == r["rooms_available_after"], (
            f"{rtype}: Twin ({r['twin_available_after']}) + King ({r['king_available_after']}) "
            f"= {total}, expected {r['rooms_available_after']}"
        )


def test_no_stayovers_in_sample_data():
    arrivals, departures, inhouse = _load_sample_data()
    result = run_bed_planning(arrivals, departures, inhouse, TODAY)
    assert len(result["stayovers"]) == 0


def test_longstay_cleaning_count():
    _, _, inhouse = _load_sample_data()
    longstay = run_longstay_cleaning(inhouse, TODAY)
    assert len(longstay) == 6, f"Expected 6 longstay cleanings due, got {len(longstay)}"


def test_early_checkin_finds_all_room_types_not_just_s3_1b4t():
    """
    Regression test for the early-check-in scope bug: it used to only scan
    S3/1B4T arrivals, silently missing early check-ins for every other room
    type. The sample data includes zero non-S3/1B4T early check-ins right
    now, so this test just checks the function runs across all types
    without raising -- if a future sample scenario adds an S4/S2A early
    check-in, extend this test to assert it's actually found.
    """
    arrivals, departures, inhouse = _load_sample_data()
    eci = run_early_checkin(arrivals, departures, inhouse, TODAY)
    assert len(eci) == 4, f"Expected 4 early check-ins, got {len(eci)}"
    assert set(eci["room_type"]) <= {"S3", "1B4T", "S2A", "S3A", "S4", "1B4AT"}


def test_group_arrivals_count():
    arrivals, _, _ = _load_sample_data()
    groups = run_group_arrivals(arrivals)
    assert int(groups["rooms"].sum()) == 5, f"Expected 5 group rooms, got {int(groups['rooms'].sum())}"


if __name__ == "__main__":
    # Allow running with plain `python tests/test_pipeline.py` too, not just pytest.
    import traceback
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    passed, failed = 0, 0
    for t in tests:
        try:
            t()
            print(f"PASS: {t.__name__}")
            passed += 1
        except AssertionError as e:
            print(f"FAIL: {t.__name__} -- {e}")
            failed += 1
        except Exception:
            print(f"ERROR: {t.__name__}")
            traceback.print_exc()
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
