"""Common utilities for CA2 Wi-Fi performance analysis.
Modular helper functions for calculations, statistics, and plotting.
"""

import json
import math
import os
from typing import Dict, Any, Tuple, List, Optional
import numpy as np
import scipy.stats as stats
import matplotlib.pyplot as plt


def load_group_params(params_json_path: Optional[str] = None) -> Dict[str, Any]:
    """Load scenario parameters from params.json."""
    if params_json_path is None:
        # Default to searching in standard locations
        candidates = [
            os.path.join(os.path.dirname(__file__), "..", "params.json"),
            os.path.join(os.path.dirname(__file__), "params.json"),
            os.path.join(os.getcwd(), "params.json"),
            os.path.join(os.getcwd(), "..", "params.json"),
        ]
        for c in candidates:
            if os.path.exists(c):
                params_json_path = os.path.abspath(c)
                break
        if params_json_path is None:
            raise FileNotFoundError("params.json not found.")

    with open(params_json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def ppdu_duration_us(b_bytes: int, r_mbps: float) -> float:
    """Calculate 802.11a OFDM PPDU transmission duration in microseconds.
    
    TPPDU(B, r) = 20 us + 4 us * ceil((16 + 8*B + 6) / N_DBPS)
    where N_DBPS = 4 * r.
    """
    n_dbps = 4 * r_mbps
    service_and_tail = 16 + 6  # 22 bits
    total_bits = service_and_tail + 8 * b_bytes
    num_symbols = math.ceil(total_bits / n_dbps)
    return 20.0 + 4.0 * num_symbols


def ofdm_ack_rate_mbps(data_rate_mbps: float) -> float:
    """INET's mandatory 802.11a response rate for a received data frame."""
    return max(rate for rate in (6, 12, 24) if rate <= data_rate_mbps)


def confidence_interval(data: List[float], confidence: float = 0.95) -> Tuple[float, float, float]:
    """Calculate mean and half-width confidence interval (mean, ci_low, ci_high)."""
    a = np.array(data, dtype=float)
    n = len(a)
    if n == 0:
        return math.nan, math.nan, math.nan
    m = np.mean(a)
    if n == 1:
        return float(m), float(m), float(m)
    se = stats.sem(a)
    h = se * stats.t.ppf((1 + confidence) / 2.0, n - 1)
    return float(m), float(m - h), float(m + h)


def jain_fairness(throughputs: List[float]) -> float:
    """Calculate Jain's fairness index: J = (sum(x_i))^2 / (n * sum(x_i^2))."""
    x = np.array(throughputs, dtype=float)
    n = len(x)
    if n == 0 or np.sum(x**2) == 0:
        return 0.0
    return float((np.sum(x) ** 2) / (n * np.sum(x ** 2)))


def setup_plot_style():
    """Configure matplotlib plot aesthetics for clear publication-quality figures."""
    plt.rcParams.update({
        "font.size": 11,
        "axes.labelsize": 12,
        "axes.titlesize": 13,
        "xtick.labelsize": 10,
        "ytick.labelsize": 10,
        "legend.fontsize": 10,
        "figure.titlesize": 14,
        "lines.linewidth": 2,
        "grid.alpha": 0.5,
        "grid.linestyle": "--"
    })
