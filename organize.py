"""
Build normalized dimension tables and aggregated statistics from
matriculas_merged.csv.

The file is ~6.7 GB / 17 M rows, so we stream it in chunks. No
per-student rows are kept — only dimension lookups and counts.

Schema (composite keys reflect that CODIGO_LOCAL and CODIGO_SIU_PROGRAMA
are per-university codes, not globally unique):

  DIMENSIONS
    universities.csv          PK: CODIGO_INEI
    campuses.csv              PK: (CODIGO_INEI, CODIGO_LOCAL)
                              FK: CODIGO_INEI -> universities
    programs.csv              PK: (CODIGO_INEI, CODIGO_SIU_PROGRAMA)
                              FK: CODIGO_INEI -> universities
                              also carries NOMBRE_GRUPO_1 / NOMBRE_GRUPO_3
    career_groups_broad.csv   PK: CODIGO_GRUPO_1   (MINEDU taxonomy)
    career_groups_narrow.csv  PK: CODIGO_GRUPO_3   (MINEDU taxonomy)
    periods.csv               PK: PERIODO_ESTANDARIZADO

  STATS (all reference the dimensions above via their PKs)
    stats_enrollment_by_uni_period.csv
        keys: (CODIGO_INEI, PERIODO_ESTANDARIZADO)
        -> enrollment trends per university over time
    stats_enrollment_by_program_period.csv
        keys: (CODIGO_INEI, CODIGO_SIU_PROGRAMA, PERIODO_ESTANDARIZADO)
        -> program-level trends per university
    stats_enrollment_by_career_group_period.csv
        keys: (CODIGO_GRUPO_3, PERIODO_ESTANDARIZADO)
        -> career popularity across universities (uses MINEDU group)
    stats_demographics_by_uni_period.csv
        keys: (CODIGO_INEI, PERIODO_ESTANDARIZADO, SEXO, AGE_BUCKET)
    stats_nationality_by_uni_period.csv
        keys: (CODIGO_INEI, PERIODO_ESTANDARIZADO, NACIONALIDAD)
    stats_origin_by_campus_period.csv
        keys: (CODIGO_INEI, CODIGO_LOCAL, PERIODO_ESTANDARIZADO,
               DEPARTAMENTO_NACIMIENTO)
        -> geographic distribution: where students study vs where born
    stats_disability_by_uni_period.csv
        keys: (CODIGO_INEI, PERIODO_ESTANDARIZADO, HAS_DISABILITY,
               CERT_GRAVEDAD)

Re-running overwrites previous outputs. Fail-fast on parsing errors.

Usage:
    python organize.py
"""

from pathlib import Path
import sys

import pandas as pd

# ---------- CONFIG ----------
INPUT_FILE = Path("matriculas_merged.csv")
OUTPUT_DIR = Path("tables")
CHUNK_SIZE = 200_000

UNIVERSITY_COLS = [
    "CODIGO_INEI", "NOMBRE_ENTIDAD", "TIPO_ENTIDAD",
    "TIPO_GESTION", "TIPO_CONSTITUCION", "LICENCIA",
]
CAMPUS_COLS = [
    "CODIGO_INEI", "CODIGO_LOCAL", "ES_LOCAL_PRINCIPAL",
    "DEPARTAMENTO_LOCAL", "PROVINCIA_LOCAL", "DISTRITO_LOCAL",
    "CODIGO_UBIGEO_INEI_LOCAL",
]
PROGRAM_COLS = [
    "CODIGO_INEI", "CODIGO_SIU_PROGRAMA", "NOMBRE_PROGRAMA",
    "NIVEL_ACADEMICO", "CODIGO_GRUPO_1", "CODIGO_GRUPO_3",
]
GROUP1_COLS = ["CODIGO_GRUPO_1", "NOMBRE_GRUPO_1"]
GROUP3_COLS = ["CODIGO_GRUPO_3", "NOMBRE_GRUPO_3"]
PERIOD_COLS = [
    "PERIODO_ESTANDARIZADO", "PERIODO_LECTIVO",
    "FECHA_INICIO_PERIODO", "FECHA_FIN_PERIODO",
]

DISABILITY_COLS = [
    "DES_DISCAPACIDAD_DE_COMUNICACION",
    "DES_DISCAPACIDAD_DE_CONDUCTA",
    "DES_DISCAPACIDAD_DE_DESTREZA",
    "DES_DISCAPACIDAD_DE_DISPOSICION",
    "DES_DISCAPACIDAD_DE_LOCOMOCION",
    "DES_DISCAPACIDAD_DE_SITUACION",
    "DES_DISCAPACIDAD_DEL_CUIDADO",
]

