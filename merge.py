"""
Merge multiple matriculas CSV files into a single CSV ready for Supabase import.

GUARANTEES:
    - Input files are opened READ-ONLY and never modified.
    - Output is a SINGLE file. Reruns overwrite the previous output.
    - FAIL-FAST: any malformed row stops the process immediately with a clear error.
    - All columns loaded as strings. Empty values become NULL on Supabase side.

Usage:
    1. Put all your CSV files in the ./csvs/ folder (or change INPUT_DIR below)
    2. Run: python merge_matriculas.py
    3. Output: matriculas_merged.csv
"""

import pandas as pd
from pathlib import Path
import sys

# ---------- CONFIG ----------
INPUT_DIR = Path("./csvs")               # folder with your 10 CSVs (read-only)
OUTPUT_FILE = Path("matriculas_merged.csv")  # single output, overwritten each run
SEPARATOR = "|"
ENCODING = "cp1252"                        # try "latin-1" if you get UnicodeDecodeError

EXPECTED_COLUMNS = [
    "CODIGO_INEI", "NOMBRE_ENTIDAD", "TIPO_ENTIDAD", "TIPO_GESTION",
    "TIPO_CONSTITUCION", "LICENCIA", "PERIODO", "PERIODO_ESTANDARIZADO",
    "NIVEL_ACADEMICO", "PERIODO_LECTIVO", "CODIGO_SIU_PROGRAMA",
    "CODIGO_GRUPO_1", "NOMBRE_GRUPO_1", "CODIGO_GRUPO_3", "NOMBRE_GRUPO_3",
    "NOMBRE_PROGRAMA", "ES_LOCAL_PRINCIPAL", "CODIGO_LOCAL",
    "DEPARTAMENTO_LOCAL", "PROVINCIA_LOCAL", "DISTRITO_LOCAL",
    "GUID_PERSONA", "SEXO", "ANIO_NACIMIENTO", "EDAD", "NACIONALIDAD",
    "DEPARTAMENTO_NACIMIENTO", "ANIO_PERIODO_INGRESO",
    "FECHA_INICIO_PERIODO", "FECHA_FIN_PERIODO", "CODIGO_UBIGEO_INEI_LOCAL",
    "CERT_GRAVEDAD", "DES_DISCAPACIDAD_DE_COMUNICACION",
    "DES_DISCAPACIDAD_DE_CONDUCTA", "DES_DISCAPACIDAD_DE_DESTREZA",
    "DES_DISCAPACIDAD_DE_DISPOSICION", "DES_DISCAPACIDAD_DE_LOCOMOCION",
    "DES_DISCAPACIDAD_DE_SITUACION", "DES_DISCAPACIDAD_DEL_CUIDADO",
]


def load_file(filepath: Path) -> pd.DataFrame:
    """Load one CSV. Fail loudly on any parsing error."""
    print(f"  Loading {filepath.name}...", end=" ", flush=True)

    try:
        df = pd.read_csv(
            filepath,
            sep=SEPARATOR,
            encoding=ENCODING,
            dtype=str,                  # everything as string, no type guessing
            keep_default_na=False,      # don't auto-convert "NA", "null" etc. to NaN
            na_values=[""],             # only empty strings become NaN
            on_bad_lines="error",       # FAIL on malformed rows
            engine="c",                 # C engine is strict and fast
        )
    except UnicodeDecodeError as e:
        print(f"\n❌ Encoding error reading {filepath.name}: {e}")
        print(f"   Try changing ENCODING to 'latin-1' or 'cp1252' at the top of the script.")
        sys.exit(1)
    except pd.errors.ParserError as e:
        print(f"\n❌ Parser error in {filepath.name}: {e}")
        print(f"   A row is malformed (wrong number of fields). Process stopped.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error reading {filepath.name}: {type(e).__name__}: {e}")
        sys.exit(1)

    print(f"{len(df):,} rows, {len(df.columns)} cols")
    return df


def validate_schema(df: pd.DataFrame, filename: str) -> None:
    """Stop immediately if columns don't match the expected schema."""
    actual = list(df.columns)
    expected = EXPECTED_COLUMNS

    if actual != expected:
        missing = set(expected) - set(actual)
        extra = set(actual) - set(expected)
        out_of_order = set(actual) == set(expected) and actual != expected

        print(f"\n❌ Schema mismatch in {filename}")
        if missing:
            print(f"   Missing columns: {sorted(missing)}")
        if extra:
            print(f"   Unexpected columns: {sorted(extra)}")
        if out_of_order:
            print(f"   Columns are in a different order than expected.")
        print(f"   Process stopped. Fix the file or update EXPECTED_COLUMNS.")
        sys.exit(1)


def main():
    if not INPUT_DIR.exists():
        print(f"❌ Folder {INPUT_DIR} does not exist.")
        print(f"   Create it and put your CSVs inside, or edit INPUT_DIR in the script.")
        sys.exit(1)

    files = sorted(INPUT_DIR.glob("*.csv"))
    if not files:
        print(f"❌ No CSV files found in {INPUT_DIR}")
        sys.exit(1)

    print(f"Found {len(files)} CSV files in {INPUT_DIR}")
    print(f"Output will be written to: {OUTPUT_FILE} (overwriting if exists)\n")

    dfs = []
    for f in files:
        df = load_file(f)
        validate_schema(df, f.name)
        dfs.append(df)

    print(f"\nConcatenating {len(dfs)} dataframes...")
    merged = pd.concat(dfs, ignore_index=True)

    print(f"\n{'=' * 60}")
    print(f"MERGE SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total rows:    {len(merged):,}")
    print(f"Total columns: {len(merged.columns)}")
    print(f"\nRows per PERIODO_ESTANDARIZADO:")
    print(merged["PERIODO_ESTANDARIZADO"].value_counts().sort_index().to_string())
    print(f"{'=' * 60}\n")

    print(f"Writing to {OUTPUT_FILE}...")
    try:
        merged.to_csv(OUTPUT_FILE, index=False, encoding="utf-8")
    except Exception as e:
        print(f"❌ Failed to write output: {type(e).__name__}: {e}")
        sys.exit(1)

    size_mb = OUTPUT_FILE.stat().st_size / 1024 / 1024
    print(f"✅ Done. {len(merged):,} rows written to {OUTPUT_FILE} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()