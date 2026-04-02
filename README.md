# Fault Detection & Equipment Health Monitor

Equipment log parsing and health monitoring system for semiconductor fab tools.

## Features
- Regex-based log parser for SECS/GEM-inspired equipment log formats
- SQLite storage with normalized schema for fault events, alarms, and process data
- MTBF (Mean Time Between Failures) and MTTR computation via SQL aggregation
- Rolling z-score and IQR anomaly detection for early equipment degradation signals
- Per-tool health visualization with anomaly highlighting
- Fault-to-yield correlation framework (APC-style analysis)

## Usage
```bash
pip install -r requirements.txt
python monitor.py
```

## Log Format
```
2025-03-01 08:14:32 TOOL:CVD_01 EVENT:FAULT CODE:E204 MSG:"Chamber pressure OOL"
2025-03-01 08:22:10 TOOL:CVD_01 EVENT:RECOVER CODE:E204 MSG:"Recovered from: Chamber pressure OOL"
2025-03-01 09:05:44 TOOL:CVD_01 EVENT:PROCESS CODE:P000 MSG:"Process complete" PARAM:10.023
```
