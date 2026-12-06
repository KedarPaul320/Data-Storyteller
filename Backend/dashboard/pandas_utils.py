from functools import lru_cache
from pathlib import Path

import pandas as pd


@lru_cache(maxsize=16)
def load_dataframe_cached(file_path: str) -> pd.DataFrame:
    """Load a dataset from disk once and reuse it across filter requests."""
    suffix = Path(file_path).suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(file_path)
    if suffix == ".xlsx":
        return pd.read_excel(file_path)
    raise ValueError("Unsupported file format.")


def extract_dataframe_metadata(file_path: str, filename: str) -> dict:
    """Extracts metadata from a CSV or Excel file and returns it as a dictionary."""
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise ValueError("Unsupported file format.")

    df = load_dataframe_cached(file_path)

    metadata = {
        "row_count": int(len(df)),
        "columns": [],
        "categorical": {},
        "numerical": {},
    }

    for col in df.columns:
        col_name = str(col)
        metadata["columns"].append(col_name)

        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            col_min = df[col].min()
            col_max = df[col].max()
            metadata["numerical"][col_name] = {
                "min": float(col_min) if not pd.isna(col_min) else 0.0,
                "max": float(col_max) if not pd.isna(col_max) else 0.0,
            }
        else:
            uniques = df[col].dropna().unique().tolist()
            metadata["categorical"][col_name] = [str(x) for x in uniques]
    return metadata


def apply_dynamic_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    """Applies dynamic categorical and numerical min/max filters to the DataFrame."""
    if not isinstance(filters, dict) or not filters:
        return df

    mask = pd.Series(True, index=df.index)

    for col, condition in filters.items():
        if col not in df.columns:
            continue

        # Categorical filter (list of checked values)
        if isinstance(condition, list):
            if condition:
                allowed_values = {str(item) for item in condition}
                mask &= df[col].notna() & df[col].astype(str).isin(allowed_values)

        # Numerical range filter ({ min, max })
        elif isinstance(condition, dict):
            numeric_series = pd.to_numeric(df[col], errors="coerce")
            if condition.get("min") is not None:
                try:
                    min_val = float(condition["min"])
                    mask &= numeric_series >= min_val
                except (TypeError, ValueError):
                    pass
            if condition.get("max") is not None:
                try:
                    max_val = float(condition["max"])
                    mask &= numeric_series <= max_val
                except (TypeError, ValueError):
                    pass

    return df[mask]


def compute_numeric_summary(df: pd.DataFrame) -> dict:
    """Compute average (mean), median, and valid observation count for each numeric column."""
    summary = {}
    for col in df.columns:
        col_name = str(col)
        if not (pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col])):
            continue
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        count = int(len(series))
        if count == 0:
            summary[col_name] = {
                "count": 0,
                "average": None,
                "median": None,
                "min": None,
                "max": None,
            }
        else:
            summary[col_name] = {
                "count": count,
                "average": float(series.mean()),
                "median": float(series.median()),
                "min": float(series.min()),
                "max": float(series.max()),
            }
    return summary