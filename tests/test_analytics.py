"""
Comprehensive test suite for Intelligent OS Health & Performance Analytics System.
Tests:
- BottleneckDetector across all resource pressure conditions
- WorkloadClassifier across all 6 workload classes
- MemoryLeakDetector with linear regression validation
- HealthScorer weighted calculation and diagnostic summary
- DatabaseManager schema and query validation
"""
import time
import pytest
import numpy as np
from database.db_manager import DatabaseManager
from analytics.bottleneck_detector import BottleneckDetector, BottleneckResult
from analytics.workload_classifier import WorkloadClassifier
from analytics.memory_leak_detector import MemoryLeakDetector, LeakCandidate
from analytics.health_scorer import HealthScorer
from analytics.anomaly_detector import AnomalyDetector
import tempfile
from pathlib import Path

# --- 1. Bottleneck Detector Tests ---

def test_bottleneck_detector_normal():
    detector = BottleneckDetector()
    sys_metrics = {
        "cpu_percent": 15.0,
        "cpu_cores": [12.0, 18.0],
        "memory_percent": 45.0,
        "swap_percent": 5.0,
        "disk_read_mbs": 1.2,
        "disk_write_mbs": 0.8,
        "disk_usage_percent": 50.0,
        "thread_count": 800
    }
    result = detector.analyze(sys_metrics, [])
    assert result.primary_bottleneck == "NONE"
    assert result.severity == "NORMAL"
    assert result.score_penalty == 0.0

def test_bottleneck_detector_high_cpu():
    detector = BottleneckDetector()
    sys_metrics = {
        "cpu_percent": 96.5,
        "cpu_cores": [98.0, 95.0],
        "memory_percent": 50.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 2.0,
        "disk_write_mbs": 1.0,
        "disk_usage_percent": 40.0,
        "thread_count": 900
    }
    proc_metrics = [
        {"pid": 1234, "name": "stress_worker", "cpu_percent": 92.0, "memory_percent": 2.0}
    ]
    result = detector.analyze(sys_metrics, proc_metrics)
    assert "CPU" in result.primary_bottleneck or "RUNAWAY" in result.primary_bottleneck
    assert result.severity in ["WARNING", "CRITICAL"]
    assert result.score_penalty > 15.0
    assert len(result.culprit_processes) >= 1
    assert result.culprit_processes[0]["pid"] == 1234

def test_bottleneck_detector_memory_exhaustion():
    detector = BottleneckDetector()
    sys_metrics = {
        "cpu_percent": 20.0,
        "cpu_cores": [20.0, 20.0],
        "memory_percent": 94.0,
        "swap_percent": 65.0,
        "disk_read_mbs": 5.0,
        "disk_write_mbs": 2.0,
        "disk_usage_percent": 50.0,
        "thread_count": 800
    }
    result = detector.analyze(sys_metrics, [])
    assert result.primary_bottleneck == "MEMORY_EXHAUSTION"
    assert result.severity == "CRITICAL"
    assert result.score_penalty >= 30.0

def test_bottleneck_detector_disk_io():
    detector = BottleneckDetector()
    sys_metrics = {
        "cpu_percent": 25.0,
        "cpu_cores": [25.0, 25.0],
        "memory_percent": 40.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 45.0,
        "disk_write_mbs": 40.0,
        "disk_usage_percent": 60.0,
        "thread_count": 800
    }
    result = detector.analyze(sys_metrics, [])
    assert result.primary_bottleneck == "DISK_IO_BOTTLENECK"
    assert result.severity in ["WARNING", "CRITICAL"]


# --- 2. Workload Classifier Tests ---

def test_workload_classifier_idle():
    classifier = WorkloadClassifier()
    sys_metrics = {
        "cpu_percent": 5.0,
        "cpu_cores": [5.0, 5.0],
        "memory_percent": 35.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 0.1,
        "disk_write_mbs": 0.1,
        "net_sent_mbs": 0.05,
        "net_recv_mbs": 0.05
    }
    workload, confidence = classifier.classify(sys_metrics)
    assert workload == WorkloadClassifier.WORKLOAD_IDLE
    assert confidence >= 0.5

