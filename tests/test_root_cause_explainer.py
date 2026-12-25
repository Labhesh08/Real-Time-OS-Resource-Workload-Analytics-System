"""
Unit tests for RootCauseExplainer: load attribution, contention explanation, and exhaustion projections.
"""
from dataclasses import dataclass
import pytest
from analytics.root_cause_explainer import RootCauseExplainer, RootCauseDiagnosis
from analytics.bottleneck_detector import BottleneckResult
from analytics.memory_leak_detector import LeakCandidate


def test_root_cause_explainer_cpu_bound():
    bn_res = BottleneckResult(
        primary_bottleneck="CPU_BOUND",
        severity="CRITICAL",
        culprit_processes=[{"pid": 4321, "name": "stress_worker", "metric": "92.5% CPU", "value": 92.5}]
    )
    sys_metrics = {
        "cpu_percent": 96.0,
        "cpu_cores": [98.0, 94.0],
        "memory_percent": 40.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 1.0,
        "disk_write_mbs": 0.5,
        "thread_count": 850
    }
    proc_metrics = [
        {"pid": 4321, "name": "stress_worker", "cpu_percent": 92.5, "memory_percent": 2.0, "read_mbs": 0.0, "write_mbs": 0.0, "num_threads": 8}
    ]

    diag = RootCauseExplainer.diagnose(bn_res, sys_metrics, proc_metrics)
    assert diag.bottleneck_type == "CPU_BOUND"
    assert diag.target_pid == 4321
    assert "stress_worker" in diag.primary_driver
    assert "stress_worker" in diag.why_it_happened
    assert len(diag.contributing_factors) >= 2
    assert "Terminate" in diag.recommended_action
    assert diag.action_type == "KILL_PROCESS"
    assert diag.urgency == "CRITICAL"


def test_root_cause_explainer_memory_leak():
    candidate = LeakCandidate(
        pid=5555,
        name="leaky_app.exe",
        slope_mb_per_sec=0.1,  # 6 MB per min
        growth_rate_mb_per_min=6.0,
        r2_score=0.96,
        initial_rss_mb=100.0,
        latest_rss_mb=250.0,
        total_growth_mb=150.0,
        duration_seconds=1500.0,
        sample_count=30,
        confidence="HIGH_CONFIDENCE",
        description="Testing leak"
    )
    sys_metrics = {
        "memory_available_mb": 600.0,  # 600 MB left
        "memory_percent": 88.0
    }

    leak_diag = RootCauseExplainer.explain_memory_leak(candidate, sys_metrics)
    assert leak_diag["pid"] == 5555
    assert leak_diag["growth_rate_mb_per_min"] == 6.0
    # 600 MB / 6 MB/min = ~100 minutes
    assert abs(leak_diag["minutes_until_exhaustion"] - 100.0) < 1.0
    assert "leaky_app.exe" in leak_diag["explanation"]
    assert "100 minutes" in leak_diag["exhaustion_warning"]
    assert "Terminate or restart" in leak_diag["recommended_action"]


def test_root_cause_explainer_nominal():
    bn_res = BottleneckResult(primary_bottleneck="NONE", severity="NORMAL")
    diag = RootCauseExplainer.diagnose(bn_res, {}, [])
    assert diag.bottleneck_type == "NONE"
    assert diag.action_type == "NO_ACTION"
    assert diag.urgency == "LOW"


def test_root_cause_explainer_self_monitor_protection():
    """Verify that active OS monitor telemetry at 18% CPU is not flagged as a critical rogue process."""
    import os
    current_pid = os.getpid()

    bn_res = BottleneckResult(
        primary_bottleneck="CPU_BOUND",
        severity="WARNING",
        culprit_processes=[]
    )
    sys_metrics = {
        "cpu_percent": 18.0,
        "cpu_cores": [98.0, 10.0, 5.0, 4.0],
        "memory_percent": 45.0,
        "swap_percent": 0.0,
        "disk_read_mbs": 0.0,
        "disk_write_mbs": 0.0,
        "thread_count": 800
    }
    proc_metrics = [
        {"pid": current_pid, "name": "python.exe", "cpu_percent": 16.5, "memory_percent": 2.0, "is_self": True, "num_threads": 4}
    ]

    diag = RootCauseExplainer.diagnose(bn_res, sys_metrics, proc_metrics)
    assert diag.target_pid is None
    assert diag.action_type == "NO_ACTION"
    assert diag.urgency == "LOW"
    assert "nominal" in diag.why_it_happened.lower() or "telemetry" in diag.why_it_happened.lower()

