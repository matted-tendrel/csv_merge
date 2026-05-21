"""
Normalize the CSVs in tables/ so they can be loaded into Postgres with
strict PK/FK constraints.

Transformations applied:
  - Add "Sin clasificar" sentinel rows to career_groups_broad (00) and
    career_groups_narrow (000); rewrite NULL group codes in programs
    and the career-group stats to point at these sentinels.
  - Zero-pad CODIGO_UBIGEO_INEI_LOCAL to 6 characters.
  - Empty strings become real NULL (blank cells) on output.

Reads:  ./tables/*.csv          (untouched)
Writes: ./tables_clean/*.csv    (overwritten each run)

Usage:
    python normalize.py
"""

from pathlib import Path
import sys

import pandas as pd

SRC = Path("tables")
DST = Path("tables_clean")

SENTINEL_BROAD = ("00", "Sin clasificar")
SENTINEL_NARROW = ("000", "Sin clasificar")


def read(name: str) -> pd.DataFrame:
    """Load a tables/ CSV with all-string columns and empty -> NaN."""
    return pd.read_csv(
        SRC / name,
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )


def write(df: pd.DataFrame, name: str) -> None:
    df.to_csv(DST / name, index=False, encoding="utf-8", na_rep="")


def log(name: str, before: int, after: int, note: str = "") -> None:
    delta = after - before
    arrow = f"{before:>7,} -> {after:>7,}"
    if delta:
        arrow += f"  ({delta:+,})"
    print(f"  {name:<52} {arrow}  {note}")


def main() -> None:
    if not SRC.exists():
        print(f"ERROR: {SRC} not found.")
        sys.exit(1)
    DST.mkdir(exist_ok=True)

    print(f"Reading from {SRC}/  ->  Writing to {DST}/\n")

    # ---- career_groups_broad: append sentinel ----
    g1 = read("career_groups_broad.csv")
    before = len(g1)
    if SENTINEL_BROAD[0] not in set(g1["CODIGO_GRUPO_1"].dropna()):
        g1 = pd.concat(
            [g1, pd.DataFrame([{
                "CODIGO_GRUPO_1": SENTINEL_BROAD[0],
                "NOMBRE_GRUPO_1": SENTINEL_BROAD[1],
            }])],
            ignore_index=True,
        )
    write(g1, "career_groups_broad.csv")
    log("career_groups_broad.csv", before, len(g1), "added sentinel '00'")

    # ---- career_groups_narrow: append sentinel ----
    g3 = read("career_groups_narrow.csv")
    before = len(g3)
    if SENTINEL_NARROW[0] not in set(g3["CODIGO_GRUPO_3"].dropna()):
        g3 = pd.concat(
            [g3, pd.DataFrame([{
                "CODIGO_GRUPO_3": SENTINEL_NARROW[0],
                "NOMBRE_GRUPO_3": SENTINEL_NARROW[1],
            }])],
            ignore_index=True,
        )
    write(g3, "career_groups_narrow.csv")
    log("career_groups_narrow.csv", before, len(g3), "added sentinel '000'")

    # ---- programs: replace NULL group codes with sentinels ----
    progs = read("programs.csv")
    before_null_g1 = progs["CODIGO_GRUPO_1"].isna().sum()
    before_null_g3 = progs["CODIGO_GRUPO_3"].isna().sum()
    progs["CODIGO_GRUPO_1"] = progs["CODIGO_GRUPO_1"].fillna(SENTINEL_BROAD[0])
    progs["NOMBRE_GRUPO_1"] = progs["NOMBRE_GRUPO_1"].fillna(SENTINEL_BROAD[1])
    progs["CODIGO_GRUPO_3"] = progs["CODIGO_GRUPO_3"].fillna(SENTINEL_NARROW[0])
    progs["NOMBRE_GRUPO_3"] = progs["NOMBRE_GRUPO_3"].fillna(SENTINEL_NARROW[1])
    write(progs, "programs.csv")
    log(
        "programs.csv", len(progs), len(progs),
        f"NULL grupo_1 -> '00': {before_null_g1}, NULL grupo_3 -> '000': {before_null_g3}",
    )

    # ---- campuses: zero-pad ubigeo ----
    camps = read("campuses.csv")
    ubi = camps["CODIGO_UBIGEO_INEI_LOCAL"]
    padded = ubi.where(ubi.isna(), ubi.fillna("").str.zfill(6))
    n_padded = (ubi.notna() & (ubi != padded)).sum()
    camps["CODIGO_UBIGEO_INEI_LOCAL"] = padded
    write(camps, "campuses.csv")
    log("campuses.csv", len(camps), len(camps), f"ubigeo zero-padded: {n_padded}")

    # ---- stats_enrollment_by_career_group_period: NULL grupo_3 -> sentinel ----
    s_cg = read("stats_enrollment_by_career_group_period.csv")
    before = len(s_cg)
    before_null = s_cg["CODIGO_GRUPO_3"].isna().sum()
    s_cg["CODIGO_GRUPO_3"] = s_cg["CODIGO_GRUPO_3"].fillna(SENTINEL_NARROW[0])
    s_cg["count"] = pd.to_numeric(s_cg["count"])
    s_cg = (
        s_cg.groupby(["CODIGO_GRUPO_3", "PERIODO_ESTANDARIZADO"], as_index=False)["count"]
        .sum()
        .sort_values(["CODIGO_GRUPO_3", "PERIODO_ESTANDARIZADO"])
    )
    write(s_cg, "stats_enrollment_by_career_group_period.csv")
    log(
        "stats_enrollment_by_career_group_period.csv", before, len(s_cg),
        f"NULL grupo_3 -> '000': {before_null}, re-aggregated",
    )

    # ---- Pass-through files (just normalize empty -> NULL) ----
    passthrough = [
        "universities.csv",
        "periods.csv",
        "stats_enrollment_by_uni_period.csv",
        "stats_enrollment_by_program_period.csv",
        "stats_demographics_by_uni_period.csv",
        "stats_nationality_by_uni_period.csv",
        "stats_origin_by_campus_period.csv",
        "stats_disability_by_uni_period.csv",
    ]
    for name in passthrough:
        df = read(name)
        write(df, name)
        log(name, len(df), len(df), "passthrough")

    print(f"\nDone. Cleaned files in {DST.resolve()}/")


if __name__ == "__main__":
    main()
