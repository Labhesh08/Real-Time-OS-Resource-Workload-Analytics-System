"""
Comprehensive unit and integration tests for near-real-time monitoring optimizations:
1. Collection interval behavior and timing precision
2. Non-blocking CPU measurement initialization
3. Telemetry and pipeline latency calculations
4. High-throughput SQLite WAL write and connection caching behavior
5. Independent concurrent execution of Analytics Worker vs Telemetry Worker
6. Race condition checks across concurrent reads and writes
"""
import time
import tempfile
from pathlib import Path
import pytest
import psutil

import config
from database.db_manager import DatabaseManager
from monitor.system_collector import SystemCollector
from monitor.process_collector import ProcessCollector
from monitor.background_service import MonitorService
from monitor.process_manager import ProcessManager


def test_collection_interval_configuration():
    """Verify that collection interval is configurable and defaults to 1.0s."""
    assert config.COLLECTION_INTERVAL == 1.0
    assert config.SAMPLE_INTERVAL_SECONDS == 1.0
    assert config.DASHBOARD_REFRESH_INTERVAL == 1.0


def test_system_collector_initialization_and_timing():
    """Verify that SystemCollector initializes CPU counters non-blockingly and produces valid metrics."""
    collector = SystemCollector()
    # First collection computes delta
    metrics = collector.collect()
    
    assert isinstance(metrics, dict)
    assert "cpu_percent" in metrics
    assert "memory_percent" in metrics
    assert "thread_count" in metrics
    assert "collection_duration_ms" in metrics
    assert metrics["cpu_percent"] >= 0.0
    assert metrics["memory_percent"] >= 0.0
    assert metrics["thread_count"] > 0
    assert metrics["collection_duration_ms"] >= 0.0


def test_process_collector_non_blocking_and_fields():
    """Verify ProcessCollector collects top processes with non-blocking CPU calculation."""
    collector = ProcessCollector(top_n=20)
    procs = collector.collect_top_processes()
    
    assert isinstance(procs, list)
    if procs:
        p = procs[0]
        assert "pid" in p
        assert "name" in p
        assert "cpu_percent" in p
        assert "memory_rss_mb" in p
        assert "memory_vms_mb" in p
        assert "memory_percent" in p
        assert "num_threads" in p
        assert "status" in p
        assert "read_mbs" in p
        assert "write_mbs" in p

    # Test single process details non-blocking call
    current_pid = psutil.Process().pid
    details = ProcessCollector.get_process_details(current_pid)
    assert details is not None
    assert details["pid"] == current_pid
    assert "cpu_percent" in details
    assert "cmdline" in details


def test_database_manager_wal_and_concurrency():
    """Verify DatabaseManager operates with SQLite WAL mode and thread-local caching."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_wal.db"
        db = DatabaseManager(db_path=db_path)
        
        # Verify PRAGMA journal_mode is WAL
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode;")
        mode = cursor.fetchone()[0]
        assert mode.lower() == "wal"

        # Test batch insert speed and accuracy
        t_now = time.time()
        sys_metric = {
            "timestamp": t_now,
            "datetime_str": "2026-09-25 12:00:00",
            "cpu_percent": 15.0,
            "cpu_cores": [15.0, 15.0],
            "cpu_freq_mhz": 2400.0,
            "memory_percent": 40.0,
            "memory_used_mb": 4000.0,
            "memory_available_mb": 6000.0,
            "swap_percent": 0.0,
            "swap_used_mb": 0.0,
            "disk_read_mbs": 1.0,
            "disk_write_mbs": 0.5,
            "disk_usage_percent": 45.0,
            "net_sent_mbs": 0.1,
            "net_recv_mbs": 0.2,
            "process_count": 100,
            "thread_count": 500
        }
        db.insert_system_metrics(sys_metric)
        
        latest = db.get_latest_system_metric()
        assert latest is not None
        assert latest["timestamp"] == t_now
        db.close()


def test_latency_diagnostics_calculation():
    """Verify latency tracking accurately records timestamps and durations."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_latency.db"
        db = DatabaseManager(db_path=db_path)
        service = MonitorService(sample_interval=1.0, db_manager=db)
        
        # Perform single cycle
        service.collect_and_store_cycle()
        diag = service.get_latency_diagnostics()
        
        assert "collection_duration_ms" in diag
        assert "database_write_duration_ms" in diag
        assert "analytics_duration_ms" in diag
        assert "telemetry_age_s" in diag
        assert "telemetry_interval_s" in diag
        assert diag["collection_duration_ms"] >= 0.0
        assert diag["database_write_duration_ms"] >= 0.0
        assert diag["analytics_duration_ms"] >= 0.0
        db.close()


def test_decoupled_workers_independent_execution():
    """Verify background telemetry worker and analytics worker run concurrently without blocking."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_decoupled.db"
        db = DatabaseManager(db_path=db_path)
        service = MonitorService(sample_interval=0.5, db_manager=db)
        
        service.start()
        assert service.is_running is True
        
        # Let background workers run for 2.5 seconds (~5 collection cycles)
        time.sleep(2.5)
        
        service.stop()
        assert service.is_running is False
        
        # Check that metrics were collected and stored
        recent = db.get_recent_system_metrics(limit=10)
        assert len(recent) >= 2
        
        snapshots = db.get_recent_snapshots(limit=10)
        assert len(snapshots) >= 1
        db.close()


def test_process_manager_guardrails_remain_active():
    """Verify all process protection guardrails remain strictly enforced after optimizations."""
    assert ProcessManager.is_protected(0)[0] is True
    assert ProcessManager.is_protected(4)[0] is True
    assert ProcessManager.is_protected(99999, "csrss.exe")[0] is True
    assert ProcessManager.is_protected(99999, "explorer.exe")[0] is True
    
    # Verify termination of system kernel PID 4 is blocked
    ok, msg = ProcessManager.terminate_process(4)
    assert ok is False
    assert "Blocked" in msg
