"""Lightweight, robust parser for OMNeT++ .sca and .vec result files.
Allows running analysis directly in any standard Python environment without
relying strictly on OMNeT++ internal python bindings.
"""

import os
import re
import glob
from typing import Dict, List, Any, Tuple, Optional
import pandas as pd
import numpy as np


def parse_sca_file(file_path: str) -> List[Dict[str, Any]]:
    """Parse a single OMNeT++ .sca file into a list of record dicts."""
    records = []
    run_id = None
    run_attrs = {}
    itervars = {}
    current_stat_module = None
    current_stat_name = None

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            if line.startswith("run "):
                run_id = line.split()[1]
                run_attrs = {"run": run_id}
                itervars = {}
                current_stat_module = None
                current_stat_name = None
            elif line.startswith("attr "):
                parts = line.split(maxsplit=2)
                if len(parts) == 3:
                    run_attrs[parts[1]] = parts[2].strip('"')
            elif line.startswith("itervar "):
                parts = line.split(maxsplit=2)
                if len(parts) == 3:
                    itervars[parts[1]] = parts[2].strip('"')
            elif line.startswith("scalar "):
                parts = line.split(maxsplit=3)
                if len(parts) >= 4:
                    module = parts[1]
                    name = parts[2].strip('"')
                    val_str = parts[3]
                    try:
                        val = float(val_str)
                    except ValueError:
                        val = np.nan

                    record = {
                        "run": run_id,
                        "module": module,
                        "name": name,
                        "value": val,
                    }
                    record.update(run_attrs)
                    record.update(itervars)
                    records.append(record)
            elif line.startswith("statistic "):
                parts = line.split(maxsplit=2)
                if len(parts) >= 3:
                    current_stat_module = parts[1]
                    current_stat_name = parts[2].strip('"')
            elif line.startswith("field ") and current_stat_module and current_stat_name:
                parts = line.split(maxsplit=2)
                if len(parts) >= 3:
                    f_name = parts[1]
                    try:
                        f_val = float(parts[2])
                    except ValueError:
                        f_val = np.nan
                    record = {
                        "run": run_id,
                        "module": current_stat_module,
                        "name": f"{current_stat_name}:{f_name}",
                        "value": f_val,
                    }
                    record.update(run_attrs)
                    record.update(itervars)
                    records.append(record)

    return records


def load_scalars_df(results_dir: str, config_pattern: str) -> pd.DataFrame:
    """Load all .sca files matching config_pattern into a unified pandas DataFrame."""
    search_path = os.path.join(results_dir, f"{config_pattern}-*.sca")
    files = glob.glob(search_path)
    all_records = []
    for fp in files:
        all_records.extend(parse_sca_file(fp))

    if not all_records:
        return pd.DataFrame()

    df = pd.DataFrame(all_records)
    # Convert numerical iteration variables to numeric
    for col in df.columns:
        if col in ("n", "repetition", "rtsThreshold", "seedset"):
            df[col] = df[col].astype(str).str.replace(r"[a-zA-Z]+$", "", regex=True)
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def parse_vec_file(file_path: str) -> Dict[Tuple[str, str], Tuple[np.ndarray, np.ndarray]]:
    """Parse a single OMNeT++ .vec file and extract vectors.
    
    Returns dict mapping (module, name) -> (time_array, value_array).
    """
    vectors_meta = {}  # vec_id -> (module, name)
    vector_times = {}  # vec_id -> list of float
    vector_values = {} # vec_id -> list of float

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            if line.startswith("vector "):
                parts = line.split(maxsplit=3)
                if len(parts) >= 4:
                    v_id = parts[1]
                    v_mod = parts[2]
                    v_name = parts[3].strip('"')
                    vectors_meta[v_id] = (v_mod, v_name)
                    vector_times[v_id] = []
                    vector_values[v_id] = []
            elif line[0].isdigit():
                parts = line.split()
                if len(parts) >= 3 and parts[0] in vectors_meta:
                    v_id = parts[0]
                    try:
                        if len(parts) >= 4:
                            # Format: vector_id event_number sim_time value
                            t = float(parts[2])
                            val = float(parts[3])
                        else:
                            # Format: vector_id sim_time value
                            t = float(parts[1])
                            val = float(parts[2])
                        vector_times[v_id].append(t)
                        vector_values[v_id].append(val)
                    except ValueError:
                        pass

    result = {}
    for v_id, (mod, name) in vectors_meta.items():
        result[(mod, name)] = (
            np.array(vector_times[v_id], dtype=float),
            np.array(vector_values[v_id], dtype=float)
        )
    return result