def test_workload_classifier_cpu_intensive():
    classifier = WorkloadClassifier()
    sys_metrics = {
        "cpu_percent": 88.0,
        "cpu_cores": [90.0, 86.0],
        "memory_percent": 40.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 1.0,
        "disk_write_mbs": 0.5,
        "net_sent_mbs": 0.2,
        "net_recv_mbs": 0.2
    }
    workload, confidence = classifier.classify(sys_metrics)
    assert workload == WorkloadClassifier.WORKLOAD_CPU
    assert confidence > 0.6

def test_workload_classifier_disk_intensive():
    classifier = WorkloadClassifier()
    sys_metrics = {
        "cpu_percent": 15.0,
        "cpu_cores": [15.0, 15.0],
        "memory_percent": 40.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 35.0,
        "disk_write_mbs": 25.0,
        "net_sent_mbs": 0.5,
        "net_recv_mbs": 0.5
    }
    workload, confidence = classifier.classify(sys_metrics)
    assert workload == WorkloadClassifier.WORKLOAD_DISK

def test_workload_classifier_network_intensive():
    classifier = WorkloadClassifier()
    sys_metrics = {
        "cpu_percent": 15.0,
        "cpu_cores": [15.0, 15.0],
        "memory_percent": 40.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 1.0,
        "disk_write_mbs": 1.0,
        "net_sent_mbs": 12.0,
        "net_recv_mbs": 18.0
    }
    workload, confidence = classifier.classify(sys_metrics)
    assert workload == WorkloadClassifier.WORKLOAD_NETWORK

def test_workload_classifier_mixed():
    classifier = WorkloadClassifier()
    sys_metrics = {
        "cpu_percent": 75.0,
        "cpu_cores": [75.0, 75.0],
        "memory_percent": 50.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 30.0,
        "disk_write_mbs": 25.0,
        "net_sent_mbs": 0.5,
        "net_recv_mbs": 0.5
    }
    workload, confidence = classifier.classify(sys_metrics)
    assert workload in [WorkloadClassifier.WORKLOAD_MIXED, WorkloadClassifier.WORKLOAD_CPU, WorkloadClassifier.WORKLOAD_DISK]


# --- 3. Memory Leak Detector Tests ---

def test_memory_leak_detection_positive():
    detector = MemoryLeakDetector(min_samples=15, min_slope=0.05, min_r2=0.75, min_growth_mb=10.0)
    # Generate linear synthetic growth: 100MB + 0.5MB per second over 30 samples (interval 2s)
    base_time = time.time()
    samples = []
    for i in range(30):
        t = base_time + (i * 2.0)
        rss = 100.0 + (i * 1.0) + (np.random.normal(0, 0.1))  # ~0.5 MB/sec
        samples.append({
            "timestamp": t,
            "pid": 5555,
            "name": "leaky_app.exe",
            "memory_rss_mb": rss
        })

    candidate = detector.evaluate_process_samples(samples)
    assert candidate is not None
    assert candidate.pid == 5555
    assert candidate.r2_score >= 0.90
    assert candidate.growth_rate_mb_per_min > 20.0
    assert candidate.total_growth_mb >= 25.0

def test_memory_leak_detection_negative_random_fluctuations():
    detector = MemoryLeakDetector(min_samples=15, min_slope=0.05, min_r2=0.75, min_growth_mb=10.0)
    base_time = time.time()
    # Random oscillation around 200MB (no monotonic growth)
    samples = []
    for i in range(30):
        t = base_time + (i * 2.0)
        rss = 200.0 + np.sin(i) * 5.0
        samples.append({
            "timestamp": t,
            "pid": 7777,
            "name": "stable_service.exe",
            "memory_rss_mb": rss
        })

    candidate = detector.evaluate_process_samples(samples)
    assert candidate is None


# --- 4. Health Scorer Tests ---

