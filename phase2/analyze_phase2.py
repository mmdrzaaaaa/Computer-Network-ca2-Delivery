"""Reproduce Phase 2 tables and figures from OMNeT++ scalar results."""
import argparse
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.omnet_parser import load_scalars_df
from common.utils import confidence_interval, jain_fairness, load_group_params
from phase2.generate_phase2_figures import generate_phase2_figures
from phase2.phase2_model import (
    airtime_fairness_analytical_throughput,
    downlink_fifo_analytical_throughput,
    get_station_packet_durations,
    little_law_delay_prediction,
    SIFS_US,
    trace_drr_schedule,
)

CONFIGS = ("Uplink", "DownlinkFifo", "DownlinkAirtime", "LowLoadFifo", "LowLoadAirtime")


def analyze_phase2(results_dir=None, output_dir=None):
    phase_dir = Path(__file__).resolve().parent
    results_dir = Path(results_dir) if results_dir else phase_dir / "results"
    output_dir = Path(output_dir) if output_dir else phase_dir / "figures"
    output_dir.mkdir(parents=True, exist_ok=True)
    params = load_group_params()
    payload, n, slow, fast = (params[k] for k in ("L", "n2", "Rslow", "Rfast"))
    t_meas = 10.0  # 12 seconds minus the 2-second warmup.

    fifo = downlink_fifo_analytical_throughput(payload, n, slow, fast)
    drr = airtime_fairness_analytical_throughput(payload, n, slow, fast)
    predicted_delays = little_law_delay_prediction(
        fifo["S_station_fifo_mbps"], drr["S_slow_drr_mbps"], drr["S_fast_drr_mbps"], payload, n
    )
    print(f"Slow MPDU and timing: {fifo['d_slow']}")
    print(f"Fast MPDU and timing: {fifo['d_fast']}")
    print(f"FIFO prediction: {fifo['S_station_fifo_mbps']:.4f} Mbps per station, "
          f"{fifo['S_total_fifo_mbps']:.4f} Mbps total")
    print(f"Fast-only FIFO: {fifo['S_fast_only_mbps']:.4f} Mbps per station, "
          f"slow station reduces fast throughput by {fifo['pct_throughput_reduction']:.2f}%")
    print(f"DRR prediction: {drr['S_slow_drr_mbps']:.4f} Mbps slow, {drr['S_fast_drr_mbps']:.4f} Mbps fast, "
          f"{drr['S_total_drr_mbps']:.4f} Mbps total")
    print("Little's Law predicted delay (ms):", predicted_delays)
    print("\nFirst ten scheduler calls with two backlogged queues, deficits in us")
    print(pd.DataFrame(trace_drr_schedule(slow, fast, payload)).to_string(index=False))

    summaries = {}
    for config in CONFIGS:
        scalars = load_scalars_df(results_dir, config)
        if scalars.empty:
            continue
        rows = []
        for station in range(n):
            module = f"Anomaly.server.app[{station}]" if config == "Uplink" else f"Anomaly.host[{station}].app[0]"
            app = scalars[scalars["module"] == module]
            received = app.loc[app["name"] == "packetReceived:count", "value"]
            if received.empty:
                raise ValueError(f"{config}: missing receive count for {module}")
            duration = get_station_packet_durations(payload, slow if station == 0 else fast)
            throughput = received * (8 * payload / t_meas / 1e6)
            mean, low, high = confidence_interval(throughput)
            rows.append({
                "station": station, "Mbps": mean, "CI low": low, "CI high": high,
                "exchange %": received.mean() * (duration["TDATA"] + SIFS_US + duration["TACK"]) / t_meas / 1e4,
                "DATA %": received.mean() * duration["TDATA"] / t_meas / 1e4,
                "delay ms": app.loc[app["name"] == "endToEndDelay:histogram:mean", "value"].mean() * 1e3,
            })
        table = pd.DataFrame(rows)
        summaries[config] = table
        print(f"\n{config}")
        print(table.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
        print(f"Total {table['Mbps'].sum():.4f} Mbps, Jain throughput {jain_fairness(table['Mbps']):.6f}, "
              f"Jain exchange airtime {jain_fairness(table['exchange %']):.6f}, "
              f"Jain DATA airtime {jain_fairness(table['DATA %']):.6f}")
        if config.startswith("LowLoad"):
            sent = scalars.loc[(scalars["module"] == "Anomaly.server.app[0]") &
                               (scalars["name"] == "packetSent:count"), "value"].sum()
            delivered = table.iloc[0]["Mbps"] * 1e6 * t_meas / (8 * payload) * scalars["run"].nunique()
            print(f"Slow station: {delivered:.0f} delivered / {sent:.0f} offered in the measurement windows")
    if "DownlinkFifo" in summaries and "DownlinkAirtime" in summaries:
        fifo_sim = summaries["DownlinkFifo"]["Mbps"]
        drr_sim = summaries["DownlinkAirtime"]["Mbps"]
        print(f"\nDRR throughput change vs FIFO: total {(drr_sim.sum()/fifo_sim.sum()-1)*100:+.2f}%, "
              f"slow {(drr_sim.iloc[0]/fifo_sim.iloc[0]-1)*100:+.2f}%")
        for station, actual in enumerate(drr_sim):
            expected = drr["S_slow_drr_mbps" if station == 0 else "S_fast_drr_mbps"]
            print(f"DRR host[{station}] model error: {(expected/actual-1)*100:+.2f}%")

    generate_phase2_figures(summaries, predicted_delays, output_dir)
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results-dir", help="Read from this directory instead of the bundled results")
    parser.add_argument("--output-dir", help="Write figures to this directory")
    args = parser.parse_args()
    analyze_phase2(args.results_dir, args.output_dir)
