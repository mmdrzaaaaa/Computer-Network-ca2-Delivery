"""Phase 3: Analytical modeling of Roaming, Sticky Client, and Handover State Machine.
Implements the exact formulas, theoretical derivations, and the State Machine for CA2 Section 5.
"""

from collections import deque
import math
import os
import sys
from typing import Optional

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.utils import load_group_params


def active_scan_duration_ms(n_ch: int, k_active: int, probe_delay_ms: float = 100.0,
                           min_channel_time_ms: float = 150.0, max_channel_time_ms: float = 300.0) -> float:
    """Calculate analytical active scanning duration in milliseconds.
    
    Formula: T_scan = n_ch * probeDelay + k_active * maxChannelTime + (n_ch - k_active) * minChannelTime
    """
    return n_ch * probe_delay_ms + k_active * max_channel_time_ms + (n_ch - k_active) * min_channel_time_ms


def theoretical_handover_position_m(d_total: float, alpha: float, h_db: float) -> float:
    """Calculate theoretical handover position x (in meters) ignoring 2m offset in absence of noise.
    
    P2(x) - P1(x) = H (in dB)
    10 * alpha * log10(x / (D - x)) = H
    gamma = 10^(H / (10 * alpha))
    x = (gamma / (1 + gamma)) * D
    """
    if h_db == 0.0:
        return d_total / 2.0
    gamma = 10.0 ** (h_db / (10.0 * alpha))
    return (gamma / (1.0 + gamma)) * d_total


def mean_received_power_dbm(d_meters: float, alpha: float, p_tx_mw: float = 20.0, freq_ghz: float = 5.03) -> float:
    """Calculate mean received power in dBm using Log-Distance Path Loss from d0 = 1 m."""
    c = 299792458.0
    wavelength = c / (freq_ghz * 1e9)
    pl_d0 = 20.0 * math.log10((4.0 * math.pi * 1.0) / wavelength)  # ~46.49 dB
    p_tx_dbm = 10.0 * math.log10(p_tx_mw)  # ~13.01 dBm
    return p_tx_dbm - pl_d0 - 10.0 * alpha * math.log10(max(d_meters, 0.1))


class HandoverStateMachine:
    """Replay Survey beacons with threshold/hysteresis and explicit disconnection."""

    def __init__(self, t_threshold_dbm: float, h_hysteresis_db: float, n_sma: int, bi_seconds: float):
        if n_sma < 1 or bi_seconds <= 0 or h_hysteresis_db < 0:
            raise ValueError("N and BI must be positive and H must be nonnegative")
        self.t_threshold = t_threshold_dbm
        self.h_hysteresis = h_hysteresis_db
        self.n_sma = n_sma
        self.timeout_duration = 3.5 * bi_seconds
        self.current_ap = 1
        self.last_connected_ap = 1
        self.last_beacon_time = {1: 0.0, 2: -math.inf}
        self.beacon_history = {ap: deque(maxlen=n_sma) for ap in (1, 2)}
        self.handovers = []
        self.disconnect_times = []

    def get_estimated_power(self, ap_id: int) -> Optional[float]:
        history = self.beacon_history[ap_id]
        return sum(history) / self.n_sma if len(history) == self.n_sma else None

    def advance_to(self, time: float):
        if self.current_ap is not None:
            expiry = self.last_beacon_time[self.current_ap] + self.timeout_duration
            if expiry <= time:
                self.disconnect_times.append(expiry)
                self.current_ap = None

    def connect(self, ap_id: int, time: float, reason: str):
        if ap_id != self.last_connected_ap:
            self.handovers.append((time, self.last_connected_ap, ap_id, reason))
        self.current_ap = self.last_connected_ap = ap_id

    def process_beacon(self, time: float, ap_id: int, power_dbm: float):
        self.advance_to(time)
        self.beacon_history[ap_id].append(power_dbm)
        self.last_beacon_time[ap_id] = time

        if self.current_ap is None:
            # Reacquire from a beacon heard after disconnection.
            self.connect(ap_id, time, "reacquire")
            return

        other_ap = 3 - self.current_ap
        if time - self.last_beacon_time[other_ap] >= self.timeout_duration:
            return
        current_power = self.get_estimated_power(self.current_ap)
        other_power = self.get_estimated_power(other_ap)
        if (current_power is not None and other_power is not None
                and current_power < self.t_threshold and other_power >= current_power + self.h_hysteresis
                and other_power > current_power):
            self.connect(other_ap, time, "hysteresis")


if __name__ == "__main__":
    params = load_group_params()
    d_val = params["D"]
    v_val = params["v"]
    bi_val = params["BI"] / 1000.0  # seconds
    n_ch_val = params["nCh"]
    alpha_val = params["alpha"]

    print("=== Phase 3 Model Validation ===")
    print(f"Group Params: D = {d_val} m, v = {v_val} m/s, BI = {bi_val*1000:.0f} ms, nCh = {n_ch_val}, alpha = {alpha_val}")

    # Active scanning duration (Walk: n_ch=4, k_active=2; ScanNeighbor: n_ch=2, k_active=2)
    t_scan_walk = active_scan_duration_ms(n_ch_val, k_active=2)
    t_scan_neighbor = active_scan_duration_ms(2, k_active=2)
    print(f"\nActive Scan Durations:")
    print(f"  Walk (nCh = {n_ch_val}, 2 active channels): {t_scan_walk:.1f} ms")
    print(f"  ScanNeighbor (2 channels, 2 active): {t_scan_neighbor:.1f} ms")
    print(f"  Predicted blackout reduction: {t_scan_walk - t_scan_neighbor:.1f} ms")

    # Theoretical handover location without noise for different H
    print(f"\nTheoretical Handover Positions (D = {d_val} m, alpha = {alpha_val}):")
    for h in [0, 2, 4, 6, 8, 10]:
        x_h = theoretical_handover_position_m(d_val, alpha_val, float(h))
        print(f"  H = {h:2d} dB -> x = {x_h:.2f} m (fraction: {x_h/d_val*100:.1f}%)")
