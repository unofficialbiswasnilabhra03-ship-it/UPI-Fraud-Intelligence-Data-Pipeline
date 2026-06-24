"""
etl/extract.py
---------------
Extract stage: pulls raw transaction data into a pandas DataFrame regardless
of source format (CSV, JSON, or Excel), and writes nothing — extraction's
only job is "get the bytes into memory as a DataFrame." Validation, cleaning,
and transformation are separate stages so each one can be tested, logged, and
re-run independently.

Run standalone:
    python etl/extract.py
"""

import sys
from pathlib import Path

import pandas as pd

from pipeline_utils import get_logger, load_config, resolve_path

logger = get_logger("extract")


def extract(source_path=None):
    """
    Read a transaction file and return a DataFrame. Format is detected from
    the file extension: .csv, .json, .xlsx/.xls.

    Parameters
    ----------
    source_path : str or Path, optional
        If not given, uses paths.raw_file from config.yaml.
    """
    cfg = load_config()
    path = resolve_path(source_path) if source_path else resolve_path(cfg["paths"]["raw_file"])

    if not path.exists():
        logger.error(f"Raw source file not found: {path}")
        raise FileNotFoundError(
            f"Expected raw data at {path}. Place your source file there or "
            f"pass an explicit path to extract(source_path=...)."
        )

    suffix = path.suffix.lower()
    logger.info(f"Extracting from {path} (detected format: {suffix})")

    if suffix == ".csv":
        df = pd.read_csv(path)
    elif suffix == ".json":
        df = pd.read_json(path, lines=_looks_like_jsonlines(path))
    elif suffix in (".xlsx", ".xls"):
        df = pd.read_excel(path)
    else:
        logger.error(f"Unsupported source format: {suffix}")
        raise ValueError(
            f"Unsupported file extension '{suffix}'. Supported: .csv, .json, .xlsx, .xls"
        )

    # Strip a UTF-8 BOM from the first column name if present — common in CSVs
    # exported from Windows/Excel and otherwise silently breaks column lookups
    # downstream (e.g. "\ufeffstep" != "step").
    df.columns = [c.replace("\ufeff", "") for c in df.columns]

    logger.info(f"Extracted {len(df):,} rows, {len(df.columns)} columns from {path.name}")
    return df


def _looks_like_jsonlines(path, sniff_bytes=2048):
    """Heuristic: if the first non-whitespace chars suggest one JSON object
    per line rather than a single JSON array/object, read as JSON Lines."""
    with open(path, "r") as f:
        head = f.read(sniff_bytes).strip()
    return head.startswith("{") and "\n{" in head


if __name__ == "__main__":
    arg_path = sys.argv[1] if len(sys.argv) > 1 else None
    result = extract(arg_path)
    print(result.head())
    print(f"\nShape: {result.shape}")
