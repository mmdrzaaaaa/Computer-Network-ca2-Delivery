"""Phase 2: Analytical modeling of Performance Anomaly and Airtime DRR Scheduling.
Implements the exact formulas and predictions for CA2 Section 4.
"""

import math
import os
import sys
from typing import Dict, Any, List, Tuple

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.utils import ppdu_duration_us, ofdm_ack_rate_mbps, load_group_params


# Standard 802.11a MAC/PHY constants
SLOT_TIME_US = 9.0
SIFS_US = 16.0
DIFS_US = 34.0
CW_MIN = 15
ACK_SIZE_BYTES = 14

# Protocol headers in bytes (Phase 2 uses UDP/IPv4 over 802.11)
UDP_HEADER_BYTES = 8
IP_HEADER_BYTES = 20
LLC_SNAP_BYTES = 8
MAC_OVERHEAD_BYTES = 24 + 4  # MAC header and trailer


def get_mpdu_size(l_payload_bytes: int) -> int:
    """Calculate the on-air MPDU length for IPv4/UDP over 802.11 LLC/SNAP."""
    return l_payload_bytes + UDP_HEADER_BYTES + IP_HEADER_BYTES + LLC_SNAP_BYTES + MAC_OVERHEAD_BYTES


def get_station_packet_durations(l_payload_bytes: int, bitrate_mbps: float) -> Dict[str, float]:
    """Calculate TDATA and TACK for a station at a given bitrate."""
    mpdu_size = get_mpdu_size(l_payload_bytes)
    t_data = ppdu_duration_us(mpdu_size, bitrate_mbps)
    ack_rate = ofdm_ack_rate_mbps(bitrate_mbps)
    t_ack = ppdu_duration_us(ACK_SIZE_BYTES, ack_rate)
    t_cycle = DIFS_US + (CW_MIN / 2.0) * SLOT_TIME_US + t_data + SIFS_US + t_ack
    return {
        "MPDU": mpdu_size,
        "TDATA": t_data,
        "TACK": t_ack,
        "ack_rate": ack_rate,
        "Tcycle": t_cycle,
    }


def downlink_fifo_analytical_throughput(l_payload: int, n: int, r_slow: float, r_fast: float) -> Dict[str, Any]:
    """Compute analytical per-station throughput under Downlink FIFO queue at AP.
    
    Formula: S = 8 * L / sum_j(DIFS + (CWmin/2)*sigma + TDATA,j + SIFS + TACK,j)
    """
    d_slow = get_station_packet_durations(l_payload, r_slow)
    d_fast = get_station_packet_durations(l_payload, r_fast)

    # 1 slow station and (n - 1) fast stations
    sum_cycle_us = d_slow["Tcycle"] + (n - 1) * d_fast["Tcycle"]
    s_station_mbps = (8.0 * l_payload) / sum_cycle_us
    s_total_mbps = n * s_station_mbps

    # Channel airtime fractions in FIFO:
    # Each station gets 1 frame out of n frames
    airtime_slow = (d_slow["TDATA"] + SIFS_US + d_slow["TACK"]) / sum_cycle_us
    airtime_fast = (d_fast["TDATA"] + SIFS_US + d_fast["TACK"]) / sum_cycle_us

    # Without slow station (n - 1 fast stations only):
    sum_cycle_fast_only_us = (n - 1) * d_fast["Tcycle"]
    s_fast_only_mbps = (8.0 * l_payload) / sum_cycle_fast_only_us

    pct_reduction = ((s_fast_only_mbps - s_station_mbps) / s_fast_only_mbps) * 100.0

    return {
        "S_station_fifo_mbps": s_station_mbps,
        "S_total_fifo_mbps": s_total_mbps,
        "airtime_fraction_slow": airtime_slow,
        "airtime_fraction_fast": airtime_fast,
        "S_fast_only_mbps": s_fast_only_mbps,
        "pct_throughput_reduction": pct_reduction,
        "d_slow": d_slow,
        "d_fast": d_fast,
    }


def airtime_fairness_analytical_throughput(l_payload: int, n: int, r_slow: float, r_fast: float) -> Dict[str, Any]:
    """Equal charged DATA airtime, with a complete DCF cycle per packet."""
    slow = get_station_packet_durations(l_payload, r_slow)
    fast = get_station_packet_durations(l_payload, r_fast)
    # If each queue receives A microseconds of DATA airtime, it sends
    # A/TDATA packets and spends A*Tcycle/TDATA microseconds of wall time.
    time_factor = slow["Tcycle"] / slow["TDATA"] + (n - 1) * fast["Tcycle"] / fast["TDATA"]
    s_slow_mbps = 8.0 * l_payload / (slow["TDATA"] * time_factor)
    s_fast_mbps = 8.0 * l_payload / (fast["TDATA"] * time_factor)
    return {
        "S_slow_drr_mbps": s_slow_mbps,
        "S_fast_drr_mbps": s_fast_mbps,
        "S_total_drr_mbps": s_slow_mbps + (n - 1) * s_fast_mbps,
        "charged_airtime_share": 1.0 / n,
    }


