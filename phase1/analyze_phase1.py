"""Comprehensive analysis script for CA2 Phase 1.
Reads simulation results, computes analytical models, generates all tables and plots
required for the Phase 1 report.
"""

import argparse
import os
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.utils import load_group_params, confidence_interval, jain_fairness, setup_plot_style
from common.omnet_parser import load_scalars_df
from phase1.generate_phase1_figures import generate_timing_diagram, generate_hidden_terminal_diagram
from phase1.phase1_model import (
    get_durations, single_station_throughput_mbps, slotted_throughput_mbps,
    hidden_terminal_powers, rts_cts_overhead_analysis
)

setup_plot_style()


def station_attempt_counts(scalars):
    station_dcf = scalars[scalars["module"].str.fullmatch(r"Contention\.host\[\d+\]\.wlan\.mac\.dcf")]
    counts = station_dcf.groupby("name")["value"].sum()
    return tuple(counts[name + ":count"] for name in (
        "packetSentToPeerWithoutRetry", "packetSentToPeerWithRetry", "packetDropRetryLimitReached"
    ))


def analyze_phase1(results_dir: str = None, output_dir: str = None):
    if results_dir is None:
        results_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
    if output_dir is None:
        output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
    os.makedirs(output_dir, exist_ok=True)
    params = load_group_params()
    l_payload = params["L"]
    r_data = params["R"]
    t_meas = 10.0  # seconds (12s sim - 2s warmup)

    print(f"==================================================")
    print(f"        CA2 Phase 1 Analysis - Full Report        ")
    print(f"Students: {', '.join(params['students'])}")
    print(f"L = {l_payload} B, R = {r_data} Mbps")
    print(f"==================================================\n")

    durations = get_durations(l_payload, r_data)
    s1_theoretical = single_station_throughput_mbps(l_payload, r_data)

    print(f"--- 1.1 Frame Exchange Timing & S1 ---")
    print(f"  DIFS: {durations['DIFS']:.1f} us, SIFS: {durations['SIFS']:.1f} us, Slot: {durations['sigma']:.1f} us")
    print(f"  B_DATA: {durations['B_DATA']} B, TDATA: {durations['TDATA']:.1f} us")
    print(f"  B_ACK: {durations['B_ACK']} B, TACK: {durations['TACK']:.1f} us (sent at {durations['ack_rate']:g} Mbps)")
    print(f"  Theoretical S1: {s1_theoretical:.4f} Mbps\n")

    # Load Sweep scalars if available
    df_sweep = load_scalars_df(results_dir, "Sweep")
    if not df_sweep.empty:
        print("--- 1.3 Sweep Study Results (Varying n) ---")
        n_vals = sorted(df_sweep["n"].dropna().unique().astype(int))
        sweep_records = []

        for n in n_vals:
            sub = df_sweep[df_sweep["n"] == n]
            
            # S from ap.sink packets:count
            sink_pkts = sub[(sub["module"].str.endswith("ap.sink")) & (sub["name"] == "packets:count")]
            thr_mbps = (sink_pkts["value"] * 8.0 * l_payload / t_meas) / 1e6
            s_mean, s_low, s_high = confidence_interval(thr_mbps.tolist())

            # Collision probability estimation from MAC statistics across all stations
            n_first, n_retry, n_drop = station_attempt_counts(sub)

            if (n_retry + n_first) > 0 and n > 1:
                p_hat = (n_retry + n_drop) / (n_retry + n_first)
                tau_hat = 1.0 - (1.0 - p_hat) ** (1.0 / (n - 1))
            else:
                p_hat = 0.0
                tau_hat = durations["tau0"]

            # Analytical models
            s_model_tau0 = slotted_throughput_mbps(n, l_payload, r_data, durations["tau0"])
            s_model_tau_hat = slotted_throughput_mbps(n, l_payload, r_data, tau_hat)

            sweep_records.append({
                "n": n,
                "S_sim_mean": s_mean,
                "S_sim_ci_low": s_low,
                "S_sim_ci_high": s_high,
                "p_hat": p_hat,
                "tau_hat": tau_hat,
                "S_model_tau0": s_model_tau0,
                "S_model_tau_hat": s_model_tau_hat,
            })

        df_summary = pd.DataFrame(sweep_records)
        df_summary["1/n"] = 1 / df_summary["n"]
        print(df_summary.to_string(index=False))
        at_30 = df_summary.loc[df_summary["n"] == 30]
        if len(at_30) == 1:
            row = at_30.iloc[0]
            for model in ("S_model_tau0", "S_model_tau_hat"):
                error = (row[model] / row["S_sim_mean"] - 1) * 100
                print(f"  n=30 signed relative error for {model}: {error:+.2f}%")


        # Plot S(n) vs models
        fig, ax = plt.subplots(figsize=(9, 5.5))
        ax.errorbar(df_summary["n"], df_summary["S_sim_mean"],
                    yerr=[df_summary["S_sim_mean"] - df_summary["S_sim_ci_low"],
                          df_summary["S_sim_ci_high"] - df_summary["S_sim_mean"]],
                    fmt="o-", label="Simulation (95% CI)", capsize=4, color="navy")
        ax.plot(df_summary["n"], df_summary["S_model_tau0"], "r--s", label=r"Model ($\tau_0$ constant)")
        ax.plot(df_summary["n"], df_summary["S_model_tau_hat"], "g--^", label=r"Model ($\hat{\tau}$ measured)")

        ax.set_xlabel("Number of Stations ($n$)")
        ax.set_ylabel("Throughput (Mbps)")
        ax.set_title(f"Saturation Throughput vs. Number of Stations ($L={l_payload}$B, $R={r_data}$Mbps)")
        ax.grid(True)
        ax.legend()
        plt.tight_layout()
        plot_path = os.path.join(output_dir, "phase1_sweep_throughput.png")
        plt.savefig(plot_path, dpi=300)
        plt.close()
        print(f"\nSaved plot to: {plot_path}")
    else:
        print("Note: No Sweep results files found yet in results directory (simulations pending).")

    n_range = np.arange(1, 51)
    s_fixed = [slotted_throughput_mbps(n, l_payload, r_data, durations["tau0"]) for n in n_range]
    print(f"\nFixed-tau model peak: n={n_range[np.argmax(s_fixed)]}, {max(s_fixed):.4f} Mbps")
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    ax.plot(n_range, s_fixed, color="navy")
    ax.set(xlabel="Number of stations", ylabel="Throughput (Mbps)", title="Fixed-attempt model, n = 1–50")
    ax.grid(True)
    fig.savefig(os.path.join(output_dir, "phase1_fixed_tau.png"), dpi=220)
    plt.close(fig)

    # Load Hidden Terminal results if available
    df_hidden = load_scalars_df(results_dir, "Hidden")
    if not df_hidden.empty:
        print("\n--- 1.4 Hidden Terminal Results ---")
        power = hidden_terminal_powers()
        print(f"  Received AP power at 100 m: {power['P_rx_100m_dBm']:.2f} dBm")
        print(f"  Received peer power at 200 m: {power['P_rx_200m_dBm']:.2f} dBm")
        for threshold in (3000, 100):
            sub = df_hidden[df_hidden["rtsThreshold"] == threshold]
            if sub.empty:
                continue
            print(f"\nRTS threshold: {threshold} B")
            received = sub[sub["name"] == "packetReceivedFromPeer:count"].pivot(
                index="run", columns="module", values="value"
            )
            station_modules = [f"Contention.host[{i}].wlan.mac.dcf" for i in range(2)]
            station_throughput = received[station_modules] * (8.0 * l_payload / t_meas / 1e6)
            if threshold == 100:
                station_throughput /= 2
            ap = sub[(sub["module"] == "Contention.ap.sink") & (sub["name"] == "packets:count")]
            total = ap["value"] * (8.0 * l_payload / t_meas / 1e6)
            print(f"  Station estimates (Mbps): {station_throughput.mean().round(4).to_list()}")
            print(f"  Total AP goodput (Mbps): {total.mean():.4f}")
            print(f"  Mean Jain index across runs: {station_throughput.apply(jain_fairness, axis=1).mean():.6f}")
            print(f"  Jain index of mean station estimates: {jain_fairness(station_throughput.mean()):.6f}")
            n_first, n_retry, n_drop = station_attempt_counts(sub)
            print(f"  Retry-limit drops: {n_drop:.0f} across {len(ap)} runs ({n_drop/len(ap):.1f} per run)")
            if threshold == 3000:
                p_hat = (n_retry + n_drop) / (n_retry + n_first)
                collisions_per_success = p_hat / (2 * (1 - p_hat))
                overhead = rts_cts_overhead_analysis(l_payload, r_data)
                print(f"  Attempts: first={n_first:.0f}, retry={n_retry:.0f}, drop={n_drop:.0f}")
                print(f"  Estimated p={p_hat:.5f}; collisions per success={collisions_per_success:.5f}")
                print(f"  RTS/CTS overhead per success: {overhead['overhead_succ_us']:.1f} us")
                print(f"  Saved per collision: {overhead['savings_per_coll_us']:.1f} us")
                print(f"  Expected savings per success: {overhead['savings_per_coll_us'] * collisions_per_success:.2f} us")

    if os.path.exists(os.path.join(results_dir, "Timing-#0.elog")):
        generate_timing_diagram(results_dir, output_dir)
    if all(os.path.exists(os.path.join(results_dir, f"HiddenTrace-rtsThreshold={t}B-#0.elog")) for t in (100, 3000)):
        generate_hidden_terminal_diagram(results_dir, output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results-dir", help="Read from this directory instead of the bundled results")
    parser.add_argument("--output-dir", help="Write figures to this directory")
    args = parser.parse_args()
    analyze_phase1(args.results_dir, args.output_dir)