AGE_BINS = [0, 17, 21, 25, 30, 40, 60, 200]
AGE_LABELS = ["<=17", "18-21", "22-25", "26-30", "31-40", "41-60", "60+"]


def age_bucket(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    return (
        pd.cut(numeric, bins=AGE_BINS, labels=AGE_LABELS, right=True)
        .astype(object)
        .fillna("desconocido")
    )


def merge_dim(acc: pd.DataFrame | None, new: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Accumulate unique rows for a dimension, deduping on composite `keys`."""
    new = new.dropna(subset=keys).drop_duplicates(subset=keys)
    if acc is None:
        return new
    combined = pd.concat([acc, new], ignore_index=True)
    return combined.drop_duplicates(subset=keys, keep="first")


def merge_agg(acc: pd.DataFrame | None, new: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Sum the `count` column across chunks for the same key combination."""
    if acc is None:
        return new
    combined = pd.concat([acc, new], ignore_index=True)
    return combined.groupby(keys, dropna=False, as_index=False)["count"].sum()


def group_count(chunk: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    return (
        chunk.groupby(keys, dropna=False, as_index=False)
        .size()
        .rename(columns={"size": "count"})
    )


def main() -> None:
    if not INPUT_FILE.exists():
        print(f"ERROR: {INPUT_FILE} not found.")
        sys.exit(1)

    OUTPUT_DIR.mkdir(exist_ok=True)
    size_gb = INPUT_FILE.stat().st_size / 1024 / 1024 / 1024
    print(f"Streaming {INPUT_FILE} ({size_gb:.2f} GB) in chunks of {CHUNK_SIZE:,}")
    print(f"Output dir: {OUTPUT_DIR.resolve()}\n")

    # Dimension accumulators
    universities = None
    campuses = None
    programs = None
    groups1 = None
    groups3 = None
    periods = None

    # Stats accumulators
    s_uni_period = None
    s_prog_period = None
    s_career_group_period = None
    s_demo = None
    s_nat = None
    s_origin = None
    s_disab = None

    total_rows = 0
    chunk_num = 0

    reader = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        keep_default_na=False,
        na_values=[""],
        on_bad_lines="error",
        engine="c",
        chunksize=CHUNK_SIZE,
    )

    for chunk in reader:
        chunk_num += 1
        total_rows += len(chunk)

        # ---- Dimensions ----
        universities = merge_dim(universities, chunk[UNIVERSITY_COLS], ["CODIGO_INEI"])
        campuses = merge_dim(campuses, chunk[CAMPUS_COLS], ["CODIGO_INEI", "CODIGO_LOCAL"])
        programs = merge_dim(
            programs, chunk[PROGRAM_COLS], ["CODIGO_INEI", "CODIGO_SIU_PROGRAMA"]
        )
        groups1 = merge_dim(groups1, chunk[GROUP1_COLS], ["CODIGO_GRUPO_1"])
        groups3 = merge_dim(groups3, chunk[GROUP3_COLS], ["CODIGO_GRUPO_3"])
        periods = merge_dim(periods, chunk[PERIOD_COLS], ["PERIODO_ESTANDARIZADO"])

        # ---- Enrollment trends per university over time ----
        s_uni_period = merge_agg(
            s_uni_period,
            group_count(chunk, ["CODIGO_INEI", "PERIODO_ESTANDARIZADO"]),
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO"],
        )

        # ---- Program-level trends per university ----
        s_prog_period = merge_agg(
            s_prog_period,
            group_count(
                chunk,
                ["CODIGO_INEI", "CODIGO_SIU_PROGRAMA", "PERIODO_ESTANDARIZADO"],
            ),
            ["CODIGO_INEI", "CODIGO_SIU_PROGRAMA", "PERIODO_ESTANDARIZADO"],
        )

        # ---- Career popularity across universities (via MINEDU group) ----
        s_career_group_period = merge_agg(
            s_career_group_period,
            group_count(chunk, ["CODIGO_GRUPO_3", "PERIODO_ESTANDARIZADO"]),
            ["CODIGO_GRUPO_3", "PERIODO_ESTANDARIZADO"],
        )

        # ---- Demographics: sex × age-bucket per uni × period ----
        demo_chunk = chunk[["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "SEXO", "EDAD"]].copy()
        demo_chunk["AGE_BUCKET"] = age_bucket(demo_chunk["EDAD"])
        s_demo = merge_agg(
            s_demo,
            group_count(
                demo_chunk,
                ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "SEXO", "AGE_BUCKET"],
            ),
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "SEXO", "AGE_BUCKET"],
        )

        # ---- Nationality per uni × period ----
        s_nat = merge_agg(
            s_nat,
            group_count(
                chunk, ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "NACIONALIDAD"]
            ),
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "NACIONALIDAD"],
        )

        # ---- Geographic distribution: campus location × birth department ----
        s_origin = merge_agg(
            s_origin,
            group_count(
                chunk,
                [
                    "CODIGO_INEI", "CODIGO_LOCAL", "PERIODO_ESTANDARIZADO",
                    "DEPARTAMENTO_NACIMIENTO",
                ],
            ),
            [
                "CODIGO_INEI", "CODIGO_LOCAL", "PERIODO_ESTANDARIZADO",
                "DEPARTAMENTO_NACIMIENTO",
            ],
        )

        # ---- Disability counts per uni × period ----
        cert = chunk["CERT_GRAVEDAD"].notna()
        any_des = chunk[DISABILITY_COLS].notna().any(axis=1)
        disab_chunk = chunk[["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "CERT_GRAVEDAD"]].copy()
        disab_chunk["HAS_DISABILITY"] = (cert | any_des).map({True: "si", False: "no"})
        s_disab = merge_agg(
            s_disab,
            group_count(
                disab_chunk,
                [
                    "CODIGO_INEI", "PERIODO_ESTANDARIZADO",
                    "HAS_DISABILITY", "CERT_GRAVEDAD",
                ],
            ),
            [
                "CODIGO_INEI", "PERIODO_ESTANDARIZADO",
                "HAS_DISABILITY", "CERT_GRAVEDAD",
            ],
        )

        print(
            f"  Chunk {chunk_num}: rows {total_rows:,} | "
            f"unis {len(universities):,} | campuses {len(campuses):,} | "
            f"programs {len(programs):,}",
            end="\r", flush=True,
        )

    print(" " * 100, end="\r")
    print(f"\nFinished streaming {total_rows:,} rows in {chunk_num} chunks.\n")

    # Enrich programs with the MINEDU group names for convenience
    programs = (
        programs
        .merge(groups1, on="CODIGO_GRUPO_1", how="left")
        .merge(groups3, on="CODIGO_GRUPO_3", how="left")
    )

    outputs = {
        # dimensions
        "universities.csv": universities.sort_values("CODIGO_INEI"),
        "campuses.csv": campuses.sort_values(["CODIGO_INEI", "CODIGO_LOCAL"]),
        "programs.csv": programs.sort_values(["CODIGO_INEI", "CODIGO_SIU_PROGRAMA"]),
        "career_groups_broad.csv": groups1.sort_values("CODIGO_GRUPO_1"),
        "career_groups_narrow.csv": groups3.sort_values("CODIGO_GRUPO_3"),
        "periods.csv": periods.sort_values("PERIODO_ESTANDARIZADO"),
        # stats
        "stats_enrollment_by_uni_period.csv": s_uni_period.sort_values(
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO"]
        ),
        "stats_enrollment_by_program_period.csv": s_prog_period.sort_values(
            ["CODIGO_INEI", "CODIGO_SIU_PROGRAMA", "PERIODO_ESTANDARIZADO"]
        ),
        "stats_enrollment_by_career_group_period.csv": s_career_group_period.sort_values(
            ["CODIGO_GRUPO_3", "PERIODO_ESTANDARIZADO"]
        ),
        "stats_demographics_by_uni_period.csv": s_demo.sort_values(
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "SEXO", "AGE_BUCKET"]
        ),
        "stats_nationality_by_uni_period.csv": s_nat.sort_values(
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "NACIONALIDAD"]
        ),
        "stats_origin_by_campus_period.csv": s_origin.sort_values(
            [
                "CODIGO_INEI", "CODIGO_LOCAL", "PERIODO_ESTANDARIZADO",
                "DEPARTAMENTO_NACIMIENTO",
            ]
        ),
        "stats_disability_by_uni_period.csv": s_disab.sort_values(
            ["CODIGO_INEI", "PERIODO_ESTANDARIZADO", "HAS_DISABILITY"]
        ),
    }

    print(f"{'Table':<52} {'Rows':>12}   Size")
    print("-" * 88)
    for name, df in outputs.items():
        path = OUTPUT_DIR / name
        df.to_csv(path, index=False, encoding="utf-8")
        size_kb = path.stat().st_size / 1024
        print(f"  {name:<50} {len(df):>12,}   {size_kb:>8.1f} KB")

    print(f"\nDone. {total_rows:,} input rows reduced to normalized tables in {OUTPUT_DIR}/.")


if __name__ == "__main__":
    main()
