<div align="center">

# Alberta Grid Telemetry & Anomaly Detection Pipeline

**An end-to-end Python and SQLite ELT pipeline that correlates two years of hourly Alberta electricity demand with regional weather data to detect statistically significant grid load anomalies.**

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-ELT%20Warehouse-003B57?style=flat-square&logo=sqlite&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-Data%20Ingestion-150458?style=flat-square&logo=pandas&logoColor=white)
![Matplotlib & Seaborn](https://img.shields.io/badge/Matplotlib%20%26%20Seaborn-Visualization-11557C?style=flat-square)
![Data Scope](https://img.shields.io/badge/Telemetry-2024--2025%20(736k%20rows)-2E7D32?style=flat-square)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](LICENSE)

[Overview](#overview) ·
[Architecture](#architecture) ·
[Key Findings](#key-findings) ·
[Methodology](#methodology) ·
[Quickstart](#quickstart) ·
[Project Structure](#project-structure) ·
[Roadmap](#roadmap)

<br>

<img src="docs/charts/temp_vs_load.png" alt="Alberta Grid Temperature vs. Hourly Load by Region (2024-2025)" width="900">

*Thermal load sensitivity across all six AESO regions (`2024–2025`): urban corridors (Calgary, Edmonton) exhibit sharp U-shaped heating and cooling curves, while `|z| ≥ 3.0` anomalies (red) cluster during non-weather industrial events and regional temperature extremes.*

</div>

---

## Overview

Electrical grids operate under tight supply-demand balance where sudden load spikes, industrial outages, or metering faults can signal operational risk. This project implements a reproducible local **ELT pipeline** in Python and SQLite that ingests **736,848 hourly load records** from the Alberta Electric System Operator (AESO), fetches **70,176 hourly temperature observations** from Environment and Climate Change Canada, joins them at standard-time alignment, and computes context-aware `z`-scores in SQL to surface abnormal demand across **42 planning areas**.

### At-a-Glance Metrics

| Metric | Value | Scope / Notes |
| :--- | :--- | :--- |
| **Time Horizon** | `2024-01-01` to `2025-12-31` | Hourly granularity in Mountain Standard Time (`dt_mst`) |
| **Grid Telemetry Rows** | `736,848` | `6` AESO regions across `42` planning areas |
| **Weather Observations** | `70,176` | `4` Environment Canada climate hubs (`0` null joins) |
| **Flagged Anomalies (`\|z\| ≥ 3.0`)** | `3,893` (`0.53%`) | `2,674` drops (`DROP`) · `1,219` spikes (`SPIKE`) |
| **Extreme Weather Anomalies** | `262` (`6.73%` of flagged) | `152` extreme cold (`≤ -25 °C`) · `110` extreme heat (`≥ 30 °C`) |

---

## Architecture

The pipeline follows a layered **Extract → Load → Transform → Score → Visualize** architecture backed by a single SQLite analytical store (`data/grid_telemetry.db`):

```mermaid
flowchart LR
    subgraph Sources["External Data Sources"]
        A["AESO Planning Area Load ZIPs (2024-2025)"]
        B["Environment Canada Bulk Weather API (4 Climate IDs)"]
    end

    subgraph Ingest["Python Ingestion Layer"]
        C["extract_aeso.py (clean, normalize dt_mst)"]
        D["extract_weather.py (download CSVs, ffill/bfill temp)"]
        P["pipeline.py (orchestrator)"]
    end

    subgraph Warehouse["SQLite Analytical Store (data/grid_telemetry.db)"]
        E[("raw_aeso_load (736,848 rows)")]
        F[("raw_weather (70,176 rows)")]
        G["transform.sql -> clean_grid_telemetry (736,848 rows)"]
        H["anomalies.sql -> telemetry_with_baselines (736,848 rows)"]
        I[("grid_anomalies (3,893 rows)")]
    end

    subgraph Viz["Reporting Layer"]
        J["temp_vs_load.py & generate_charts.py"]
        K["docs/charts/*.png (5 analytical charts)"]
    end

    A --> C --> P --> E
    B --> D --> P --> F
    E --> G
    F --> G
    G --> H --> I
    H --> J --> K
    I --> J
```

### SQLite Data Model

| Table | Layer | Grain | Row Count | Purpose |
| :--- | :--- | :--- | ---: | :--- |
| `raw_aeso_load` | Raw | `(dt_mst, planning_area)` | `736,848` | Normalized AESO hourly `load`, `sysgen`, and `actload` |
| `raw_weather` | Raw | `(dt_lst, station_name)` | `70,176` | Hourly air temperature (`temp_celsius`) across 4 climate hubs |
| `clean_grid_telemetry` | Integrated | `(dt_mst, planning_area)` | `736,848` | AESO telemetry enriched with regional hub weather (`100%` match rate) |
| `telemetry_with_baselines` | Analytical | `(dt_mst, planning_area)` | `736,848` | Segmented baselines, `z_score`, `is_anomaly`, `anomaly_direction`, `weather_context` |
| `grid_anomalies` | Mart | `(dt_mst, planning_area)` | `3,893` | Filtered `\|z_score\| >= 3.0` events ranked by `ABS(z_score) DESC` |

> See [docs/variable_meaning.md](docs/variable_meaning.md) for domain definitions of AESO grid metrics (`ActLoad`, `Load`, `SysGen`, `BTFGen`, `CSDGen`) and meteorological variables.

---

## Key Findings

### 1. Urban Diurnal Cycles vs. Flat Industrial Baseload

![Average 24-Hour Regional Load: Weekday vs. Weekend](docs/charts/daily_load_curve.png)

- **Commercial & residential cities follow classic weekday ramps:** Calgary (`1,232 MW` avg, `1,998 MW` peak) and Edmonton (`1,624 MW` avg, `2,476 MW` peak) climb sharply from `06:00` to `17:00 MST` and drop cleanly on weekends.
- **Northeast runs as a 24/7 industrial baseload:** Averaging `3,124 MW` (`3,653 MW` peak) with virtually no weekday/weekend separation (`~3,100–3,150 MW` across all hours), reflecting continuous oil-sands and behind-the-fence industrial demand captured by `ActLoad`.

### 2. Precision `±3σ` Envelopes Catch Isolated Sub-Grid Spikes

![Top Anomaly Window: Central Area 34](docs/charts/top_anomaly_timeline.png)

- **Highest-severity event (`z = 6.7`):** On `2025-07-29 19:00 MST`, Central Planning Area `34` surged to `14.1 MW` against a segmented baseline mean of `1.2 MW` before dropping to near zero over the subsequent hours—an abrupt excursion clearly isolated from the surrounding normal band.
- **Sub-hourly context matters:** Because baselines are computed per `(planning_area, month_num, day_type, hour_of_day)`, small rural planning areas do not get masked by provincial aggregates.

### 3. Most Grid Anomalies Are Operational, Not Weather-Driven

![Grid Anomalies by Region, Direction, and Weather Context](docs/charts/anomaly_breakdown.png)

- **`93.3%` (`3,631 / 3,893`) occur under `NORMAL_WEATHER`:** Most `3σ` deviations—particularly drops (`2,674` drops vs. `1,219` spikes overall)—point to industrial turnarounds, line switching, or metering artifacts rather than ambient temperature shocks (for example, Northwest Area `22` recorded negative `ActLoad` down to `-243.5 MW` on `2025-01-16`, `z = -6.69`).
- **Extreme weather leaves distinct regional signatures:** Extreme heat anomalies (`≥ 30 °C`, `110` total) concentrate in the **South** region (where hub temperatures reached `37.4 °C`), while extreme cold anomalies (`≤ -25 °C`, `152` total) appear mainly in **Central** and **Northwest** (`-43.5 °C` and `-45.7 °C` lows).

<details>
<summary><strong>Additional Visual: Anomaly Count Heatmap by Region and Hour of Day</strong></summary>

<br>

![Grid Anomalies by Region and Hour of Day](docs/charts/anomaly_heatmap.png)

- **Why South, Central, and Northwest dominate raw anomaly counts:** South (`1,270` anomalies across `12` planning areas, `0.60%` rate), Central (`1,199` across `13` areas, `0.53%`), and Northwest (`959` across `9` areas, `0.61%`) contain roughly `3–6×` as many planning areas as Edmonton (`140` across `3` areas, `0.27%`), Calgary (`133` across `2` areas, `0.38%`), and Northeast (`192` across `3` areas, `0.36%`).

</details>

---

## Methodology

### Segmented Baseline & Z-Score Scoring ([`src/anomalies.sql`](src/anomalies.sql))

Rather than flagging absolute provincial peaks, [`src/anomalies.sql`](src/anomalies.sql) evaluates each planning area against its own expected seasonal and calendar profile:

1. **Temporal Segmentation:** Every row in `clean_grid_telemetry` is bucketed by `(planning_area, month_num, day_type, hour_of_day)`, where `day_type` splits `WEEKEND` (`strftime('%w') IN ('0', '6')`) from `WEEKDAY`.
2. **Baseline Statistics:** Within each segment, SQLite computes `baseline_mean` and population standard deviation (`baseline_std`) over `actload`.
3. **Anomaly Classification:**
   - `z_score = (actload - baseline_mean) / baseline_std` (defaulting to `0.0` when `baseline_std = 0`)
   - `is_anomaly = 1` when `|z_score| >= 3.0` (`SPIKE` for `z >= 3.0`, `DROP` for `z <= -3.0`)
   - `weather_context` tags `EXTREME_COLD` (`temp_celsius <= -25.0`), `EXTREME_HEAT` (`temp_celsius >= 30.0`), or `NORMAL_WEATHER`

### Region-to-Weather Station Mapping ([`src/transform.sql`](src/transform.sql))

| AESO Region | Planning Areas | Assigned Weather Hub | Climate ID |
| :--- | :---: | :--- | :---: |
| `Calgary` | `2` | `CALGARY INTL A` | `3031092` |
| `Edmonton` | `3` | `EDMONTON INTL A` | `3012216` |
| `Northeast` | `3` | `EDMONTON INTL A` | `3012216` |
| `Northwest` | `9` | `EDMONTON INTL A` | `3012216` |
| `Central` | `13` | `RED DEER REGIONAL A` | `3025484` |
| `South` | `12` | `MEDICINE HAT RCS` | `3034485` |

### Engineering Decisions & Trade-offs

- **SQLite-native standard deviation:** Because SQLite lacks a built-in `STDDEV()` aggregate, `baseline_std` uses `SQRT(MAX(0.0, AVG(actload * actload) - AVG(actload) * AVG(actload)))`. The `MAX(0.0, ...)` guard prevents domain errors when floating-point rounding produces tiny negative variances on flat series.
- **Standard-time join alignment (`dt_mst` ↔ `dt_lst`):** Both AESO `DT_MST` and Environment Canada `Date/Time (LST)` stay in fixed standard time year-round, avoiding spring-forward gaps and fall-back duplicate timestamps during the SQL join.
- **Resilient weather ingestion & 100% join coverage:** `download_weather` skips cached monthly CSVs, sleeps `0.3s` between requests, and rejects HTML error payloads, while `extract_weather` applies `ffill().bfill()` on isolated missing temperature readings—producing `0` unmatched rows across all `736,848` telemetry records.
- **Modeling `ActLoad` instead of `Load`:** `ActLoad` (`BTFGen + Load`) captures both public transmission grid draw and behind-the-fence industrial generation, which is critical in industrial regions like Northeast Alberta.

---

## Quickstart

### Prerequisites

- **Python 3.12+**
- **Git**

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/reganvannguyen/grid-telemetry-pipeline.git
cd grid-telemetry-pipeline

python -m venv .venv
source .venv/bin/activate
pip install -r src/requirements.txt
```

### 2. Prepare Input Data

Raw datasets and the generated SQLite database are excluded via [`.gitignore`](.gitignore):

1. Download the 2024 and 2025 **Planning Area Load - Hourly** ZIP archives from AESO Market & System Reporting (`Planning-Area-Load-Hourly-2024.zip` and `Planning-Area-Load-Hourly-2025.zip`) and place them in `data/raw/aeso/`.
2. Weather CSVs do **not** need manual downloading—the pipeline automatically fetches the 96 monthly CSVs (`4 stations × 24 months`) from Environment Canada into `data/raw/weather/` on first run.

### 3. Run the ELT Pipeline & Generate Charts

```bash
# Run ingest -> transform -> anomaly detection (builds data/grid_telemetry.db)
python src/requests/downloads/pipeline.py

# Regenerate all 5 charts in docs/charts/
python src/visualize/temp_vs_load.py
python src/visualize/generate_charts.py
```

---

## Project Structure

```text
grid-telemetry-pipeline/
├── data/                                # Gitignored local raw files & SQLite DB
│   ├── grid_telemetry.db                # Generated SQLite warehouse (5 tables)
│   └── raw/
│       ├── aeso/                        # AESO hourly load ZIPs & unzipped CSVs
│       └── weather/                     # 96 Environment Canada monthly CSVs
├── docs/
│   ├── charts/                          # Generated PNG visualizations
│   │   ├── anomaly_breakdown.png
│   │   ├── anomaly_heatmap.png
│   │   ├── daily_load_curve.png
│   │   ├── temp_vs_load.png
│   │   └── top_anomaly_timeline.png
│   └── variable_meaning.md              # AESO & weather metric definitions
├── src/
│   ├── ingest/
│   │   ├── extract_aeso.py              # AESO CSV parser & timestamp normalizer
│   │   └── extract_weather.py           # Environment Canada downloader & cleaner
│   ├── requests/
│   │   └── downloads/
│   │       └── pipeline.py              # End-to-end ELT orchestrator
│   ├── visualize/
│   │   ├── generate_charts.py           # Heatmap, load curve, timeline, breakdown
│   │   └── temp_vs_load.py              # Regional temperature vs. load scatter plot
│   ├── anomalies.sql                    # Segmented baseline & |z| >= 3.0 detection
│   ├── requirements.txt                 # Python dependencies
│   └── transform.sql                    # Region-to-hub mapping & weather join
├── .gitignore
├── LICENSE
└── README.md
```

---

## Roadmap

- [ ] **Automated AESO Ingestion:** Replace manual AESO ZIP placement with scripted retrieval and incremental watermarking.
- [ ] **Weather-Adjusted Residual Modeling:** Fit piecewise thermal regression models per planning area so extreme temperature load shifts are separated from true equipment/outage anomalies.
- [ ] **Automated Data Quality Tests:** Add `pytest` assertions for schema contracts, monotonic timestamps, and non-null join coverage.
- [ ] **Warehouse Migration:** Port [`src/transform.sql`](src/transform.sql) and [`src/anomalies.sql`](src/anomalies.sql) to **dbt + DuckDB/PostgreSQL** with incremental models and CI checks.
- [ ] **Interactive Exploration:** Build a lightweight Streamlit or Evidence dashboard for drilling into individual planning area anomalies.

---

## Data Sources & License

- **Grid Load Telemetry:** [Alberta Electric System Operator (AESO)](https://www.aeso.ca/) — Hourly Planning Area Load (`2024–2025`).
- **Historical Weather:** [Environment and Climate Change Canada (ECCC)](https://climate.weather.gc.ca/) — Historical Climate Data Bulk CSV Service (`Stations 3031092, 3012216, 3025484, 3034485`).
- **License:** Released under the [MIT License](LICENSE).
