"""Extract frame timings and draw trace-derived diagrams from OMNeT++ eventlogs."""
from dataclasses import dataclass
from pathlib import Path
import re
import sys

import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phase1.phase1_model import DIFS_US, SLOT_TIME_US


@dataclass(frozen=True)
class Transmission:
    node: str
    kind: str
    start_us: float
    duration_us: float
    propagation_us: float

    @property
    def end_us(self):
        return self.start_us + self.duration_us


def read_trace(path):
    modules = {}
    frames = {}
    nav = []
    ap_errors = []
    time_us = 0.0
    pending_signal = None

    def node(module):
        parent, name = modules[int(module)]
        while parent != 1 and parent in modules:
            parent, name = modules[parent]
        return name

    with Path(path).open(encoding="utf-8") as log:
        for line in log:
            if line.startswith("MC "):
                match = re.match(r"MC id (\d+).*? pid (\d+) n (\S+)", line)
                if match:
                    module, parent, name = match.groups()
                    modules[int(module)] = (int(parent), name)
            elif line.startswith("E # "):
                time_us = float(line.split()[4]) * 1e6
            elif line.startswith("BS ") and "c inet::physicallayer::WirelessSignal n " in line:
                pending_signal = line.split("WirelessSignal n ", 1)[1].split()[0]
            elif line.startswith("SD ") and pending_signal:
                fields = dict(zip(line.split()[1::2], line.split()[2::2]))
                sender = node(fields["sm"])
                kind = "DATA" if pending_signal.startswith("req-") else pending_signal
                frame = Transmission(sender, kind, time_us, float(fields["td"]) * 1e6,
                                     float(fields["pd"]) * 1e6)
                frames.setdefault((time_us, sender, kind), frame)
                pending_signal = None
            elif line.startswith("BS ") and " n NAV " in line:
                fields = dict(zip(line.split()[1::2], line.split()[2::2]))
                nav.append((node(fields["sm"]), time_us, float(fields["at"]) * 1e6))
            elif line.startswith("CMB ") and " m corruptedFrameReceived" in line:
                if node(line.split()[2]) == "ap":
                    ap_errors.append(time_us)
    return list(frames.values()), nav, ap_errors


def timing_rows(path):
    frames, _, _ = read_trace(path)
    rows = []
    for previous_ack, frame, ack in zip(frames[1::2], frames[2::2], frames[3::2]):
        if (frame.kind, ack.kind) != ("DATA", "WlanAck"):
            raise ValueError(f"Expected alternating DATA/ACK in {path}")
        # Measure steady-state backoff from the previous ACK's arrival.
        idle_start = previous_ack.end_us + previous_ack.propagation_us
        backoff = max(0.0, frame.start_us - idle_start - DIFS_US)
        rows.append({
            "idle_us": idle_start, "backoff_us": backoff,
            "k": round(backoff / SLOT_TIME_US),
            "sifs_us": ack.start_us - frame.end_us - frame.propagation_us,
            "data": frame, "ack": ack,
        })
        if len(rows) == 5:
            return rows
    raise ValueError(f"Fewer than five complete exchanges in {path}")


def generate_timing_diagram(results_dir, output_dir):
    path = Path(results_dir) / "Timing-#0.elog"
    rows = timing_rows(path)
    print("\nTiming-#0.elog, first five steady-state exchanges (all times in us)")
    print("No.   DATA start    DATA duration   SIFS    ACK duration   Backoff   k")
    for i, row in enumerate(rows, 1):
        print(f"{i:3d} {row['data'].start_us:12.6f} {row['data'].duration_us:14.3f} "
              f"{row['sifs_us']:7.3f} {row['ack'].duration_us:14.3f} {row['backoff_us']:9.3f} {row['k']:3d}")

    row = rows[0]
    data, ack = row["data"], row["ack"]
    fig, ax = plt.subplots(figsize=(9, 2.4), layout="constrained")
    segments = [
        ("DIFS", row["idle_us"], DIFS_US, "#377eb8"),
        ("Backoff", row["idle_us"] + DIFS_US, row["backoff_us"], "#f0a23b"),
        ("DATA", data.start_us, data.duration_us, "#28856d"),
        ("SIFS", data.end_us + data.propagation_us, row["sifs_us"], "#a879b7"),
        ("ACK", ack.start_us, ack.duration_us, "#cc5c51"),
    ]
    for label, start, width, color in segments:
        ax.barh(0, width, left=start, height=0.45, color=color)
        ax.text(start + width / 2, 0.33, f"{label}\n{width:.0f} µs", ha="center", fontsize=9)
    ax.set(ylim=(-0.45, 0.8), yticks=[], xlabel="Simulation time (µs)",
           title="Timing-#0.elog · second complete DATA/ACK exchange")
    fig.savefig(Path(output_dir) / "phase1_frame_exchange.png", dpi=220)
    plt.close(fig)


