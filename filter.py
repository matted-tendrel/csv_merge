"""
Filter a single matriculas CSV file to only specific universities.

GUARANTEES:
    - Input file is opened READ-ONLY and never modified.
    - Output is a SINGLE file. Reruns overwrite the previous output.
    - FAIL-FAST: any parsing error stops the process immediately.
    - Streams in chunks to keep RAM low.

Usage:
    python filter.py
    Output: matriculas_filtered.csv
"""

import pandas as pd
from pathlib import Path
import sys

# ---------- CONFIG ----------
INPUT_FILE = Path("csvs/matriculado_2025_II.csv")   # the single file to filter
OUTPUT_FILE = Path("matriculas_filtered.csv")
SEPARATOR = "|"                          # original is pipe-delimited
ENCODING = "cp1252"                      # original encoding
CHUNK_SIZE = 200_000                     # rows per chunk

# Substrings to match in NOMBRE_ENTIDAD (case-insensitive).
UNIVERSITIES = {
    "UTP":    ["TECNOLOGICA DEL PERU", "TECNOLÓGICA DEL PERÚ"],
    "UC":     ["CONTINENTAL"],
    "UPC":    ["CIENCIAS APLICADAS"],
    "Wiener": ["WIENER"],
    "UCSUR":  ["CIENTIFICA DEL SUR", "CIENTÍFICA DEL SUR"],
}


def matches_any_university(nombre_entidad: str) -> bool:
    if not isinstance(nombre_entidad, str):
        return False
    upper = nombre_entidad.upper()
    for substrings in UNIVERSITIES.values():
        for s in substrings:
            if s.upper() in upper:
                return True
    return False


def main():
    if not INPUT_FILE.exists():
        print(f"❌ File {INPUT_FILE} does not exist.")
        print(f"   Edit INPUT_FILE at the top of the script to point at the correct path.")
        sys.exit(1)

    size_mb = INPUT_FILE.stat().st_size / 1024 / 1024
    print(f"Reading {INPUT_FILE} ({size_mb:.1f} MB) in chunks of {CHUNK_SIZE:,} rows")
    print(f"Output: {OUTPUT_FILE} (overwriting if exists)\n")

    # Remove old output to start clean
    if OUTPUT_FILE.exists():
        OUTPUT_FILE.unlink()

    stats = {name: 0 for name in UNIVERSITIES}
    total_scanned = 0
    total_kept = 0
    chunk_num = 0
    header_written = False

    try:
        reader = pd.read_csv(
            INPUT_FILE,
            sep=SEPARATOR,
            encoding=ENCODING,
            dtype=str,
            keep_default_na=False,
            na_values=[""],
            on_bad_lines="error",
            engine="c",
            chunksize=CHUNK_SIZE,
        )

        for chunk in reader:
            chunk_num += 1
            total_scanned += len(chunk)

            mask = chunk["NOMBRE_ENTIDAD"].apply(matches_any_university)
            filtered = chunk[mask]

            if len(filtered) > 0:
                for name, substrings in UNIVERSITIES.items():
                    uni_mask = filtered["NOMBRE_ENTIDAD"].apply(
                        lambda x: isinstance(x, str) and any(
                            s.upper() in x.upper() for s in substrings
                        )
                    )
                    stats[name] += uni_mask.sum()

                # Output as UTF-8, comma-separated
                filtered.to_csv(
                    OUTPUT_FILE,
                    mode="a",
                    header=not header_written,
                    index=False,
                    encoding="utf-8",
                )
                header_written = True
                total_kept += len(filtered)

            print(
                f"  Chunk {chunk_num}: scanned {total_scanned:,}, kept {total_kept:,}",
                end="\r",
                flush=True,
            )

    except UnicodeDecodeError as e:
        print(f"\n❌ Encoding error: {e}")
        print(f"   Try changing ENCODING to 'latin-1' at the top of the script.")
        sys.exit(1)
    except KeyError as e:
        print(f"\n❌ Column not found: {e}")
        sys.exit(1)
    except pd.errors.ParserError as e:
        print(f"\n❌ Parser error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {type(e).__name__}: {e}")
        sys.exit(1)

    print(" " * 80, end="\r")

    print(f"\n{'=' * 60}")
    print(f"FILTER SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total rows scanned: {total_scanned:,}")
    print(f"Total rows kept:    {total_kept:,}")
    print(f"\nRows per university:")
    for name, count in stats.items():
        print(f"  {name:<8} {count:>10,}")
    print(f"{'=' * 60}")

    if total_kept == 0:
        print(f"\n⚠️  No rows matched. Check the UNIVERSITIES dict — the patterns")
        print(f"   might not match what's actually in NOMBRE_ENTIDAD.")
        sys.exit(1)

    out_size_mb = OUTPUT_FILE.stat().st_size / 1024 / 1024
    print(f"\n✅ Done. {total_kept:,} rows written to {OUTPUT_FILE} ({out_size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
