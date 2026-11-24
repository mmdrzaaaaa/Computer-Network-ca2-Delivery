"""Phase 1: Analytical modeling of DCF, Slotted Contention, and Hidden Terminals.
Implements the exact formulas from CA2 Section 3.
"""

import math
import os
import sys
from typing import Dict, Any, Tuple
import numpy as np

# Ensure common utils can be imported
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.utils import ppdu_duration_us, ofdm_ack_rate_mbps, load_group_params


# Standard 802.11a physical & MAC layer parameters
SLOT_TIME_US = 9.0       # sigma: 9 microseconds
SIFS_US = 16.0           # SIFS: 16 microseconds
DIFS_US = 34.0           # DIFS = SIFS + 2 * slot = 34 microseconds
CW_MIN = 15              # Minimum contention window
CW_MAX = 1023            # Maximum contention window

# Frame sizes in bytes
ACK_SIZE_BYTES = 14      # Frame Control (2) + Duration (2) + RA (6) + FCS (4)
RTS_SIZE_BYTES = 20      # Frame Control (2) + Duration (2) + RA (6) + TA (6) + FCS (4)
CTS_SIZE_BYTES = 14      # Frame Control (2) + Duration (2) + RA (6) + FCS (4)
DATA_OVERHEAD_BYTES = 3 + 24 + 4  # LLC, MAC header and MAC trailer


def get_data_frame_size(l_payload_bytes: int) -> int:
    """Return total MAC frame size B (in bytes) for payload L."""
    return l_payload_bytes + DATA_OVERHEAD_BYTES


def get_durations(l_payload_bytes: int, r_data_mbps: float) -> Dict[str, float]:
    """Calculate all key durations (in microseconds) for packet exchange."""
    b_data = get_data_frame_size(l_payload_bytes)
    t_data = ppdu_duration_us(b_data, r_data_mbps)
    ack_rate = ofdm_ack_rate_mbps(r_data_mbps)
    t_ack = ppdu_duration_us(ACK_SIZE_BYTES, ack_rate)
    t_s = DIFS_US + t_data + SIFS_US + t_ack
    t_c = DIFS_US + t_data

    # Question 3-10 specifies the ACK rate for both control frames.
    t_rts = ppdu_duration_us(RTS_SIZE_BYTES, ack_rate)
    t_cts = ppdu_duration_us(CTS_SIZE_BYTES, ack_rate)

    return {
        "B_DATA": b_data,
        "B_ACK": ACK_SIZE_BYTES,
        "TDATA": t_data,
        "TACK": t_ack,
        "ack_rate": ack_rate,
        "Ts": t_s,
        "Tc": t_c,
        "TRTS": t_rts,
        "TCTS": t_cts,
        "DIFS": DIFS_US,
        "SIFS": SIFS_US,
        "sigma": SLOT_TIME_US,
        "k_bar": CW_MIN / 2.0,  # 7.5
        "tau0": 2.0 / (CW_MIN + 2.0),  # 2 / 17 approx 0.117647
    }


def single_station_throughput_mbps(l_payload_bytes: int, r_data_mbps: float) -> float:
    """Calculate S1 (throughput of a single station) in Mbps."""
    d = get_durations(l_payload_bytes, r_data_mbps)
    cycle_time_us = d["DIFS"] + d["k_bar"] * d["sigma"] + d["TDATA"] + d["SIFS"] + d["TACK"]
    # Throughput = 8 * L / cycle_time (bits / us = Mbps)
    return (8.0 * l_payload_bytes) / cycle_time_us


def slotted_throughput_mbps(n: int, l_payload_bytes: int, r_data_mbps: float, tau: float) -> float:
    """Calculate slotted contention throughput S(n) in Mbps given transmission probability tau."""
    if n <= 0 or tau <= 0:
        return 0.0

    d = get_durations(l_payload_bytes, r_data_mbps)
    p_idle = (1.0 - tau) ** n
    p_s = n * tau * ((1.0 - tau) ** (n - 1))
    p_c = 1.0 - p_idle - p_s

    denom_us = p_idle * d["sigma"] + p_s * d["Ts"] + p_c * d["Tc"]
    # S = (Ps * 8 * L) / denominator (in bits/us = Mbps)
    return (p_s * 8.0 * l_payload_bytes) / denom_us


