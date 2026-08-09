"""
Core daily-ops logic: bed-type allocation, longstay cleaning schedule,
early check-in room suggestions, and group-arrival summaries.

All functions take already-loaded, already-cleaned dataframes (see
data_integrity.py) plus today's date, and return plain dicts / dataframes
that report_pdf.py turns into the printed pack.
"""

import re
import unicodedata
from datetime import datetime

import pandas as pd

from hotel_config import (
    ROOM_TYPE_OF, ROOM_BASELINE, SOLID_BASES,
    KING_CODES, TWIN_CODES, ECI_12PM_CODES, ECI_10AM_CODES, VERIFIED_ROOM_TYPES,
)


# ---------------------------------------------------------------- helpers --

def normalize_name(name) -> str:
    """Order/case/accent/punctuation-independent key for matching guest names."""
    if pd.isna(name):
        return ""
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z]", "", name).upper()
    return "".join(sorted(name))


def normalize_room(room) -> str:
    if pd.isna(room):
        return None
    room = str(room).strip()
    return room.zfill(3) if room.isdigit() and len(room) < 3 else room


def classify_bed_preference(text):
    """Returns 'King', 'Twin', or None (no explicit preference found)."""
    if pd.isna(text) or not str(text).strip():
        return None
    t = str(text).upper()
    if "CAN'T TWIN" in t or "CANT TWIN" in t:
        return "King"
    tokens = re.findall(r"\d*[A-Z]+", t)
    has_king = any(re.sub(r"^\d+", "", tok) in KING_CODES for tok in tokens)
    has_twin = any(re.sub(r"^\d+", "", tok) in TWIN_CODES for tok in tokens)
    if has_king:
        return "King"  # Double/King always wins if both appear
    if has_twin:
        return "Twin"
    return None


def has_package(products, codes) -> bool:
    if pd.isna(products):
        return False
    return any(c.strip() in codes for c in str(products).split(","))


# ---------------------------------------------------------- room pooling --

def load_ooo_rooms(path: str, today: str) -> set:
    """
    Loads an out-of-order rooms report (ROOM, BEGIN_DATE, END_DATE columns,
    tab-delimited) and returns the set of room numbers that are OOO today
    (begin_date <= today <= end_date). A room with no end date is treated
    as OOO indefinitely from its begin date.
    """
    from datetime import datetime

    def parse(d):
        try:
            return datetime.strptime(str(d).strip(), "%d/%m/%y")
        except Exception:
            return None

    today_dt = parse(today)
    df = pd.read_csv(path, sep="\t", dtype=str)
    df = df[df["ROOM"].notna()].copy()
    df["BEGIN_DT"] = df["BEGIN_DATE"].apply(parse)
    df["END_DT"] = df["END_DATE"].apply(parse)

    ooo_today = set()
    for _, r in df.iterrows():
        if r["BEGIN_DT"] is None or r["BEGIN_DT"] > today_dt:
            continue
        if r["END_DT"] is not None and r["END_DT"] < today_dt:
            continue
        ooo_today.add(normalize_room(r["ROOM"]))
    return ooo_today


def build_room_pools(arrivals: pd.DataFrame, departures: pd.DataFrame, inhouse: pd.DataFrame,
                      today: str, ooo_rooms: set = None):
    """
    Returns (vacant_rooms, departure_rooms, unavailable_rooms) as sets of
    room numbers, scoped to S3/1B4T only, ignoring any prior arrival room
    assignment (per this project's operating rule -- see README).

    ooo_rooms: optional set of room numbers currently out of order -- these
    are excluded from both the vacant and same-day-departure pools, since an
    OOO room can't be handed to an arrival no matter how it became free.
    """
    inhouse = inhouse.copy()
    inhouse["ROOM_N"] = inhouse["ROOM"].apply(normalize_room)
    inhouse["DEPARTURE"] = inhouse["DEPARTURE"].astype(str).str.strip()

    departures = departures.copy()
    departures["ROOM_N"] = departures["ROOM"].apply(normalize_room)

    all_master_rooms = set(ROOM_TYPE_OF.keys())
    occupied_any = set(inhouse["ROOM_N"].dropna())
    occupied_staying = set(inhouse[inhouse["DEPARTURE"] != today]["ROOM_N"].dropna())

    vacant_rooms = (all_master_rooms - occupied_any)
    departure_rooms = set(departures["ROOM_N"].dropna()) - occupied_staying

    ooo_rooms = ooo_rooms or set()
    vacant_rooms -= ooo_rooms
    departure_rooms -= ooo_rooms
    unavailable_rooms = occupied_staying | ooo_rooms

    return vacant_rooms, departure_rooms, unavailable_rooms


