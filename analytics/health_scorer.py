"""
System Health Scoring Engine for computing composite 0-100 system health,
weighted subscores, and synthesizing actionable diagnostic summaries.
"""
import time
from typing import Dict, Any, List, Optional
import config
from .bottleneck_detector import BottleneckResult

class HealthScorer:
    """
    Synthesizes multi-resource utilization, detected bottlenecks, anomalies,
    and process telemetry into an overall System Health Score (0 - 100).
    """

    def __init__(
        self,
        weight_cpu: float = config.HEALTH_WEIGHT_CPU,
        weight_mem: float = config.HEALTH_WEIGHT_MEMORY,
        weight_disk: float = config.HEALTH_WEIGHT_DISK,
        weight_proc: float = config.HEALTH_WEIGHT_PROCESS
    ):
        self.w_cpu = weight_cpu
        self.w_mem = weight_mem
        self.w_disk = weight_disk
        self.w_proc = weight_proc

    def compute_cpu_subscore(self, sys_metrics: Dict[str, Any]) -> float:
        """Computes CPU subscore from 0 to 100."""
        cpu = float(sys_metrics.get("cpu_percent", 0.0))
        cores = sys_metrics.get("cpu_cores", [])

        if cpu <= 50.0:
            score = 100.0 - (cpu * 0.2)  # 100 down to 90
        elif cpu <= 80.0:
            score = 90.0 - ((cpu - 50.0) * 0.8)  # 90 down to 66
        elif cpu <= 95.0:
            score = 66.0 - ((cpu - 80.0) * 2.5)  # 66 down to 28.5
        else:
            score = max(5.0, 28.5 - ((cpu - 95.0) * 4.0))

        # Check core imbalance penalty
        if cores:
            max_core = max(cores)
            avg_core = sum(cores) / len(cores)
            if max_core >= 95.0 and avg_core < 50.0:
                score -= 8.0  # Single thread starvation

        return round(max(5.0, min(100.0, score)), 1)

    def compute_memory_subscore(self, sys_metrics: Dict[str, Any]) -> float:
        """Computes Memory subscore from 0 to 100."""
        ram_pct = float(sys_metrics.get("memory_percent", 0.0))
        swap_pct = float(sys_metrics.get("swap_percent", 0.0))

        if ram_pct <= 60.0:
            score = 100.0 - (ram_pct * 0.15)
        elif ram_pct <= 80.0:
            score = 91.0 - ((ram_pct - 60.0) * 0.9)
        elif ram_pct <= 92.0:
            score = 73.0 - ((ram_pct - 80.0) * 2.5)
        else:
            score = max(5.0, 43.0 - ((ram_pct - 92.0) * 4.5))

        # Swap paging deductions
        if swap_pct > 50.0:
            score -= 20.0
        elif swap_pct > 25.0:
            score -= 10.0

        return round(max(5.0, min(100.0, score)), 1)

    def compute_disk_subscore(self, sys_metrics: Dict[str, Any]) -> float:
        """Computes Disk subscore from 0 to 100."""
        disk_pct = float(sys_metrics.get("disk_usage_percent", 0.0))
        read_mbs = float(sys_metrics.get("disk_read_mbs", 0.0))
        write_mbs = float(sys_metrics.get("disk_write_mbs", 0.0))
        total_io = read_mbs + write_mbs

        score = 100.0

        # Space penalty
        if disk_pct > 95.0:
            score -= 45.0
        elif disk_pct > 85.0:
            score -= 20.0
        elif disk_pct > 75.0:
            score -= 10.0

        # Throughput congestion penalty
        if total_io > 80.0:
            score -= 30.0
        elif total_io > 40.0:
            score -= 15.0
        elif total_io > 15.0:
            score -= 5.0

        return round(max(5.0, min(100.0, score)), 1)

    def compute_process_subscore(
        self,
        sys_metrics: Dict[str, Any],
        bottleneck_result: Optional[BottleneckResult] = None,
        has_leaks: bool = False
    ) -> float:
        """Computes Process Health subscore from 0 to 100."""
        score = 100.0
        threads = int(sys_metrics.get("thread_count", 0))

        if threads > 3000:
            score -= 30.0
        elif threads > 2000:
            score -= 15.0
        elif threads > 1200:
            score -= 5.0

        if bottleneck_result and bottleneck_result.culprit_processes:
            score -= min(len(bottleneck_result.culprit_processes) * 12.0, 30.0)

        if has_leaks:
            score -= 15.0

        return round(max(5.0, min(100.0, score)), 1)

    def compute_health(
        self,
        sys_metrics: Dict[str, Any],
        bottleneck_result: Optional[BottleneckResult] = None,
        anomalies: Optional[List[Dict[str, Any]]] = None,
        workload_type: str = "Idle",
        has_leaks: bool = False
    ) -> Dict[str, Any]:
        """
        Computes the composite health score, subscores, and diagnostic summary.
        Returns a dictionary formatted for database insertion and UI display.
        """
        timestamp = float(sys_metrics.get("timestamp", time.time()))
        anomalies = anomalies or []

        # 1. Compute pillar subscores
        cpu_sub = self.compute_cpu_subscore(sys_metrics)
        mem_sub = self.compute_memory_subscore(sys_metrics)
        disk_sub = self.compute_disk_subscore(sys_metrics)
        proc_sub = self.compute_process_subscore(sys_metrics, bottleneck_result, has_leaks)

        # 2. Compute weighted baseline score
        weighted_score = (
            cpu_sub * self.w_cpu +
            mem_sub * self.w_mem +
            disk_sub * self.w_disk +
            proc_sub * self.w_proc
        )

        # 3. Apply anomaly deductions
        anomaly_deduction = 0.0
        for a in anomalies:
            sev = str(a.get("severity", "MEDIUM")).upper()
            if sev == "CRITICAL":
                anomaly_deduction += 8.0
            elif sev == "HIGH":
                anomaly_deduction += 4.0
            else:
                anomaly_deduction += 1.5
        anomaly_deduction = min(anomaly_deduction, 20.0)

        # 4. Apply bottleneck penalty (if critical/warning)
        bottleneck_deduction = 0.0
        if bottleneck_result:
            bottleneck_deduction = min(bottleneck_result.score_penalty * 0.25, 15.0)

        final_score = max(5.0, min(100.0, weighted_score - anomaly_deduction - bottleneck_deduction))
        final_score = round(final_score, 1)

        # 5. Compile active issues and diagnosis summary
        active_issues: List[str] = []
        if bottleneck_result:
            active_issues.extend(bottleneck_result.active_issues)
        for a in anomalies:
            active_issues.append(f"Anomaly: {a.get('description', '')}")

        # Summary text construction
        health_status = "Optimal" if final_score >= 85.0 else ("Moderate" if final_score >= 65.0 else "Critical")
        summary_parts = [f"System Health: {final_score:.0f}/100 ({health_status})"]

        if bottleneck_result and bottleneck_result.primary_bottleneck != "NONE":
            summary_parts.append(f"{bottleneck_result.primary_bottleneck.replace('_', ' ').title()} bottleneck detected")
        else:
            summary_parts.append("No active bottlenecks")

        summary_parts.append(f"Workload: {workload_type}")

        if anomalies:
            summary_parts.append(f"{len(anomalies)} anomaly alert(s)")

        summary_text = " • ".join(summary_parts)

        primary_bn = bottleneck_result.primary_bottleneck if bottleneck_result else "NONE"
        secondary_bns = bottleneck_result.secondary_bottlenecks if bottleneck_result else []

        return {
            "timestamp": timestamp,
            "health_score": final_score,
            "cpu_subscore": cpu_sub,
            "memory_subscore": mem_sub,
            "disk_subscore": disk_sub,
            "process_subscore": proc_sub,
            "workload_type": workload_type,
            "primary_bottleneck": primary_bn,
            "secondary_bottlenecks": secondary_bns,
            "active_issues": active_issues,
            "summary_text": summary_text
        }
