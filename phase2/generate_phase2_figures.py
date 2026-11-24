"""Plot Phase 2 comparisons from the same measurements printed in the tables."""
import matplotlib.pyplot as plt
import numpy as np


def generate_phase2_figures(summaries, predictions, output_dir):
    def comparison(filename, title, ylabel, labels, first, second, series):
        fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
        x = np.arange(len(labels))
        ax.bar(x - 0.19, first, width=0.38, label=series[0], color="#28778b")
        ax.bar(x + 0.19, second, width=0.38, label=series[1], color="#e28e36")
        ax.set(title=title, ylabel=ylabel, xticks=x, xticklabels=labels)
        ax.legend()
        ax.grid(axis="y", alpha=0.2)
        fig.savefig(output_dir / filename, dpi=220)
        plt.close(fig)

    saturated = ("Uplink", "DownlinkFifo", "DownlinkAirtime")
    labels = ["Uplink", "Downlink FIFO", "Downlink DRR"]
    if all(config in summaries for config in saturated):
        for col, key, title, unit in [
            ("Mbps", "throughput_comparison", "Mean useful throughput per station", "Mbps"),
            ("exchange %", "airtime_fairness", "Successful exchange airtime by station", "% of wall time"),
        ]:
            tables = [summaries[config][col] for config in saturated]
            comparison(f"phase2_{key}.png", title, unit, labels,
                       [table.iloc[0] for table in tables], [table.iloc[1:].mean() for table in tables],
                       ["Slow station", "Mean of fast stations"])

        fifo = summaries["DownlinkFifo"]["delay ms"]
        drr = summaries["DownlinkAirtime"]["delay ms"]
        comparison("phase2_delay_comparison.png", "End-to-end delay and Little’s Law", "ms",
                   ["FIFO slow", "FIFO fast (host 1)", "DRR slow", "DRR fast (host 1)"],
                   [fifo.iloc[0], fifo.iloc[1], drr.iloc[0], drr.iloc[1]],
                   [predictions["W_fifo_ms"], predictions["W_fifo_ms"],
                    predictions["W_drr_slow_ms"], predictions["W_drr_fast_ms"]],
                   ["Measured", "Predicted"])

    if all(config in summaries for config in ("LowLoadFifo", "LowLoadAirtime")):
        tables = [summaries[config] for config in ("LowLoadFifo", "LowLoadAirtime")]
        fig, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
        for ax, col, unit in zip(axes, ("Mbps", "delay ms"), ("Throughput (Mbps)", "End-to-end delay (ms)")):
            x = np.arange(2)
            ax.bar(x - 0.18, [table.iloc[0][col] for table in tables], width=0.36, label="Slow host[0]")
            ax.bar(x + 0.18, [table.iloc[1][col] for table in tables], width=0.36, label="Fast host[1]")
            ax.set(ylabel=unit, xticks=x, xticklabels=["FIFO", "DRR"])
            ax.legend()
        fig.suptitle("Low offered load for the slow station")
        fig.savefig(output_dir / "phase2_low_load.png", dpi=220)
        plt.close(fig)


if __name__ == "__main__":
    from analyze_phase2 import analyze_phase2
    analyze_phase2()