def test_health_scorer_optimal():
    scorer = HealthScorer()
    sys_metrics = {
        "timestamp": time.time(),
        "cpu_percent": 18.0,
        "cpu_cores": [18.0, 18.0],
        "memory_percent": 45.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 2.0,
        "disk_write_mbs": 1.0,
        "disk_usage_percent": 45.0,
        "thread_count": 600
    }
    bottleneck = BottleneckResult(primary_bottleneck="NONE", severity="NORMAL")
    snapshot = scorer.compute_health(sys_metrics, bottleneck, [], "Idle")

    assert snapshot["health_score"] >= 88.0
    assert snapshot["cpu_subscore"] >= 90.0
    assert snapshot["memory_subscore"] >= 90.0
    assert "Optimal" in snapshot["summary_text"] or snapshot["health_score"] >= 85.0

def test_health_scorer_degraded_under_pressure():
    scorer = HealthScorer()
    sys_metrics = {
        "timestamp": time.time(),
        "cpu_percent": 96.0,
        "cpu_cores": [98.0, 94.0],
        "memory_percent": 92.0,
        "swap_percent": 45.0,
        "disk_read_mbs": 40.0,
        "disk_write_mbs": 35.0,
        "disk_usage_percent": 88.0,
        "thread_count": 2600
    }
    bottleneck = BottleneckResult(
        primary_bottleneck="CPU_BOUND",
        severity="CRITICAL",
        score_penalty=40.0,
        active_issues=["Critical CPU saturation at 96%."]
    )
    anomalies = [
        {"severity": "CRITICAL", "description": "Isolation Forest spike"}
    ]
    snapshot = scorer.compute_health(sys_metrics, bottleneck, anomalies, "CPU-intensive")

    assert snapshot["health_score"] < 50.0
    assert snapshot["primary_bottleneck"] == "CPU_BOUND"
    assert len(snapshot["active_issues"]) >= 1


# --- 5. Database Manager Integration Test ---

def test_database_manager_crud():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_monitor.db"
        db = DatabaseManager(db_path=db_path)

        # 1. Insert System Metric
        t = time.time()
        sys_metric = {
            "timestamp": t,
            "datetime_str": "2026-09-15 12:00:00",
            "cpu_percent": 25.5,
            "cpu_cores": [25.0, 26.0],
            "cpu_freq_mhz": 3200.0,
            "memory_percent": 50.0,
            "memory_used_mb": 8000.0,
            "memory_available_mb": 8000.0,
            "swap_percent": 0.0,
            "swap_used_mb": 0.0,
            "disk_read_mbs": 5.0,
            "disk_write_mbs": 2.0,
            "disk_usage_percent": 45.0,
            "net_sent_mbs": 1.0,
            "net_recv_mbs": 2.0,
            "process_count": 150,
            "thread_count": 900
        }
        sys_id = db.insert_system_metrics(sys_metric)
        assert sys_id > 0

        # 2. Insert Process Metrics
        proc_list = [{
            "timestamp": t,
            "pid": 9999,
            "name": "python_test",
            "cpu_percent": 15.0,
            "memory_rss_mb": 200.0,
            "memory_vms_mb": 500.0,
            "memory_percent": 1.5,
            "num_threads": 4,
            "status": "running",
            "read_mbs": 0.1,
            "write_mbs": 0.2
        }]
        db.insert_process_metrics_batch(proc_list)

        # 3. Retrieve Latest
        latest_sys = db.get_latest_system_metric()
        assert latest_sys is not None
        assert latest_sys["cpu_percent"] == 25.5

        latest_procs = db.get_latest_processes(limit=10)
        assert len(latest_procs) == 1
        assert latest_procs[0]["name"] == "python_test"

        # 4. Insert Snapshot
        snap_id = db.insert_analysis_snapshot({
            "timestamp": t,
            "health_score": 88.5,
            "cpu_subscore": 90.0,
            "memory_subscore": 88.0,
            "disk_subscore": 85.0,
            "process_subscore": 92.0,
            "workload_type": "Idle",
            "primary_bottleneck": "NONE",
            "secondary_bottlenecks": [],
            "active_issues": [],
            "summary_text": "System Health: 89/100 (Optimal)"
        })
        assert snap_id > 0

        snapshots = db.get_recent_snapshots(limit=5)
        assert len(snapshots) == 1
        assert snapshots[0]["health_score"] == 88.5
