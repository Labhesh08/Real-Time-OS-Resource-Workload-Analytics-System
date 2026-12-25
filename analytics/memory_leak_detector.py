"""
Memory Leak Detection Engine using Linear Regression (Ordinary Least Squares)
to detect processes with monotonic resident memory growth over time.
"""
from dataclasses import dataclass
from typing import Dict, Any, List, Optional
import numpy as np
import config

@dataclass
class LeakCandidate:
    """Represents a process identified with suspected memory leak behavior."""
    pid: int
    name: str
    slope_mb_per_sec: float
    growth_rate_mb_per_min: float
    r2_score: float
    initial_rss_mb: float
    latest_rss_mb: float
    total_growth_mb: float
    duration_seconds: float
    sample_count: int
    confidence: str  # "SUSPECTED", "PROBABLE", "HIGH_CONFIDENCE"
    description: str
    minutes_until_exhaustion: Optional[float] = None
    recommended_action: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pid": self.pid,
            "name": self.name,
            "slope_mb_per_sec": round(self.slope_mb_per_sec, 4),
            "growth_rate_mb_per_min": round(self.growth_rate_mb_per_min, 2),
            "r2_score": round(self.r2_score, 3),
            "initial_rss_mb": round(self.initial_rss_mb, 1),
            "latest_rss_mb": round(self.latest_rss_mb, 1),
            "total_growth_mb": round(self.total_growth_mb, 1),
            "duration_seconds": round(self.duration_seconds, 1),
            "sample_count": self.sample_count,
            "confidence": self.confidence,
            "description": self.description,
            "minutes_until_exhaustion": round(self.minutes_until_exhaustion, 1) if self.minutes_until_exhaustion else None,
            "recommended_action": self.recommended_action
        }

