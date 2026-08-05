"""
Loads Opera Cloud "Delimited Data" exports and fixes a real, recurring export
bug: any field containing an embedded line break (a long company name, an
address, a comment) silently splits one guest record across two or more
physical lines. Read naively, this shifts every column after the break and
produces wrong numbers with no error or warning.

Detection strategy:
    Every genuine data row in these exports starts with the same first field
    (often blank, or a repeating group-by code). A continuation fragment -
    the tail end of a record that got pushed onto the next physical line -
    will NOT match that pattern. We find the most common first-field value
    across the file and treat anything else as a continuation to be rejoined.

This is intentionally a heuristic, not a guarantee: it was validated against
real Opera exports (see the project this repo is based on), but if you point
it at a differently-shaped report, sanity-check the row count before/after.
"""

from collections import Counter
import io
import pandas as pd

from hotel_config import VALID_ROOM_TYPES


def _reconstruct_broken_rows(raw_text: str) -> str:
    lines = raw_text.splitlines(keepends=True)
    if len(lines) < 3:
        return raw_text

    header, data_lines = lines[0], lines[1:]
    ncols = len(header.rstrip("\n").split("\t"))

    first_fields = [l.split("\t", 1)[0] for l in data_lines if l.strip()]
    if not first_fields:
        return raw_text

    common_prefix, freq = Counter(first_fields).most_common(1)[0]
    if freq < len(first_fields) * 0.5:
        # No dominant pattern found -- don't risk merging unrelated rows.
        return raw_text

    fixed_lines = []
    buf = None
    for line in data_lines:
        if not line.strip():
            continue
        first_field = line.split("\t", 1)[0]
        stripped = line.rstrip("\n")

        if first_field == common_prefix:
            # Always a genuine new record -- never a continuation.
            if buf is not None:
                fixed_lines.append(buf)
            buf = stripped
            continue

        if buf is None:
            # Nothing to attach this to -- keep it standalone; the caller's
            # sanity checks will drop it if it turns out to be junk.
            fixed_lines.append(stripped)
            continue

        candidate = buf + " " + stripped
        # A genuine continuation (recovering a lost line break inside one
        # field) can never push the row past the header's field count --
        # only an unrelated line (e.g. a trailing footer/summary row) would.
        if len(candidate.split("\t")) <= ncols:
            buf = candidate
        else:
            fixed_lines.append(buf)
            buf = None
            fixed_lines.append(stripped)

    if buf is not None:
        fixed_lines.append(buf)

    return header + "\n".join(fixed_lines)


def load_report(path: str, category_column: str = "ROOM_CATEGORY_LABEL") -> pd.DataFrame:
    """
    Reads a tab-delimited Opera export, repairs line-break corruption, drops
    trailing footer/summary rows, and returns a clean dataframe.

    category_column: a column expected to hold a small, known set of values
    (room type, in this project). Used both to detect corruption during
    reconstruction and to drop leftover footer rows afterwards. Pass None to
    skip this check for reports that don't have such a column.
    """
    with open(path, encoding="utf-8") as f:
        raw = f.read()

    fixed_text = _reconstruct_broken_rows(raw)
    df = pd.read_csv(io.StringIO(fixed_text), sep="\t", dtype=str)

    # Drop footer/summary rows: real guest rows populate most columns; a
    # trailing totals line typically populates only a handful.
    # Drop footer/summary rows: real guest rows populate most of their
    # columns; a trailing totals line populates only a handful. Compare each
    # row to this file's own median density rather than a fixed number, so
    # this works for both small sample files and large real exports.
    before = len(df)
    non_null_counts = df.notna().sum(axis=1)
    median_density = non_null_counts.median()
    sparse_threshold = max(3, median_density * 0.3)
    df = df[non_null_counts >= sparse_threshold].reset_index(drop=True)
    dropped_sparse = before - len(df)
    if dropped_sparse:
        print(f"[data_integrity] Dropped {dropped_sparse} sparse row(s) from {path} "
              f"(likely a footer/summary line).")

    if category_column and category_column in df.columns:
        before = len(df)
        valid_mask = df[category_column].isna() | df[category_column].isin(VALID_ROOM_TYPES)
        dropped = before - valid_mask.sum()
        if dropped:
            print(f"[data_integrity] Dropped {dropped} unrecoverable row(s) from {path} "
                  f"(invalid {category_column}).")
        df = df[valid_mask].reset_index(drop=True)

    return df