def find_stayovers(arrivals: pd.DataFrame, departures: pd.DataFrame) -> pd.DataFrame:
    """Guests departing and arriving today under the same normalized name."""
    arr = arrivals.copy()
    dep = departures.copy()
    arr["NAME_KEY"] = arr["FULL_NAME"].apply(normalize_name)
    dep["NAME_KEY"] = dep["GUEST_NAME"].apply(normalize_name)

    dep["ROOM_N"] = dep["ROOM"].apply(normalize_room)

    common = (set(arr["NAME_KEY"]) & set(dep["NAME_KEY"])) - {""}
    rows = []
    for key in common:
        drow = dep[dep["NAME_KEY"] == key].iloc[0]
        arow = arr[arr["NAME_KEY"] == key].iloc[0]
        rows.append({
            "room": drow["ROOM_N"],
            "guest_name": drow["GUEST_NAME"],
            "confirmation_no": arow.get("CONFIRMATION_NO"),
        })
    return pd.DataFrame(rows)


# ------------------------------------------------------------ bed planning --

def run_bed_planning(arrivals: pd.DataFrame, departures: pd.DataFrame, inhouse: pd.DataFrame,
                      today: str, ooo_rooms: set = None) -> dict:
    vacant, dep_rooms, _ = build_room_pools(arrivals, departures, inhouse, today, ooo_rooms)
    available = vacant | dep_rooms

    arr = arrivals[arrivals["ROOM_CATEGORY_LABEL"].isin(["S3", "1B4T"])].copy()
    arr["PREF"] = arr["SPECIAL_REQUESTS"].apply(classify_bed_preference)
    arr["ADULTS"] = pd.to_numeric(arr["ADULTS"], errors="coerce").fillna(1).astype(int)

    results = {}
    for rtype in ["S3", "1B4T"]:
        sub = arr[arr["ROOM_CATEGORY_LABEL"] == rtype]
        pool = sorted([r for r in available if ROOM_TYPE_OF.get(r) == rtype], key=int)
        pool_king = [r for r in pool if ROOM_BASELINE[r] == "King"]
        pool_twin = [r for r in pool if ROOM_BASELINE[r] == "Twin"]

        explicit_king = int((sub["PREF"] == "King").sum())
        explicit_twin = int((sub["PREF"] == "Twin").sum())
        solo_king = int(((sub["PREF"].isna()) & (sub["ADULTS"] <= 1)).sum())
        no_pref = int(((sub["PREF"].isna()) & (sub["ADULTS"] >= 2)).sum())

        king_demand = explicit_king + solo_king
        twin_demand = explicit_twin

        # King demand: baseline King rooms first, convert non-solid Twin if short
        king_shortfall = king_demand - len(pool_king)
        twin_to_king = 0
        remaining_twin = pool_twin[:]
        if king_shortfall > 0:
            convertible = [r for r in remaining_twin if r not in SOLID_BASES]
            twin_to_king = min(king_shortfall, len(convertible))
            for r in convertible[:twin_to_king]:
                remaining_twin.remove(r)

        # Twin demand: remaining baseline Twin rooms, convert spare King if short
        king_used = min(king_demand, len(pool_king))
        king_spare = pool_king[king_used:]
        twin_shortfall = twin_demand - len(remaining_twin)
        king_to_twin = 0
        if twin_shortfall > 0:
            convertible2 = [r for r in king_spare if r not in SOLID_BASES]
            king_to_twin = min(twin_shortfall, len(convertible2))

        results[rtype] = {
            "total_arrivals": len(sub),
            "assigned": explicit_king + explicit_twin + solo_king,
            "explicit_preference": explicit_king + explicit_twin,
            "solo_no_pref_king": solo_king,
            "no_preference_remaining": no_pref,
            "pool_size": len(pool),
            "rooms_available_after": max(0, len(pool) - king_demand - twin_demand),
            "twin_available_after": max(0, (len(remaining_twin) + king_to_twin) - twin_demand),
            "king_available_after": max(0, (len(pool_king) + twin_to_king - king_to_twin) - king_demand),
            "double_king_to_twin_conversions": king_to_twin,
            "twin_to_double_king_conversions": twin_to_king,
            "shortage": max(0, len(sub) - len(pool)),
        }

        # Sanity check: king + twin remaining must always equal total remaining.
        # A mismatch here means a conversion-accounting bug -- fail loudly
        # rather than silently shipping a wrong number (this caught a real
        # bug once already: king_available_after wasn't accounting for
        # king->twin conversions depleting the king pool).
        r = results[rtype]
        split_total = r["twin_available_after"] + r["king_available_after"]
        assert split_total == r["rooms_available_after"], (
            f"{rtype}: twin_available_after ({r['twin_available_after']}) + "
            f"king_available_after ({r['king_available_after']}) = {split_total}, "
            f"but rooms_available_after = {r['rooms_available_after']}. "
            f"These must match -- check the conversion accounting above."
        )

    stayovers = find_stayovers(arr, departures)
    return {"by_type": results, "stayovers": stayovers}


# ---------------------------------------------------------- longstay clean --

