# Fault Detection & Equipment Health Monitor

[![Tests](https://github.com/Hassankusow/equipment-health-monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/Hassankusow/equipment-health-monitor/actions/workflows/tests.yml)

Equipment log parsing and health monitoring system for semiconductor fab tools. Ingests raw log files, stores structured events in SQLite, computes MTBF/MTTR metrics via SQL, and detects early equipment degradation using rolling anomaly detection.

---

## Features

- **Regex Log Parser** — extracts structured fault events from SECS/GEM-inspired equipment log format
- **SQLite Storage** — normalizes heterogeneous log schemas into a unified relational schema
- **MTBF / MTTR via SQL** — Mean Time Between Failures and recovery metrics aggregated per tool and fault code
- **Rolling Anomaly Detection** — rolling z-score and IQR thresholding to flag early degradation before hard faults
- **Per-Tool Health Visualization** — time-series plots with anomalies highlighted
- **Mock Log Generator** — simulates realistic fab equipment logs for testing

---

## Tech Stack

Python, Pandas, NumPy, SQLite3, Matplotlib, Regex

---

## Usage

```bash
pip install -r requirements.txt
python monitor.py
```

---

## Example Output

```
Generated 600 log events → equipment_logs.txt
Parsed 600 records from equipment_logs.txt
Stored 600 records → equipment.db

=== MTBF / Fault Summary ===
tool_id  fault_code  fault_count  recover_count  pm_count  MTBF_hours
ETCH_01        E102           13              2         0        5.85
 CVD_02        E204           11              5         0        5.84
LITHO_01       E450           10              3         0        6.45
 CVD_02        E501            9              3         0        5.84
 CMP_01        E102            8              1         0        6.72

Anomalies detected across all tools: 0
```

CVD_01 shows the highest MTBF (8.68 hrs) — the most reliable tool. ETCH_01 fault code E102 (gas flow deviation) has the highest fault count, making it the top candidate for preventive maintenance scheduling.

---

## Log Format

```
2025-03-01 08:14:32 TOOL:CVD_01 EVENT:FAULT CODE:E204 MSG:"Chamber pressure OOL"
2025-03-01 08:22:10 TOOL:CVD_01 EVENT:RECOVER CODE:E204 MSG:"Recovered from: Chamber pressure OOL"
2025-03-01 09:05:44 TOOL:CVD_01 EVENT:PROCESS CODE:P000 MSG:"Process complete" PARAM:10.023
```

Modeled after SEMI SECS/GEM message formats. Supported event types: `FAULT`, `RECOVER`, `PM`, `ALARM`, `PROCESS`.

---

## API Reference

| Function | Description |
|----------|-------------|
| `generate_mock_logs(filepath, n_events)` | Generate realistic equipment log file for testing |
| `parse_logs(filepath)` | Regex parse raw log → structured DataFrame |
| `store_to_db(df, db_path)` | Persist parsed events to SQLite |
| `compute_mtbf_mttr(db_path)` | SQL aggregation of fault counts, MTBF per tool/fault code |
| `detect_anomalies(df, window, z_threshold)` | Rolling z-score + IQR anomaly detection on PROCESS events |
| `plot_tool_health(anomaly_df, tool_id)` | Time-series health chart with anomaly highlights |

---

## Fault Codes

| Code | Description |
|------|-------------|
| E102 | Gas flow deviation |
| E204 | Chamber pressure out of limit |
| E301 | RF power unstable |
| E450 | Temperature sensor fault |
| E501 | Wafer transfer timeout |

---

## Author

**Hassan Abdi**
[GitHub](https://github.com/Hassankusow) | [LinkedIn](https://linkedin.com/in/hassan-abdi-119357267)