def generate_hidden_terminal_diagram(results_dir, output_dir):
    plain, _, errors = read_trace(Path(results_dir) / "HiddenTrace-rtsThreshold=3000B-#0.elog")
    rts, nav, _ = read_trace(Path(results_dir) / "HiddenTrace-rtsThreshold=100B-#0.elog")
    first, second = next(
        (a, b) for a, b in zip(plain, plain[1:])
        if a.kind == b.kind == "DATA" and a.node != b.node and b.start_us < a.end_us
        and any(b.start_us <= error <= b.end_us + b.propagation_us + 0.01 for error in errors)
    )
    cts = next(frame for frame in rts if frame.kind == "CTS")
    protected = next(frame for frame in rts if frame.start_us > cts.start_us and frame.kind == "DATA")
    reservation = next(
        (station, start, end) for station, start, end in nav
        if station.startswith("host") and station != protected.node
        and cts.end_us <= start < protected.start_us
    )

    fig, axes = plt.subplots(2, 1, figsize=(9, 5), layout="constrained")
    levels = {"ap": 0, "host[1]": 1, "host[0]": 2}
    for ax in axes:
        ax.set(yticks=list(levels.values()), yticklabels=list(levels), xlabel="Simulation time (µs)")
        ax.grid(axis="x", alpha=0.25)
    for frame in (first, second):
        start = frame.start_us + frame.propagation_us
        axes[0].barh(levels[frame.node], frame.duration_us, left=start, height=0.35, color="#28856d")
    overlap = second.start_us + second.propagation_us
    end = first.end_us + first.propagation_us
    axes[0].barh(0, end - overlap, left=overlap, height=0.35, color="#cc5c51", label="Overlap at AP")
    axes[0].legend(loc="upper right")
    axes[0].set_title("HiddenTrace · 3000 B threshold · arrival intervals at AP")
    for frame in rts:
        if frame.start_us > reservation[2]:
            break
        kind = "ACK" if frame.kind == "WlanAck" else frame.kind
        axes[1].barh(levels[frame.node], frame.duration_us, left=frame.start_us, height=0.35,
                     color="#28856d" if kind == "DATA" else "#377eb8")
        axes[1].text(frame.start_us + frame.duration_us / 2, levels[frame.node] + 0.24,
                     kind, ha="center", fontsize=8)
    station, start, end = reservation
    axes[1].barh(levels[station], end - start, left=start, height=0.35, color="#f0a23b", label="NAV")
    axes[1].legend(loc="upper right")
    axes[1].set_title("HiddenTrace · 100 B threshold · other station sets NAV after CTS")
    fig.savefig(Path(output_dir) / "phase1_hidden_terminal_nav.png", dpi=220)
    plt.close(fig)
    print(f"HiddenTrace collision: AP arrival overlap {overlap:.3f}–{first.end_us + first.propagation_us:.3f} µs")
    print(f"HiddenTrace CTS/NAV: {station} sets NAV at {start:.3f} µs until {end:.3f} µs")


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    output_dir = directory / "figures"
    output_dir.mkdir(exist_ok=True)
    generate_timing_diagram(directory / "results", output_dir)
    generate_hidden_terminal_diagram(directory / "results", output_dir)
