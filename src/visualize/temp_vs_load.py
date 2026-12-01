from pathlib import Path
import sqlite3
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

#let the path work anywhere
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data/grid_telemetry.db"
OUT_PATH = PROJECT_ROOT / "docs/charts/temp_vs_load.png"

QUERY = """
SELECT
    dt_mst,
    region,
    SUM(actload) AS total_load_mw,
    AVG(temp_celsius) AS temp_celsius,
    MAX(is_anomaly) AS has_anomaly
FROM telemetry_with_baselines
GROUP BY dt_mst, region
"""


def plot_temp_vs_load(db_path: Path = DB_PATH, out_path: Path = OUT_PATH) -> None:
    """Plot regional hourly load vs. temperature, highlighting anomaly hours."""
    #load regional hourly totals from sqlite
    with sqlite3.connect(db_path) as conn:
        df = pd.read_sql_query(QUERY, conn)

    regions = sorted(df["region"].unique())

    #set up 2x3 subplot grid for the 6 regions
    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 3, figsize=(15, 9), sharex=True, sharey=False)
    axes_flat = axes.flatten()

    for idx, region in enumerate(regions):
        ax = axes_flat[idx]
        sub = df[df["region"] == region]
        normal = sub[sub["has_anomaly"] == 0]
        anomalies = sub[sub["has_anomaly"] == 1]

        #plot normal hours first, then overlay anomalies
        ax.scatter(
            normal["temp_celsius"],
            normal["total_load_mw"],
            s=6,
            alpha=0.2,
            color="steelblue",
            label="Normal",
        )
        ax.scatter(
            anomalies["temp_celsius"],
            anomalies["total_load_mw"],
            s=14,
            alpha=0.75,
            color="crimson",
            label="Anomaly (|z| >= 3)",
        )
        ax.set_title(region)

        if idx % 3 == 0:
            ax.set_ylabel("Total Regional Load (MW)")
        if idx >= 3:
            ax.set_xlabel("Temperature (°C)")

    #add single legend and overall title
    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", frameon=True)
    fig.suptitle("Alberta Grid: Temperature vs. Hourly Load by Region (2024–2025)", fontsize=14, y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.94])

    #save chart to disk
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved chart to {out_path}")


if __name__ == "__main__":
    plot_temp_vs_load()