def run_longstay_cleaning(inhouse: pd.DataFrame, today: str) -> pd.DataFrame:
    df = inhouse.copy()
    today_dt = datetime.strptime(today, "%d/%m/%y")

    df["ARR_DT"] = pd.to_datetime(df["ARRIVAL"], format="%d/%m/%y", errors="coerce")
    df["DEP_DT"] = pd.to_datetime(df["DEPARTURE"], format="%d/%m/%y", errors="coerce")
    df = df[df["ARR_DT"].notna() & df["DEP_DT"].notna()].copy()
    df["LOS"] = (df["DEP_DT"] - df["ARR_DT"]).dt.days
    df["DAY_OF_STAY"] = (today_dt - df["ARR_DT"]).dt.days + 1

    longstay = df[df["LOS"] >= 7].copy()

    def due_today(row):
        d = row["DAY_OF_STAY"]
        if d < 4 or d >= row["LOS"]:
            return False
        return (d - 4) % 7 == 0

    longstay["DUE_TODAY"] = longstay.apply(due_today, axis=1)
    return longstay[longstay["DUE_TODAY"]].sort_values("ROOM")


# -------------------------------------------------------------- early ci --

def run_early_checkin(arrivals: pd.DataFrame, departures: pd.DataFrame, inhouse: pd.DataFrame,
                       today: str, ooo_rooms: set = None) -> pd.DataFrame:
    """
    Early check-in is a guest service request, not tied to bed-switching --
    it applies hotel-wide across all room types, same as longstay cleaning
    and group arrivals. Bed-preference matching only makes sense for the two
    switchable types (S3/1B4T); for every other room type, any available
    room of that type is suggested regardless of stated preference.
    """
    vacant, dep_rooms, _ = build_room_pools(arrivals, departures, inhouse, today, ooo_rooms)

    arr = arrivals.copy()  # hotel-wide -- not filtered to S3/1B4T
    arr["ECI_12PM"] = arr["PRODUCTS"].apply(lambda p: has_package(p, ECI_12PM_CODES))
    arr["ECI_10AM"] = arr["PRODUCTS"].apply(lambda p: has_package(p, ECI_10AM_CODES))
    arr["PREF"] = arr["SPECIAL_REQUESTS"].apply(classify_bed_preference)

    eci = arr[arr["ECI_12PM"] | arr["ECI_10AM"]].copy()
    eci["SLOT"] = eci.apply(lambda r: "10 AM" if r["ECI_10AM"] else "12 PM", axis=1)
    eci = eci.sort_values("SLOT")  # 10 AM (most constrained) processed first

    room_types_present = sorted(eci["ROOM_CATEGORY_LABEL"].dropna().unique())
    vacant_pool = {rt: sorted([r for r in vacant if ROOM_TYPE_OF.get(r) == rt], key=int)
                   for rt in room_types_present}
    dep_pool = {rt: sorted([r for r in dep_rooms if ROOM_TYPE_OF.get(r) == rt], key=int)
                for rt in room_types_present}
    switchable_types = {"S3", "1B4T"}

    rows = []
    for _, r in eci.iterrows():
        rtype, slot, pref = r["ROOM_CATEGORY_LABEL"], r["SLOT"], r["PREF"]

        candidates = vacant_pool[rtype][:]
        if slot == "12 PM":
            candidates += dep_pool[rtype]

        if rtype in switchable_types:
            match = [rm for rm in candidates if pd.isna(pref) or ROOM_BASELINE[rm] == pref]
        else:
            # No King/Twin baseline for this room type -- any available
            # room of the right type works; preference is shown for info only.
            match = candidates[:]
        suggested, status = None, "NO MATCHING ROOM AVAILABLE YET"

        if match:
            suggested = match[0]
            if suggested in vacant_pool[rtype]:
                vacant_pool[rtype].remove(suggested)
                status = "Vacant now"
            else:
                dep_pool[rtype].remove(suggested)
                status = "Pending same-day checkout \u2013 confirm cleared before check-in"

        if rtype not in VERIFIED_ROOM_TYPES:
            unverified_note = " \u2014 UNVERIFIED ROOM LIST, confirm with front desk before using"
            status = (status + unverified_note) if suggested else status
            if suggested is None:
                status = "NO MATCHING ROOM AVAILABLE YET" + unverified_note

        rows.append({
            "guest": r["FULL_NAME"], "confirmation_no": r["CONFIRMATION_NO"],
            "room_type": rtype, "slot": slot,
            "bed_preference": pref if pd.notna(pref) else "None stated",
            "suggested_room": suggested or "\u2014", "status": status,
        })

    return pd.DataFrame(rows)


# ---------------------------------------------------------------- groups --

def run_group_arrivals(arrivals: pd.DataFrame) -> pd.DataFrame:
    grp = arrivals[arrivals["BLOCK_CODE"].notna()].copy()
    # Exclude any virtual payment-only "PM" room, if present
    grp = grp[~grp["ROOM_CATEGORY_LABEL"].astype(str).str.upper().eq("PM")]
    grp = grp[~grp["ROOM_NO"].astype(str).str.upper().str.startswith("PM", na=False)]

    grp["BED_PREF"] = grp["SPECIAL_REQUESTS"].apply(
        lambda t: classify_bed_preference(t) or "None stated"
    )
    return (grp.groupby(["BLOCK_CODE", "ROOM_CATEGORY_LABEL", "BED_PREF"])
               .size().reset_index(name="rooms")
               .sort_values(["BLOCK_CODE", "ROOM_CATEGORY_LABEL", "BED_PREF"]))
