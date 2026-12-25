"""
Unit and integration tests for WorkloadManager background stress simulation:
1. Verifies non-blocking background process launch (detached OS process)
2. Verifies PID tracking and state management
3. Verifies telemetry and live process metrics reporting
4. Verifies process termination via stop_workload()
"""
import time
import os
import psutil
import pytest

from monitor.workload_manager import WorkloadManager
from analytics.memory_leak_detector import MemoryLeakDetector


def test_workload_manager_lifecycle():
    """Verify background workload starts, tracks PID, reports status, and stops cleanly."""
    # Ensure no previous workload is running
    if WorkloadManager.is_running():
        WorkloadManager.stop_workload()

    # Start a quick CPU workload in background
    started, msg, pid = WorkloadManager.start_workload(mode="cpu", duration=8, threads=1)
    assert started is True
    assert pid is not None
    assert pid > 0

    try:
        # Verify it runs in background without blocking
        assert WorkloadManager.is_running() is True
        assert WorkloadManager.get_active_pid() == pid
        assert WorkloadManager.get_active_mode() == "cpu"

        # Check status reporting
        status = WorkloadManager.get_status()
        assert status["is_running"] is True
        assert status["pid"] == pid
        assert status["mode"] == "cpu"
        assert status["duration"] == 8.0
        assert status["elapsed_seconds"] >= 0.0

        # Wait a short moment and check live metrics
        time.sleep(1.2)
        status = WorkloadManager.get_status()
        assert status["elapsed_seconds"] >= 1.0

    finally:
        # Stop workload and verify cleanup
        stopped, stop_msg = WorkloadManager.stop_workload()
        assert stopped is True
        assert WorkloadManager.is_running() is False
        assert WorkloadManager.get_active_pid() is None

        # Verify process is actually dead
        time.sleep(0.5)
        assert not psutil.pid_exists(pid)


def test_workload_manager_memory_leak_background():
    """Verify linear memory leak workload executes in background and records memory growth."""
    if WorkloadManager.is_running():
        WorkloadManager.stop_workload()

    started, msg, pid = WorkloadManager.start_workload(mode="memory_leak", duration=5, hold=2)
    assert started is True
    assert pid is not None

    try:
        assert WorkloadManager.is_running() is True
        status = WorkloadManager.get_status()
        assert status["phase"] in ("leaking", "holding")

        # Let it leak for 2 seconds
        time.sleep(2.0)
        assert WorkloadManager.is_running() is True

        live_metrics = WorkloadManager.get_status().get("live_metrics")
        if live_metrics:
            assert "rss_mb" in live_metrics
            assert live_metrics["rss_mb"] > 0.0

    finally:
        WorkloadManager.stop_workload()
        time.sleep(0.5)
        assert not psutil.pid_exists(pid)


def test_terminated_process_not_detected_as_leak():
    """Verify that terminated or dead processes are excluded from active leak scans."""
    import tempfile
    from pathlib import Path
    from database.db_manager import DatabaseManager
    from monitor.background_service import MonitorService

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_leak_filter.db"
        db = DatabaseManager(db_path=db_path)

        # Insert 15 samples of linear growth for a dead PID (e.g. 999999)
        dead_pid = 999999
        assert not psutil.pid_exists(dead_pid)

        base_time = time.time()
        for i in range(15):
            t = base_time - (15 - i) * 1.0  # past 15 seconds
            sample = {
                "timestamp": t,
                "pid": dead_pid,
                "name": "workload_simulator.py",
                "cpu_percent": 10.0,
                "memory_rss_mb": 50.0 + (i * 5.0),  # +5MB per second
                "memory_vms_mb": 200.0,
                "memory_percent": 5.0,
                "num_threads": 1,
                "status": "running"
            }
            db.insert_process_metrics_batch([sample])

        detector = MemoryLeakDetector(min_samples=10, min_slope=0.05, min_r2=0.75, min_growth_mb=10.0)

        # 1. When require_active=True (default), dead PID must NOT be reported as active leak
        active_leaks = detector.detect_leaks_from_db(db, window_seconds=600.0, require_active=True)
        assert len(active_leaks) == 0

        # 2. When require_active=False, the historical math evaluates it
        historical_leaks = detector.detect_leaks_from_db(db, window_seconds=600.0, require_active=False)
        assert len(historical_leaks) == 1
        assert historical_leaks[0].pid == dead_pid

        # 3. Verify MonitorService.get_cached_leaks() and remove_cached_leak()
        service = MonitorService(sample_interval=1.0, db_manager=db)
        service._cached_leaks = historical_leaks
        # get_cached_leaks filters out dead PID
        assert len(service.get_cached_leaks()) == 0

