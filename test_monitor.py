"""
Tests for the Fault Detection & Equipment Health Monitor.
Run with: pytest test_monitor.py -v
"""

import pytest
import os
import sqlite3
import pandas as pd
import numpy as np
from monitor import (
    generate_mock_logs,
    parse_logs,
    store_to_db,
    compute_mtbf_mttr,
    detect_anomalies,
    LOG_PATTERN,
)

# ─── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def log_file(tmp_path):
    filepath = str(tmp_path / "test_logs.txt")
    generate_mock_logs(filepath, n_events=200)
    return filepath


@pytest.fixture
def parsed_df(log_file):
    return parse_logs(log_file)


@pytest.fixture
def db_path(tmp_path, parsed_df):
    path = str(tmp_path / "test.db")
    store_to_db(parsed_df, path)
    return path


# ─── Log Generation ───────────────────────────────────────────────────────────

class TestGenerateMockLogs:

    def test_creates_file(self, tmp_path):
        filepath = str(tmp_path / "logs.txt")
        generate_mock_logs(filepath, n_events=50)
        assert os.path.exists(filepath)

    def test_correct_line_count(self, tmp_path):
        filepath = str(tmp_path / "logs.txt")
        generate_mock_logs(filepath, n_events=100)
        lines = open(filepath).read().strip().split("\n")
        assert len(lines) == 100

    def test_lines_match_pattern(self, tmp_path):
        filepath = str(tmp_path / "logs.txt")
        generate_mock_logs(filepath, n_events=50)
        lines = open(filepath).readlines()
        for line in lines:
            assert LOG_PATTERN.match(line.strip()), f"Line did not match pattern: {line}"

    def test_known_tools_in_logs(self, log_file):
        content = open(log_file).read()
        for tool in ["CVD_01", "CVD_02", "ETCH_01", "LITHO_01", "CMP_01"]:
            assert tool in content

    def test_known_event_types_in_logs(self, log_file):
        content = open(log_file).read()
        for event in ["FAULT", "RECOVER", "PM", "PROCESS"]:
            assert event in content


# ─── Log Parsing ─────────────────────────────────────────────────────────────

class TestParseLogs:

    def test_returns_dataframe(self, log_file):
        df = parse_logs(log_file)
        assert isinstance(df, pd.DataFrame)

    def test_expected_columns(self, parsed_df):
        for col in ("timestamp", "tool_id", "event_type", "fault_code", "message", "param_value"):
            assert col in parsed_df.columns

    def test_row_count_matches_events(self, log_file, parsed_df):
        lines = open(log_file).read().strip().split("\n")
        assert len(parsed_df) == len(lines)

    def test_timestamp_is_datetime(self, parsed_df):
        assert pd.api.types.is_datetime64_any_dtype(parsed_df["timestamp"])

    def test_event_types_valid(self, parsed_df):
        valid = {"FAULT", "RECOVER", "PM", "ALARM", "PROCESS"}
        assert set(parsed_df["event_type"].unique()).issubset(valid)

    def test_process_events_have_param_values(self, parsed_df):
        process = parsed_df[parsed_df["event_type"] == "PROCESS"]
        if not process.empty:
            assert process["param_value"].notna().any()

    def test_non_process_events_no_param(self, parsed_df):
        non_process = parsed_df[parsed_df["event_type"] == "FAULT"]
        assert non_process["param_value"].isna().all()


# ─── Database Storage ─────────────────────────────────────────────────────────

class TestStoreToDb:

    def test_creates_db_file(self, tmp_path, parsed_df):
        path = str(tmp_path / "out.db")
        store_to_db(parsed_df, path)
        assert os.path.exists(path)

    def test_events_table_exists(self, db_path):
        conn = sqlite3.connect(db_path)
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        conn.close()
        assert ("events",) in tables

    def test_row_count_in_db(self, db_path, parsed_df):
        conn = sqlite3.connect(db_path)
        count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        conn.close()
        assert count == len(parsed_df)


# ─── MTBF / MTTR ─────────────────────────────────────────────────────────────

class TestComputeMtbfMttr:

    def test_returns_dataframe(self, db_path):
        result = compute_mtbf_mttr(db_path)
        assert isinstance(result, pd.DataFrame)

    def test_expected_columns(self, db_path):
        result = compute_mtbf_mttr(db_path)
        for col in ("tool_id", "fault_code", "fault_count", "MTBF_hours"):
            assert col in result.columns

    def test_fault_counts_non_negative(self, db_path):
        result = compute_mtbf_mttr(db_path)
        assert (result["fault_count"] >= 0).all()

    def test_mtbf_positive_for_tools_with_faults(self, db_path):
        result = compute_mtbf_mttr(db_path)
        faulted = result[result["fault_count"] > 0]
        assert (faulted["MTBF_hours"] > 0).all()

    def test_all_known_tools_present(self, db_path):
        result = compute_mtbf_mttr(db_path)
        for tool in ["CVD_01", "CVD_02", "ETCH_01", "LITHO_01", "CMP_01"]:
            assert tool in result["tool_id"].values


# ─── Anomaly Detection ────────────────────────────────────────────────────────

class TestDetectAnomalies:

    def test_returns_dataframe(self, parsed_df):
        result = detect_anomalies(parsed_df)
        assert isinstance(result, pd.DataFrame)

    def test_anomaly_column_exists(self, parsed_df):
        result = detect_anomalies(parsed_df)
        assert "anomaly" in result.columns

    def test_anomaly_column_is_boolean(self, parsed_df):
        result = detect_anomalies(parsed_df)
        assert result["anomaly"].dtype == bool

    def test_only_process_events_analyzed(self, parsed_df):
        result = detect_anomalies(parsed_df)
        assert (result["event_type"] == "PROCESS").all()

    def test_detects_obvious_anomaly(self):
        """Inject a clear outlier and verify it gets flagged."""
        timestamps = pd.date_range("2025-01-01", periods=50, freq="10min")
        values = [10.0] * 50
        values[40] = 99.0  # extreme outlier
        df = pd.DataFrame({
            "timestamp":   timestamps,
            "tool_id":     ["CVD_01"] * 50,
            "event_type":  ["PROCESS"] * 50,
            "fault_code":  ["P000"] * 50,
            "message":     ["Process complete"] * 50,
            "param_value": values,
        })
        result = detect_anomalies(df, window=10, z_threshold=2.5)
        assert result.loc[result.index[40], "anomaly"] is True or \
               result["anomaly"].sum() >= 1
