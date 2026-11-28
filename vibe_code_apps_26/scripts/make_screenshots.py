"""Generate README screenshots from the committed lab bundle (no browser)."""

from __future__ import annotations

from pathlib import Path

from vibe26.export_lab import load_lab_bundle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"


def _try_matplotlib(bundle: dict) -> None:
    import matplotlib.pyplot as plt

    OUT.mkdir(parents=True, exist_ok=True)
    fan = bundle["curves"]["fans"][0]
    xs = [p["flow_m3s"] for p in fan["flow_vs_pressure"]]
    ys = [p["pressure_pa"] for p in fan["flow_vs_pressure"]]
    fig, ax = plt.subplots(figsize=(6, 3.2), facecolor="#1a222c")
    ax.set_facecolor("#1a222c")
    ax.plot(xs, ys, color="#2dd4bf", linewidth=2)
    ax.set_xlabel("Flow (m³/s)", color="#e8eef4")
    ax.set_ylabel("Pressure (Pa)", color="#e8eef4")
    ax.set_title("Supply fan — design curve", color="#e8eef4")
    ax.tick_params(colors="#8b9aab")
    fig.savefig(OUT / "fan_curve.png", dpi=144, bbox_inches="tight")
    plt.close(fig)

    ts = bundle["timeseries"]
    dat = next(s for s in ts["series"] if s["role"] == "ahu_discharge_air_temp")
    fig2, ax2 = plt.subplots(figsize=(6, 3.2), facecolor="#1a222c")
    ax2.set_facecolor("#1a222c")
    ax2.plot(dat["values"][:48], color="#f59e0b", linewidth=1.5)
    ax2.set_title("Representative week — AHU DAT (first 48 h)", color="#e8eef4")
    ax2.set_ylabel("°C", color="#e8eef4")
    ax2.tick_params(colors="#8b9aab")
    fig2.savefig(OUT / "dashboard_schematic.png", dpi=144, bbox_inches="tight")
    plt.close(fig2)


def main() -> None:
    bundle = load_lab_bundle(ROOT / "fixtures" / "lab_bundle.json")
    try:
        _try_matplotlib(bundle)
    except ImportError:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "fan_curve.png").write_bytes(b"")
        (OUT / "dashboard_schematic.png").write_bytes(b"")


if __name__ == "__main__":
    main()