def trace_drr_schedule(r_slow: float, r_fast: float, l_payload: int, quantum_us: float = 500.0, num_steps: int = 10) -> List[Dict[str, Any]]:
    """Simulate the first 10 scheduling decisions for 2 stations (host 0: slow, host 1: fast) for Q 4-6."""
    mpdu_size = get_mpdu_size(l_payload)
    airtime = [
        ppdu_duration_us(mpdu_size, r_slow),
        ppdu_duration_us(mpdu_size, r_fast)
    ]
    deficit = [0.0, 0.0]
    current = 0
    trace = []

    decision_num = 1
    while decision_num <= num_steps:
        before_call = list(deficit)
        # Loop mimicking schedulePacket()
        while True:
            before_charge = list(deficit)
            if deficit[current] <= 0:
                deficit[current] += quantum_us
                current = (current + 1) % 2
            else:
                cost = airtime[current]
                deficit[current] -= cost
                served = current
                trace.append({
                    "step": decision_num,
                    "served_station": f"host[{served}] ({'slow' if served == 0 else 'fast'})",
                    "airtime_cost_us": cost,
                    "deficit_before": before_call,
                    "deficit_before_charge": before_charge,
                    "deficit_after": list(deficit),
                })
                decision_num += 1
                break

    return trace


def little_law_delay_prediction(fifo_thr_mbps: float, drr_slow_mbps: float, drr_fast_mbps: float, l_payload: int, n: int) -> Dict[str, float]:
    """Calculate mean end-to-end delay using Little's Law (W = N_packets / lambda).
    
    FIFO: Shared queue capacity = 100 packets. Average per station = 100 / n packets.
    Airtime DRR: Per-station dedicated queue capacity = 50 packets.
    """
    # Packet service rate lambda = Throughput_bps / (8 * L)
    # W = Queue_occupancy / lambda = (Queue_occupancy * 8 * L) / (Throughput_mbps * 1e6)
    q_fifo_per_sta = 100.0 / n
    q_drr_per_sta = 50.0

    w_fifo_s = (q_fifo_per_sta * 8.0 * l_payload) / (fifo_thr_mbps * 1e6)
    w_drr_slow_s = (q_drr_per_sta * 8.0 * l_payload) / (drr_slow_mbps * 1e6)
    w_drr_fast_s = (q_drr_per_sta * 8.0 * l_payload) / (drr_fast_mbps * 1e6)

    return {
        "W_fifo_ms": w_fifo_s * 1000.0,
        "W_drr_slow_ms": w_drr_slow_s * 1000.0,
        "W_drr_fast_ms": w_drr_fast_s * 1000.0,
    }


if __name__ == "__main__":
    params = load_group_params()
    l_val = params["L"]
    n_val = params["n2"]
    r_slow_val = params["Rslow"]
    r_fast_val = params["Rfast"]

    print("=== Phase 2 Model Validation ===")
    print(f"Group Params: L = {l_val} B, n = {n_val}, Rslow = {r_slow_val} Mbps, Rfast = {r_fast_val} Mbps")
    
    fifo_res = downlink_fifo_analytical_throughput(l_val, n_val, r_slow_val, r_fast_val)
    print(f"\nDownlink FIFO:")
    print(f"  Per-station throughput: {fifo_res['S_station_fifo_mbps']:.4f} Mbps")
    print(f"  Total throughput: {fifo_res['S_total_fifo_mbps']:.4f} Mbps")
    print(f"  Slow station airtime fraction: {fifo_res['airtime_fraction_slow']*100:.2f}%")
    print(f"  Fast station airtime fraction: {fifo_res['airtime_fraction_fast']*100:.2f}%")
    print(f"  Throughput without slow station: {fifo_res['S_fast_only_mbps']:.4f} Mbps")
    print(f"  Throughput reduction due to slow station: {fifo_res['pct_throughput_reduction']:.2f}%")

    drr_res = airtime_fairness_analytical_throughput(l_val, n_val, r_slow_val, r_fast_val)
    print(f"\nAirtime DRR Fairness:")
    print(f"  Slow station throughput: {drr_res['S_slow_drr_mbps']:.4f} Mbps")
    print(f"  Fast station throughput: {drr_res['S_fast_drr_mbps']:.4f} Mbps")
    print(f"  Total throughput: {drr_res['S_total_drr_mbps']:.4f} Mbps")
    print(f"  Total gain over FIFO: {((drr_res['S_total_drr_mbps'] - fifo_res['S_total_fifo_mbps']) / fifo_res['S_total_fifo_mbps']) * 100:.2f}%")

    delay_res = little_law_delay_prediction(fifo_res['S_station_fifo_mbps'], drr_res['S_slow_drr_mbps'], drr_res['S_fast_drr_mbps'], l_val, n_val)
    print(f"\nLittle's Law Delays:")
    print(f"  FIFO mean delay: {delay_res['W_fifo_ms']:.2f} ms")
    print(f"  DRR slow station delay: {delay_res['W_drr_slow_ms']:.2f} ms")
    print(f"  DRR fast station delay: {delay_res['W_drr_fast_ms']:.2f} ms")

    print("\nTracing first 10 scheduling decisions (Question 4-6):")
    trace = trace_drr_schedule(r_slow_val, r_fast_val, l_val, quantum_us=500.0, num_steps=10)
    for step in trace:
        print(f"  Step {step['step']:2d}: {step['served_station']:<25} | Deficit Before: {step['deficit_before']} -> After: {step['deficit_after']}")
