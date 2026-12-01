from pathlib import Path
import sqlite3
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

#let the path work anywhere
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data/grid_telemetry.db"
OUT_DIR = PROJECT_ROOT / "docs/charts"


def plot_anomaly_heatmap(conn: sqlite3.Connection, out_dir: Path) -> None:
    """Plot a heatmap of flagged anomaly counts by region and hour of day."""
    query = """
    SELECT region, hour_of_day, COUNT(*) AS anomaly_count
    FROM grid_anomalies
    GROUP BY region, hour_of_day
    """
    df = pd.read_sql_query(query, conn)
    pivot = df.pivot(index="region", columns="hour_of_day", values="anomaly_count").fillna(0)
    pivot = pivot.reindex(columns=range(24), fill_value=0)

    sns.set_theme(style="whitegrid")
    fig, ax = plt.subplots(figsize=(14, 5))
    sns.heatmap(pivot, cmap="YlOrRd", linewidths=0.3, ax=ax, cbar_kws={"label": "Anomaly Count"})
    ax.set_title("Grid Anomalies by Region and Hour of Day (2024–2025)")
    ax.set_xlabel("Hour of Day (MST)")
    ax.set_ylabel("Region")

    out_path = out_dir / "anomaly_heatmap.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved chart to {out_path}")


def plot_daily_load_curve(conn: sqlite3.Connection, out_dir: Path) -> None:
    """Plot average 24-hour regional load curves comparing weekday vs. weekend."""
    query = """
    WITH regional_hourly AS (
        SELECT
            dt_mst,
            region,
            day_type,
            hour_of_day,
            SUM(actload) AS regional_load_mw
        FROM telemetry_with_baselines
        GROUP BY dt_mst, region, day_type, hour_of_day
    )
    SELECT
        region,
        day_type,
        hour_of_day,
        AVG(regional_load_mw) AS avg_load_mw
    FROM regional_hourly
    GROUP BY region, day_type, hour_of_day
    ORDER BY region, day_type, hour_of_day
    """
    df = pd.read_sql_query(query, conn)
    regions = sorted(df["region"].unique())

    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 3, figsize=(15, 8), sharex=True, sharey=False)
    axes_flat = axes.flatten()

    for idx, region in enumerate(regions):
        ax = axes_flat[idx]
        sub = df[df["region"] == region]
        for day_type, color in [("WEEKDAY", "steelblue"), ("WEEKEND", "darkorange")]:
            part = sub[sub["day_type"] == day_type]
            ax.plot(part["hour_of_day"], part["avg_load_mw"], marker="o", markersize=3, linewidth=2, color=color, label=day_type)

        ax.set_title(region)
        ax.set_xticks(range(0, 24, 3))
        if idx % 3 == 0:
            ax.set_ylabel("Average Load (MW)")
        if idx >= 3:
            ax.set_xlabel("Hour of Day (MST)")

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", frameon=True)
    fig.suptitle("Average 24-Hour Regional Load: Weekday vs. Weekend (2024–2025)", fontsize=14, y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.94])

    out_path = out_dir / "daily_load_curve.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved chart to {out_path}")


def plot_top_anomaly_timeline(conn: sqlite3.Connection, out_dir: Path) -> None:
    """Plot a +-3 day window around the highest-|z| anomaly against its 3-sigma baseline band."""
    top_row = conn.execute(
        "SELECT planning_area, region, dt_mst, z_score FROM grid_anomalies ORDER BY ABS(z_score) DESC LIMIT 1"
    ).fetchone()
    planning_area, region, peak_dt, peak_z = top_row

    query = """
    SELECT
        dt_mst,
        actload,
        baseline_mean,
        baseline_std,
        is_anomaly
    FROM telemetry_with_baselines
    WHERE planning_area = ?
      AND dt_mst BETWEEN datetime(?, '-3 days') AND datetime(?, '+3 days')
    ORDER BY dt_mst
    """
    df = pd.read_sql_query(query, conn, params=(planning_area, peak_dt, peak_dt))
    df["dt_mst"] = pd.to_datetime(df["dt_mst"])
    upper = df["baseline_mean"] + 3.0 * df["baseline_std"]
    lower = (df["baseline_mean"] - 3.0 * df["baseline_std"]).clip(lower=0.0)
    anomalies = df[df["is_anomaly"] == 1]

    sns.set_theme(style="whitegrid")
    fig, ax = plt.subplots(figsize=(14, 5))
    ax.fill_between(df["dt_mst"], lower, upper, color="steelblue", alpha=0.18, label="Baseline ± 3σ")
    ax.plot(df["dt_mst"], df["baseline_mean"], linestyle="--", color="steelblue", linewidth=1.5, label="Baseline Mean")
    ax.plot(df["dt_mst"], df["actload"], color="black", linewidth=1.6, label="Actual Load (MW)")
    ax.scatter(anomalies["dt_mst"], anomalies["actload"], color="crimson", s=35, zorder=5, label="Anomaly (|z| >= 3)")

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    fig.autofmt_xdate()
    ax.set_title(f"Top Anomaly Window: {region} Area {planning_area} (Peak z={peak_z:.1f} at {peak_dt})")
    ax.set_xlabel("Date (MST)")
    ax.set_ylabel("Actual Load (MW)")
    ax.legend(loc="upper right", frameon=True)

    out_path = out_dir / "top_anomaly_timeline.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved chart to {out_path}")


def plot_anomaly_breakdown(conn: sqlite3.Connection, out_dir: Path) -> None:
    """Plot stacked bar chart of anomaly counts by region, direction, and weather context."""
    query = """
    SELECT
        region,
        anomaly_direction || ' / ' || weather_context AS category,
        COUNT(*) AS count
    FROM grid_anomalies
    GROUP BY region, category
    """
    df = pd.read_sql_query(query, conn)
    pivot = df.pivot(index="region", columns="category", values="count").fillna(0)

    sns.set_theme(style="whitegrid")
    fig, ax = plt.subplots(figsize=(12, 6))
    pivot.plot(kind="bar", stacked=True, ax=ax, colormap="tab10")
    ax.set_title("Grid Anomalies by Region, Direction, and Weather Context (2024–2025)")
    ax.set_xlabel("Region")
    ax.set_ylabel("Anomaly Count")
    ax.tick_params(axis="x", rotation=0)
    ax.legend(title="Category", bbox_to_anchor=(1.02, 1), loc="upper left", frameon=True)

    out_path = out_dir / "anomaly_breakdown.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved chart to {out_path}")


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        plot_anomaly_heatmap(conn, OUT_DIR)
        plot_daily_load_curve(conn, OUT_DIR)
        plot_top_anomaly_timeline(conn, OUT_DIR)
        plot_anomaly_breakdown(conn, OUT_DIR)