class MemoryLeakDetector:
    """
    Evaluates process memory time-series using statistical linear regression
    to detect monotonic memory growth patterns consistent with memory leaks.
    """

    def __init__(
        self,
        min_samples: int = config.LEAK_DETECTION_WINDOW_SAMPLES,
        min_slope: float = config.LEAK_MIN_SLOPE_MB_PER_SEC,
        min_r2: float = config.LEAK_MIN_R2_SCORE,
        min_growth_mb: float = config.LEAK_MIN_ABSOLUTE_GROWTH_MB
    ):
        self.min_samples = min_samples
        self.min_slope = min_slope
        self.min_r2 = min_r2
        self.min_growth_mb = min_growth_mb

    def evaluate_process_samples(self, samples: List[Dict[str, Any]]) -> Optional[LeakCandidate]:
        """
        Evaluates historical memory samples of a single process.
        Returns a LeakCandidate if memory leak criteria are satisfied, otherwise None.
        """
        if not samples or len(samples) < self.min_samples:
            return None

        # Sort chronologically
        sorted_samples = sorted(samples, key=lambda x: x["timestamp"])
        
        timestamps = np.array([float(s["timestamp"]) for s in sorted_samples])
        rss_values = np.array([float(s["memory_rss_mb"]) for s in sorted_samples])

        t0 = timestamps[0]
        t_rel = timestamps - t0  # Relative time in seconds
        duration = float(t_rel[-1])

        if duration < 10.0:  # Must have been observed for at least 10 seconds
            return None

        total_growth = float(rss_values[-1] - rss_values[0])
        if total_growth < self.min_growth_mb:
            return None

        # OLS Linear Regression: y = m*x + c
        n = len(t_rel)
        sum_x = np.sum(t_rel)
        sum_y = np.sum(rss_values)
        sum_x2 = np.sum(t_rel ** 2)
        sum_xy = np.sum(t_rel * rss_values)

        denom = (n * sum_x2 - sum_x ** 2)
        if abs(denom) < 1e-9:
            return None

        slope = float((n * sum_xy - sum_x * sum_y) / denom)
        intercept = float((sum_y - slope * sum_x) / n)

        # Check positive growth slope
        if slope < self.min_slope:
            return None

        # Calculate Coefficient of Determination (R^2)
        y_pred = slope * t_rel + intercept
        ss_res = np.sum((rss_values - y_pred) ** 2)
        ss_tot = np.sum((rss_values - np.mean(rss_values)) ** 2)

        if ss_tot < 1e-6:
            return None

        r2 = float(1.0 - (ss_res / ss_tot))

        if r2 < self.min_r2:
            return None

        # Determine confidence level
        mb_per_min = slope * 60.0
        if r2 >= 0.90 and total_growth >= 30.0:
            confidence = "HIGH_CONFIDENCE"
        elif r2 >= 0.80 and total_growth >= 15.0:
            confidence = "PROBABLE"
        else:
            confidence = "SUSPECTED"

        pid = int(sorted_samples[0]["pid"])
        name = str(sorted_samples[0].get("name", "unknown"))

        desc = (
            f"Process '{name}' (PID: {pid}) exhibits steady memory growth: "
            f"+{total_growth:.1f} MB in {duration:.0f}s (~{mb_per_min:.1f} MB/min, R²={r2:.2f})."
        )

        return LeakCandidate(
            pid=pid,
            name=name,
            slope_mb_per_sec=slope,
            growth_rate_mb_per_min=mb_per_min,
            r2_score=r2,
            initial_rss_mb=float(rss_values[0]),
            latest_rss_mb=float(rss_values[-1]),
            total_growth_mb=total_growth,
            duration_seconds=duration,
            sample_count=n,
            confidence=confidence,
            description=desc,
            minutes_until_exhaustion=None,
            recommended_action=f"Terminate or restart '{name}' (PID: {pid}) to release heap."
        )

    def detect_leaks_from_db(self, db_manager, window_seconds: float = 600.0, require_active: bool = True) -> List[LeakCandidate]:
        """
        Scans all tracked PIDs in the database within window_seconds for memory leak patterns.
        If require_active is True, only processes that are currently running on the OS with recent
        telemetry are considered active leaks. Terminated or remediated processes are excluded.
        """
        import time
        import psutil

        candidates: List[LeakCandidate] = []
        pids = db_manager.get_tracked_pids_in_window(window_seconds=window_seconds)

        # Get latest available RAM for time-to-exhaustion calculation
        avail_mb = 4096.0
        now = time.time()
        try:
            latest_metric = db_manager.get_latest_system_metric()
            if latest_metric and "memory_available_mb" in latest_metric:
                avail_mb = float(latest_metric["memory_available_mb"])
        except Exception:
            pass

        for pid in pids:
            # 1. Active Process Validation: Exclude terminated / dead processes
            if require_active:
                if not psutil.pid_exists(pid):
                    continue
                try:
                    p = psutil.Process(pid)
                    if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                        continue
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            history = db_manager.get_process_history(pid=pid, limit=120)
            if len(history) >= self.min_samples:
                # 2. Telemetry Recency Validation: ensure process has reported telemetry in the last 25s
                if require_active and history:
                    last_sample_t = float(history[-1].get("timestamp", 0.0))
                    if (now - last_sample_t) > 25.0:
                        continue

                leak = self.evaluate_process_samples(history)
                if leak:
                    # 3. PID Recycling Guard: ensure current process name matches historical leak record
                    if require_active:
                        try:
                            p = psutil.Process(pid)
                            curr_name = p.name().lower()
                            leak_name = leak.name.lower()
                            if leak_name != "unknown" and leak_name != "workload_simulator.py":
                                if leak_name not in curr_name and curr_name not in leak_name:
                                    continue
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue

                    if leak.growth_rate_mb_per_min > 0:
                        leak.minutes_until_exhaustion = round(avail_mb / leak.growth_rate_mb_per_min, 1)
                    candidates.append(leak)

        # Sort highest growth rate first
        candidates.sort(key=lambda c: c.growth_rate_mb_per_min, reverse=True)
        return candidates
