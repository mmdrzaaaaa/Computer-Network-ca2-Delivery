"""Reproduce the roaming, power and handover analysis from the recorded vectors."""
import argparse
from pathlib import Path
import math
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.omnet_parser import parse_vec_file
from common.utils import confidence_interval, load_group_params
from phase3.phase3_model import (
    HandoverStateMachine, active_scan_duration_ms, mean_received_power_dbm,
    theoretical_handover_position_m,
)

PHASE = Path(__file__).resolve().parent
NOISE_DBM = -110.0  # Roaming.radioMedium.backgroundNoise.power in the Survey scalars
SENSITIVITY_DBM = -85.0  # Roaming.meter.wlan[*].radio.receiver.sensitivity
THRESHOLD_DBM = -75.0
BEACON_CHANNELS = (1, 3)


def survey_events(results_dir, stop):
    surveys = []
    for path in sorted(results_dir.glob("Survey-*.vec")):
        vectors = parse_vec_file(path)
        samples = []
        for i in range(2):
            times, snir = vectors[(f"Roaming.meter.wlan[{i}].radio", "minSnir:vector ETV")]
            samples.extend((t, i + 1, NOISE_DBM + 10 * math.log10(s))
                           for t, s in zip(times, snir) if t <= stop and s > 0)
        surveys.append((path.name, sorted(samples)))
    return surveys


def plot_power_vs_distance(surveys, params, output_dir):
    d_total, speed, alpha = (params[k] for k in ("D", "v", "alpha"))
    fig, ax = plt.subplots(figsize=(8.5, 5), layout="constrained")
    distances = np.geomspace(2, math.hypot(d_total, 2), 160)
    near_residuals, far_residuals = [], []
    for ap, (channel, color) in enumerate(zip(BEACON_CHANNELS, ("#28778b", "#e28e36")), 1):
        samples = [(math.hypot(speed * t - (ap - 1) * d_total, 2), power)
                   for _, events in surveys for t, station, power in events if station == ap]
        if samples:
            ax.scatter(*zip(*samples), color=color, alpha=0.25, s=12, label=f"AP{ap} received")
        freq = 5.010 + 0.020 * channel
        for distance, power in samples:
            residual = power - mean_received_power_dbm(distance, alpha, freq_ghz=freq)
            if distance < 12:
                near_residuals.append(residual)
            if distance > 32:
                far_residuals.append(residual)
        ax.plot(distances, [mean_received_power_dbm(d, alpha, freq_ghz=freq) for d in distances],
                color=color, label=f"AP{ap} model mean")
    if near_residuals and far_residuals:
        print(f"Mean model residual: {np.mean(near_residuals):+.2f} dB below 12 m, "
              f"{np.mean(far_residuals):+.2f} dB above 32 m")
    ax.axhline(SENSITIVITY_DBM, color="#b33a3a", linestyle="--", label="Receiver sensitivity")
    ax.set(xscale="log", xlabel="Distance to AP (m)", ylabel="Received power (dBm)",
           title="Survey beacons during movement")
    ax.grid(True, which="both", alpha=0.25)
    ax.legend()
    fig.savefig(output_dir / "phase3_power_vs_distance.png", dpi=220)
    plt.close(fig)


