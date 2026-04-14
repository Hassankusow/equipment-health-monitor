"""
Fault Detection & Equipment Health Monitor

Parses equipment log files (SECS/GEM-inspired format), stores structured
events in SQLite, computes MTBF/MTTR, and detects early degradation signals
via rolling z-score and IQR anomaly detection.
"""

import re
import sqlite3
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
from pathlib import Path
import random


# ─── Log Format (SECS/GEM-inspired) ──────────────────────────────────────────
#
# Example line:
# 2025-03-01 08:14:32 TOOL:CVD_01 EVENT:FAULT CODE:E204 MSG:"Chamber pressure OOL"
#

LOG_PATTERN = re.compile(
    r"(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+"
    r"TOOL:(?P<tool_id>\w+)\s+"
    r"EVENT:(?P<event_type>FAULT|RECOVER|PM|ALARM|PROCESS)\s+"
    r"CODE:(?P<fault_code>\w+)\s+"
    r'MSG:"(?P<message>[^"]+)"'
    r"(?:\s+PARAM:(?P<param_value>[\d.]+))?"
)


# ─── Log Generation (Simulation) ─────────────────────────────────────────────

def generate_mock_logs(filepath: str, n_events: int = 500):
    """Generate a realistic equipment log file for testing."""
    tools = ["CVD_01", "CVD_02", "ETCH_01", "LITHO_01", "CMP_01"]
    fault_codes = {
        "E204": "Chamber pressure OOL",
        "E301": "RF power unstable",
        "E102": "Gas flow deviation",
        "E450": "Temperature sensor fault",
        "E501": "Wafer transfer timeout",
    }
    pm_codes = {"PM01": "Scheduled preventive maintenance"}

    rng = random.Random(42)
    dt = datetime(2025, 3, 1, 6, 0, 0)
    lines = []

    for _ in range(n_events):
        tool = rng.choice(tools)
        dt += timedelta(minutes=rng.randint(1, 45))

        event_type = rng.choices(
            ["FAULT", "RECOVER", "PM", "ALARM", "PROCESS"],
            weights=[20, 18, 5, 10, 47]
        )[0]

        if event_type in ("FAULT", "ALARM"):
            code, msg = rng.choice(list(fault_codes.items()))
        elif event_type == "PM":
            code, msg = rng.choice(list(pm_codes.items()))
        elif event_type == "RECOVER":
            code, msg = rng.choice(list(fault_codes.items()))
            msg = f"Recovered from: {msg}"
        else:
            code = "P000"
            msg = "Process complete"

        # Attach a simulated sensor parameter value for PROCESS events
        # ~8% of readings are injected anomalies (spikes/drops) to simulate real degradation
        if event_type == "PROCESS":
            if rng.random() < 0.08:
                spike = rng.choice([rng.uniform(12.5, 14.5), rng.uniform(6.0, 8.0)])
                param = f" PARAM:{spike:.3f}"
            else:
                param = f" PARAM:{rng.uniform(9.5, 10.5):.3f}"
        else:
            param = ""
        ts = dt.strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f'{ts} TOOL:{tool} EVENT:{event_type} CODE:{code} MSG:"{msg}"{param}')

    Path(filepath).write_text("\n".join(lines))
    print(f"Generated {len(lines)} log events → {filepath}")


# ─── Parsing ─────────────────────────────────────────────────────────────────

def parse_logs(filepath: str) -> pd.DataFrame:
    """Extract structured records from raw log file using regex."""
    records = []
    with open(filepath) as f:
        for line in f:
            m = LOG_PATTERN.match(line.strip())
            if m:
                rec = m.groupdict()
                rec["timestamp"] = pd.to_datetime(rec["timestamp"])
                rec["param_value"] = (
                    float(rec["param_value"]) if rec["param_value"] else None
                )
                records.append(rec)

    df = pd.DataFrame(records)
    print(f"Parsed {len(df)} records from {filepath}")
    return df


# ─── Database ────────────────────────────────────────────────────────────────

