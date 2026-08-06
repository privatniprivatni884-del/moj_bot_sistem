from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "load_test.py"


@pytest.fixture(scope="module")
def load_test():
    spec = importlib.util.spec_from_file_location("load_test_script", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_percentile_empty(load_test):
    assert load_test.percentile([], 50) == 0.0


def test_percentile_values(load_test):
    values = [1.0, 2.0, 3.0, 4.0]
    assert load_test.percentile(values, 50) == 2.5
    assert load_test.percentile(values, 100) == 4.0
    assert load_test.percentile(values, 0) == 1.0


def test_summarize_computes_metrics(load_test):
    latencies = [10.0, 20.0, 30.0]
    statuses = {200: 2, 429: 1}
    metric = load_test.summarize(latencies, statuses, total_secs=1.0)
    assert metric["requests"] == 3
    assert metric["rps"] == 3.0
    assert metric["status"]["200"] == 2
    assert metric["latency_ms"]["p50"] == 20.0
    assert metric["latency_ms"]["mean"] == 20.0


def test_summarize_zero_duration(load_test):
    metric = load_test.summarize([], {}, total_secs=0.0)
    assert metric["rps"] == 0.0
    assert metric["latency_ms"]["min"] == 0.0


def test_render_markdown_contains_sections(load_test):
    md = load_test.render_markdown(_baseline_data())
    assert "## 1. /api/fallback" in md
    assert "## 2. /api/event" in md
    assert "## 3. Per-bot rate limit" in md
    assert "## 4. Baza" in md
    assert "Izolacija potvrđena: **True**" in md
    assert "Peak aktivnih konekcija (pg_stat_activity): 15" in md


def _baseline_data() -> dict:
    return {
        "run_id": "2026-08-06-baseline",
        "mode": "baseline",
        "git_sha": "abc1234",
        "python": "3.14",
        "seed_secs": 5.0,
        "schemas_created": 1000,
        "peak_connections": 15,
        "fallback": {
            "bots": 1000,
            "reqs_per_bot": 5,
            "concurrency": 200,
            "metric": {
                "requests": 5000,
                "rps": 100.0,
                "status": {"200": 5000},
                "latency_ms": {"min": 1, "mean": 2, "p50": 2, "p90": 3, "p95": 3, "p99": 5, "max": 9},
            },
        },
        "event": {
            "bots": 100,
            "events_per_bot": 1,
            "concurrency": 20,
            "metric": {
                "requests": 100,
                "rps": 50.0,
                "status": {"200": 100},
                "latency_ms": {"min": 1, "mean": 2, "p50": 2, "p90": 3, "p95": 3, "p99": 5, "max": 9},
            },
            "duplicates_sent": 25,
            "duplicates_recognized": 25,
            "rows_in_db": 100,
            "expected_rows": 100,
        },
        "rate_burst": {
            "burst": 80,
            "control": 20,
            "bot_200": 60,
            "bot_429": 20,
            "control_200": 20,
            "control_429": 0,
            "isolation_ok": True,
        },
    }


def test_artifacts_json_roundtrip(load_test, tmp_path):
    load_test._write_artifacts(_baseline_data(), tmp_path)
    written = json.loads((tmp_path / "2026-08-06-baseline.json").read_text())
    assert written["peak_connections"] == 15
    assert (tmp_path / "2026-08-06-baseline.md").exists()