def evaluate_state_machine(surveys, params, output_dir):
    speed, spacing, bi = (params[k] for k in ("v", "D", "BI"))
    records = []
    for filename, events in surveys:
        for n in (1, 10):
            for h in (0, 2, 4, 6, 8, 10):
                machine = HandoverStateMachine(THRESHOLD_DBM, h, n, bi / 1000)
                for t, ap, power in events:
                    machine.process_beacon(t, ap, power)
                machine.advance_to(spacing / speed)
                positions = [speed * time for time, _, _, _ in machine.handovers]
                records.append({"run": filename, "N": n, "H": h, "handovers": len(positions),
                                "last x (m)": positions[-1] if positions else np.nan,
                                "first x (m)": positions[0] if positions else np.nan,
                                "disconnects": len(machine.disconnect_times)})
    runs = pd.DataFrame(records)
    print(f"\nHandover replay, T={THRESHOLD_DBM:g} dBm")
    print(runs.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    summary = runs.groupby(["N", "H"])[["handovers", "last x (m)", "disconnects"]].mean()
    print("\nThree-Survey means")
    print(summary.to_string(float_format=lambda x: f"{x:.3f}"))
    print(f"Noise-free H=6 dB crossing (equal reference power): "
          f"{theoretical_handover_position_m(spacing, params['alpha'], 6):.3f} m")

    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    for n in (1, 10):
        ax.plot(summary.loc[n].index, summary.loc[n]["handovers"], marker="o", label=f"N = {n}")
    ax.set(xlabel="Hysteresis H (dB)", ylabel="Mean handovers", title="Handover replay on the three Survey runs")
    ax.legend()
    ax.grid(True, alpha=0.25)
    fig.savefig(output_dir / "phase3_handovers_vs_hysteresis.png", dpi=220)
    plt.close(fig)
    return runs


def handover_timeline(path):
    vectors = parse_vec_file(path)
    ap1 = vectors["Roaming.ap1.sink", "packets:vector(packetLength) ETV"][0]
    ap2 = vectors["Roaming.ap2.sink", "packets:vector(packetLength) ETV"][0]
    # The first AP2 delivery ends this handover. Keep the AP1 delivery
    # immediately before it even if a dataset includes another handover.
    first_delivery = ap2[0]
    last_delivery = ap1[ap1 < first_delivery][-1]
    agent = "Roaming.host.wlan.agent"
    request_t, request_code = vectors[agent, "sentRequest:vector ETV"]
    confirm_t, confirm_code = vectors[agent, "acceptConfirm:vector ETV"]
    channel_t, channels = vectors["Roaming.host.wlan.radio", "radioChannel:vector ETV"]

    scan_start = request_t[(request_code == 1) & (request_t <= first_delivery)][-1]

    def event(times, codes, kind):
        return times[(times >= scan_start) & (times <= first_delivery) & (codes == kind)][0]

    scan_end = event(confirm_t, confirm_code, 1)
    rows = [("Last AP1 delivery", last_delivery), ("Send scan request", scan_start)]
    rows.extend((f"Start dwell on channel {int(ch)}", t)
                for t, ch in zip(channel_t, channels) if scan_start <= t < scan_end)
    rows.extend([
        ("Accept scan confirm", scan_end),
        ("Send authentication request", event(request_t, request_code, 2)),
        ("Accept authentication confirm", event(confirm_t, confirm_code, 2)),
        ("Send association request", event(request_t, request_code, 4)),
        ("Accept association confirm", event(confirm_t, confirm_code, 4)),
        ("First AP2 delivery", first_delivery),
    ])
    return rows, (first_delivery - last_delivery) * 1e3, scan_start, (scan_end - scan_start) * 1e3


def analyze_blackout_times(results_dir, params):
    speed, spacing = params["v"], params["D"]
    output = {}
    for config, n_channels in (("Walk", params["nCh"]), ("ScanNeighbor", 2)):
        records = []
        for path in sorted(results_dir.glob(f"{config}-*.vec")):
            rows, outage, start, scan = handover_timeline(path)
            x = min(start * speed, spacing)
            records.append({"run": path.name, "scan start s": start, "scan start m": x,
                            "sticky delay s": start - spacing / (2 * speed), "sticky delay m": x - spacing / 2,
                            "scan ms": scan, "outage ms": outage})
            if config == "Walk" and path.name == "Walk-#0.vec":
                print("\nWalk-#0.vec handover timeline")
                for name, time in rows:
                    print(f"{time:12.9f} s  {name}")
        if records:
            data = pd.DataFrame(records)
            output[config] = data
            mean, low, high = confidence_interval(data["outage ms"])
            print(f"Mean scan start: {data['scan start m'].mean():.3f} m")
            print(f"\n{config}")
            print(data.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
            print(f"Outage {mean:.2f} ms (95% CI [{low:.2f}, {high:.2f}]); "
                  f"two-active-channel prediction {active_scan_duration_ms(n_channels, 2):.0f} ms")
    if len(output) == 2:
        delta = output["Walk"]["outage ms"].mean() - output["ScanNeighbor"]["outage ms"].mean()
        print(f"Measured outage reduction: {delta:.2f} ms")
    return output


def main(results_dir=None, output_dir=None):
    params = load_group_params()
    results_dir = Path(results_dir) if results_dir else PHASE / "results"
    output_dir = Path(output_dir) if output_dir else PHASE / "figures"
    output_dir.mkdir(parents=True, exist_ok=True)
    analyze_blackout_times(results_dir, params)
    surveys = survey_events(results_dir, params["D"] / params["v"])
    if surveys:
        plot_power_vs_distance(surveys, params, output_dir)
        evaluate_state_machine(surveys, params, output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results-dir", help="Read from this directory instead of the bundled results")
    parser.add_argument("--output-dir", help="Write figures to this directory")
    args = parser.parse_args()
    main(args.results_dir, args.output_dir)
