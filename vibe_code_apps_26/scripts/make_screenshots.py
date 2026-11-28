"""Generate README / PR screenshots for Ops Lab UI."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 1, figsize=(10, 5.5), facecolor="#0a0e14")
    for ax in axes:
        ax.set_facecolor("#121820")
        ax.tick_params(colors="#7d93ad")
        for spine in ax.spines.values():
            spine.set_color("#243044")

    t = list(range(48))
    dat = [12.8 + 0.35 * (i % 8 - 4) / 4 for i in t]
    sap = [800 + 120 * (i % 12 - 6) / 6 for i in t]
    axes[0].plot(t, dat, color="#fbbf24", linewidth=2, label="DAT °C")
    axes[0].plot(t, [s / 80 for s in sap], color="#38bdf8", linewidth=1.5, label="SAP /80")
    axes[0].set_title("Ops Lab — 4-lane style preview (DAT / SAP)", color="#dbe7f3", fontsize=11)
    axes[0].legend(facecolor="#0f1520", labelcolor="#dbe7f3")

    flow = [2.4 + 0.3 * (i % 10 - 5) / 5 for i in t]
    axes[1].plot(flow, [620 * (f / 2.4) ** 2 for f in flow], color="#2dd4bf", linewidth=2)
    axes[1].scatter([flow[-1]], [620 * (flow[-1] / 2.4) ** 2], color="#fbbf24", s=40, zorder=5)
    axes[1].set_xlabel("Flow (m³/s)", color="#7d93ad")
    axes[1].set_ylabel("Pressure (Pa)", color="#7d93ad")
    axes[1].set_title("Fan curve + live operating point", color="#dbe7f3", fontsize=11)

    fig.savefig(OUT / "dashboard_schematic.png", dpi=144, bbox_inches="tight", facecolor="#0a0e14")
    fig.savefig(OUT / "fan_curve.png", dpi=144, bbox_inches="tight", facecolor="#0a0e14")
    plt.close(fig)


if __name__ == "__main__":
    main()