def hidden_terminal_powers(freq_ghz: float = 5.17, p_tx_mw: float = 20.0) -> Dict[str, float]:
    """Calculate received powers at AP (100m) and between hidden stations (200m) in dBm.
    
    Free space path loss: Pr = Pt * (lambda / (4 * pi * d))^2
    """
    c = 299792458.0
    wavelength = c / (freq_ghz * 1e9)
    p_tx_dbm = 10.0 * math.log10(p_tx_mw)  # ~13.01 dBm

    # Path loss at d = 100m (station to AP)
    d_ap = 100.0
    pl_ap_db = 20.0 * math.log10((4.0 * math.pi * d_ap) / wavelength)
    p_rx_ap_dbm = p_tx_dbm - pl_ap_db

    # Path loss at d = 200m (station to station)
    d_sta = 200.0
    pl_sta_db = 20.0 * math.log10((4.0 * math.pi * d_sta) / wavelength)
    p_rx_sta_dbm = p_tx_dbm - pl_sta_db

    return {
        "freq_ghz": freq_ghz,
        "wavelength_m": wavelength,
        "P_tx_mw": p_tx_mw,
        "P_tx_dbm": p_tx_dbm,
        "PL_100m_dB": pl_ap_db,
        "P_rx_100m_dBm": p_rx_ap_dbm,
        "PL_200m_dB": pl_sta_db,
        "P_rx_200m_dBm": p_rx_sta_dbm,
        "sensitivity_dBm": -77.0,
        "station_hears_ap": p_rx_ap_dbm >= -77.0,
        "stations_hear_each_other": p_rx_sta_dbm >= -77.0,
    }


def rts_cts_overhead_analysis(l_payload_bytes: int, r_data_mbps: float) -> Dict[str, float]:
    """Calculate timing overhead and collision savings of RTS/CTS."""
    d = get_durations(l_payload_bytes, r_data_mbps)
    # Overhead added to each successful transmission:
    # RTS + SIFS + CTS + SIFS
    overhead_succ_us = d["TRTS"] + d["SIFS"] + d["TCTS"] + d["SIFS"]

    # Duration of collision without RTS/CTS:
    coll_no_rts_us = d["Tc"]  # DIFS + TDATA

    # Duration of collision with RTS/CTS:
    # Only RTS collides!
    coll_with_rts_us = d["DIFS"] + d["TRTS"]

    # Savings per collision:
    savings_per_coll_us = coll_no_rts_us - coll_with_rts_us

    return {
        "overhead_succ_us": overhead_succ_us,
        "coll_no_rts_us": coll_no_rts_us,
        "coll_with_rts_us": coll_with_rts_us,
        "savings_per_coll_us": savings_per_coll_us,
    }


if __name__ == "__main__":
    params = load_group_params()
    l_val = params["L"]
    r_val = params["R"]

    print("=== Phase 1 Model Validation ===")
    print(f"Group Params: L = {l_val} B, R = {r_val} Mbps")
    dur = get_durations(l_val, r_val)
    for k, v in dur.items():
        print(f"  {k}: {v}")

    s1 = single_station_throughput_mbps(l_val, r_val)
    print(f"\nSingle station throughput S1: {s1:.4f} Mbps")

    s_model_1 = slotted_throughput_mbps(1, l_val, r_val, dur["tau0"])
    print(f"Slotted model at n=1 (with tau0): {s_model_1:.4f} Mbps")
    assert abs(s1 - s_model_1) < 1e-6, "Mathematical proof check: S(1) must equal S1 exactly!"
    print("Verification passed: S(1) == S1 exactly!")

    ht = hidden_terminal_powers()
    print(f"\nHidden Terminal RF Analysis:")
    print(f"  Pr(100m, AP) = {ht['P_rx_100m_dBm']:.2f} dBm (>= -77 dBm: {ht['station_hears_ap']})")
    print(f"  Pr(200m, Station) = {ht['P_rx_200m_dBm']:.2f} dBm (>= -77 dBm: {ht['stations_hear_each_other']})")

    rts = rts_cts_overhead_analysis(l_val, r_val)
    print(f"\nRTS/CTS Analysis:")
    print(f"  Overhead per successful TX: {rts['overhead_succ_us']:.2f} us")
    print(f"  Savings per collision: {rts['savings_per_coll_us']:.2f} us")