def store_to_db(df: pd.DataFrame, db_path: str = "equipment.db"):
    """Persist parsed log records to SQLite."""
    conn = sqlite3.connect(db_path)
    df_store = df.copy()
    df_store["timestamp"] = df_store["timestamp"].astype(str)
    df_store.to_sql("events", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()
    print(f"Stored {len(df)} records → {db_path}")


# ─── MTBF / MTTR ─────────────────────────────────────────────────────────────

def compute_mtbf_mttr(db_path: str = "equipment.db") -> pd.DataFrame:
    """
    Compute Mean Time Between Failures (MTBF) and Mean Time To Recover (MTTR)
    per tool and fault code using SQL aggregation.
    """
    conn = sqlite3.connect(db_path)
    query = """
        SELECT
            tool_id,
            fault_code,
            COUNT(*) FILTER (WHERE event_type IN ('FAULT','ALARM')) AS fault_count,
            COUNT(*) FILTER (WHERE event_type = 'RECOVER')          AS recover_count,
            COUNT(*) FILTER (WHERE event_type = 'PM')               AS pm_count
        FROM events
        GROUP BY tool_id, fault_code
        ORDER BY fault_count DESC
    """
    result = pd.read_sql(query, conn)
    conn.close()

    # Estimate MTBF: total span / fault count (simplified, per tool)
    conn = sqlite3.connect(db_path)
    span_query = """
        SELECT tool_id,
               (julianday(MAX(timestamp)) - julianday(MIN(timestamp))) * 24 AS span_hours,
               COUNT(*) FILTER (WHERE event_type IN ('FAULT','ALARM')) AS faults
        FROM events
        GROUP BY tool_id
    """
    span = pd.read_sql(span_query, conn)
    conn.close()
    span["MTBF_hours"] = (span["span_hours"] / span["faults"].replace(0, np.nan)).round(2)

    return result.merge(span[["tool_id", "MTBF_hours"]], on="tool_id", how="left")


# ─── Anomaly Detection ────────────────────────────────────────────────────────

def detect_anomalies(df: pd.DataFrame,
                     window: int = 20,
                     z_threshold: float = 2.5,
                     iqr_factor: float = 1.5) -> pd.DataFrame:
    """
    Detect sensor parameter anomalies using rolling z-score and IQR thresholding.
    Operates on PROCESS events with non-null param_value.
    """
    process = df[df["event_type"] == "PROCESS"].dropna(subset=["param_value"]).copy()

    results = []
    for tool_id, grp in process.groupby("tool_id"):
        grp = grp.sort_values("timestamp").reset_index(drop=True)
        vals = grp["param_value"]

        rolling_mean = vals.rolling(window, min_periods=3).mean()
        rolling_std  = vals.rolling(window, min_periods=3).std()
        z_scores = (vals - rolling_mean) / rolling_std.replace(0, np.nan)

        Q1, Q3 = vals.quantile(0.25), vals.quantile(0.75)
        IQR = Q3 - Q1
        iqr_anomaly = (vals < Q1 - iqr_factor * IQR) | (vals > Q3 + iqr_factor * IQR)

        grp["z_score"]     = z_scores.round(3)
        grp["iqr_anomaly"] = iqr_anomaly
        grp["z_anomaly"]   = z_scores.abs() > z_threshold
        grp["anomaly"]     = grp["z_anomaly"] | grp["iqr_anomaly"]
        results.append(grp)

    return pd.concat(results).reset_index(drop=True)


# ─── Visualization ───────────────────────────────────────────────────────────

def plot_tool_health(anomaly_df: pd.DataFrame, tool_id: str, save_path: str = None):
    """Plot parameter time-series with anomalies highlighted for a given tool."""
    tool_df = anomaly_df[anomaly_df["tool_id"] == tool_id].copy()
    if tool_df.empty:
        print(f"No PROCESS data for {tool_id}")
        return

    fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True)

    # Parameter value over time
    ax = axes[0]
    ax.plot(tool_df.index, tool_df["param_value"], color="steelblue",
            linewidth=1, label="Sensor Value")
    anomalies = tool_df[tool_df["anomaly"]]
    ax.scatter(anomalies.index, anomalies["param_value"],
               color="red", zorder=5, s=50, label="Anomaly")
    ax.set_title(f"{tool_id} — Parameter Health Monitor")
    ax.set_ylabel("Param Value")
    ax.legend(fontsize=8)

    # Z-score
    ax2 = axes[1]
    ax2.plot(tool_df.index, tool_df["z_score"], color="purple",
             linewidth=1, label="Rolling Z-score")
    ax2.axhline(2.5,  color="red", linestyle="--", linewidth=0.8, label="±2.5σ threshold")
    ax2.axhline(-2.5, color="red", linestyle="--", linewidth=0.8)
    ax2.axhline(0, color="gray", linestyle=":", linewidth=0.6)
    ax2.set_ylabel("Z-score")
    ax2.set_xlabel("Event Index")
    ax2.legend(fontsize=8)

    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150)
    plt.show()


# ─── Demo ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    LOG_FILE = "equipment_logs.txt"
    DB_FILE  = "equipment.db"

    # 1. Generate mock logs
    generate_mock_logs(LOG_FILE, n_events=600)

    # 2. Parse
    df = parse_logs(LOG_FILE)

    # 3. Store to SQLite
    store_to_db(df, DB_FILE)

    # 4. MTBF / MTTR
    print("\n=== MTBF / Fault Summary ===")
    mtbf_df = compute_mtbf_mttr(DB_FILE)
    print(mtbf_df.to_string(index=False))

    # 5. Anomaly detection
    anomaly_df = detect_anomalies(df)
    n_anomalies = anomaly_df["anomaly"].sum()
    print(f"\nAnomalies detected across all tools: {int(n_anomalies)}")

    # 6. Plot one tool
    plot_tool_health(anomaly_df, "CVD_01", save_path="cvd01_health.png")
