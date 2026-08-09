"""
Hotel configuration for the daily morning-ops report.

Covers the full 340-room inventory across all six room types the hotel
actually has: S2A, S3, S3A, S4, 1B4T, 1B4AT. This room inventory is REAL,
taken directly from the property's Room Types report -- it is safe to
suggest a specific room number for any of the six types (see
VERIFIED_ROOM_TYPES below).

Only S3 and 1B4T have switchable king/twin bed bases -- that's the only
distinction the bed-planning section cares about. The other four room
types still appear in the longstay-cleaning and group-arrivals sections,
since those apply hotel-wide by policy, not just to switchable rooms.

The GUEST DATA in sample_data/ is fictional/sanitized (fake names, fake
confirmation numbers) -- only the room inventory below is real. To run
against a different property, create hotel_config_local.py (see the
.example file in this folder) with that property's own room lists.
hotel_config_local.py is git-ignored and will never be committed.
"""

# --- S3: 243 rooms, switchable king/twin ---
S3_ROOMS = """
004 005 007 008 009 010 011 012 013 014 015 017 019 020 023 024 025 026 027 028 029 030 031
101 102 104 105 106 108 109 110 111 112 113 114 115 116 118 120 121 124 125 126 127 128 129 130 131 132
135 136 137 138 139 141 143 144 146 147 148 150 151 152 153 157 159 160 161 163 165 168
201 202 204 205 206 208 209 210 211 212 213 214 215 216 218 220 221 224 225 226 227 228 229 230 231 232
234 235 236 237 238 239 241 243 244 246 247 248 250 251 252 253 255 256 257 258 259 260 261 262 263 264
265 266 267 268 269 270 271 272 273 274 316 317 318 319 320 321 322 323 324 326 327 328 329 330 331 333
335 336 338 339 340 342 343 344 345 347 348 349 350 351 352 353 354 355 356 357 358 359 360 361 362 363
364 365 366 401 403 404 405 406 407 408 409 410 411 412 413 414 415 416 417 418 419 420 421 423 424 425
427 428 429 431 432 434 435 437 438 439 440 441 442 444 445 446 447 448 449 450 451 452
503 504 505 506 507 508 509 510 511 512 513 514 515 529 603 605 606 607 609 611
""".split()

# --- 1B4T: 61 rooms, switchable king/twin ---
B4T_ROOMS = """
002 006 016 018 033 103 107 117 119 133 145 154 155 156 158 162 164 166 203 207 217 219 233 245
301 302 303 304 305 306 307 308 309 310 312 313 325 337 430 443 502 516 517 519 520 521 522 524 525 526
527 528 530 531 602 604 608 610 612 613 614
""".split()

# --- The other 4 room types: fixed configuration, no king/twin switching ---
S2A_ROOMS = "001 003 032 134 140 142 167 240 242 311 332 334 433 436 523".split()  # 15 rooms
S3A_ROOMS = "021 022 122 123 222 223 314 315".split()                              # 8 rooms
S4_ROOMS = "149 249 254 275 341 346 367 402 422 426 518".split()                   # 11 rooms
B4AT_ROOMS = "501 601".split()                                                     # 2 rooms

# Rooms whose bed base is fixed and cannot be converted King <-> Twin
# (only meaningful for S3 / 1B4T -- the other room types don't switch at all)
SOLID_BASES = set("""
001 003 021 022 122 123 134 152 153 167 222 223 234 252 253 254 275 311 314 315
326 344 345 346 367 402 422 423 424 442 613
""".split())

ROOM_TYPE_OF = {r: "S3" for r in S3_ROOMS}
ROOM_TYPE_OF.update({r: "1B4T" for r in B4T_ROOMS})
ROOM_TYPE_OF.update({r: "S2A" for r in S2A_ROOMS})
ROOM_TYPE_OF.update({r: "S3A" for r in S3A_ROOMS})
ROOM_TYPE_OF.update({r: "S4" for r in S4_ROOMS})
ROOM_TYPE_OF.update({r: "1B4AT" for r in B4AT_ROOMS})

# --- Optional local override (never committed -- see hotel_config_local.py.example) ---
try:
    from hotel_config_local import (
        S3_ROOMS, B4T_ROOMS, S2A_ROOMS, S3A_ROOMS, S4_ROOMS, B4AT_ROOMS, SOLID_BASES,
    )  # noqa: F811,F401
    ROOM_TYPE_OF = {r: "S3" for r in S3_ROOMS}
    ROOM_TYPE_OF.update({r: "1B4T" for r in B4T_ROOMS})
    ROOM_TYPE_OF.update({r: "S2A" for r in S2A_ROOMS})
    ROOM_TYPE_OF.update({r: "S3A" for r in S3A_ROOMS})
    ROOM_TYPE_OF.update({r: "S4" for r in S4_ROOMS})
    ROOM_TYPE_OF.update({r: "1B4AT" for r in B4AT_ROOMS})
    VERIFIED_ROOM_TYPES = set(VALID_ROOM_TYPES)  # local override = user's own real data for all types
    print("[hotel_config] Using real inventory from hotel_config_local.py")
except ImportError:
    pass


def floor_of(room: str) -> str:
    """
    First digit of the room number is the floor. Room numbers here are
    always 3-digit zero-padded (e.g. '004', '234'), so the first character
    IS the floor digit -- no stripping needed. (An earlier version of this
    function used .lstrip('0') to find the floor, which incorrectly ate
    into genuine floor-0 room numbers like '030'/'031'/'033', misreading
    them as floor 3. Fixed here.)
    """
    return room[0]


def s3_is_twin(room: str) -> bool:
    """
    S3 twin rooms: 200-260 except 234/252/253; plus all 3rd-floor S3 rooms
    except 326/344/345. Those six exceptions are solid King bases sitting
    inside an otherwise-twin range/floor -- excluded on purpose.
    """
    n = int(room)
    if room in ("234", "252", "253"):
        return False
    if 200 <= n <= 260:
        return True
    if floor_of(room) == "3" and room not in ("326", "344", "345"):
        return True
    return False


def b4t_is_twin(room: str) -> bool:
    if room in ("203", "207", "233"):
        return True
    if floor_of(room) == "3":
        return True
    return False


def build_room_baseline() -> dict:
    """room number -> 'Twin' or 'King' baseline (S3/1B4T only -- other types don't switch)."""
    baseline = {}
    for r in S3_ROOMS:
        baseline[r] = "Twin" if s3_is_twin(r) else "King"
    for r in B4T_ROOMS:
        baseline[r] = "Twin" if b4t_is_twin(r) else "King"
    return baseline


ROOM_BASELINE = build_room_baseline()

VALID_ROOM_TYPES = {"S2A", "S3", "S3A", "S4", "1B4T", "1B4AT"}

# Room types whose inventory list has been verified against a real property
# export (the full Room Types report, including S4 and 1B4AT). All six are
# now real -- this set exists so any future placeholder/unverified room
# type is caught the same way S4/1B4AT were before this was fixed, rather
# than silently suggesting a room number that doesn't exist.
VERIFIED_ROOM_TYPES = {"S3", "1B4T", "S2A", "S3A", "S4", "1B4AT"}

# Bed-preference code vocabulary (see README for the interpretation rules)
KING_CODES = {"DB", "DBL", "KB", "K", "SDOU", "STD"}
TWIN_CODES = {"SG", "SGL", "TB", "TW"}
SOFA_CODES = {"SS", "SB", "DSB", "TS"}  # always ignored when deciding the main bed

# Early check-in package codes
ECI_12PM_CODES = {"01ECI", "09ECI"}
ECI_10AM_CODES = {"09ECI10AM"}
